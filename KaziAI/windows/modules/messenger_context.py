"""
KAZI AI — Messenger Context Module
-----------------------------------
WhatsApp Desktop + Telegram Desktop automation (Windows 11)

Fixes vs old version:
  1. pyperclip حذف شد → win32clipboard / clip.exe جایگزین
  2. send_whatsapp_file() برای فرستادن فایل
  3. _take_screenshot() برای گرفتن اسکرین‌شات و فرستادن
  4. no usr/bin/od crash
"""

import os
import re
import struct
import time
import ctypes
import logging
import tempfile
import subprocess
import pyautogui
import win32gui
import win32con

logger = logging.getLogger("KaziAI.Messenger")


def _normalize_file_path(file_path: str) -> str:
    """Normalize and expand file paths before any messenger action."""
    return os.path.normpath(os.path.expandvars(file_path.strip()))


def _is_safe_file_path(file_path: str) -> bool:
    """Use the same safe-root policy as the file handler."""
    candidate = os.path.abspath(os.path.expandvars(file_path))
    try:
        import json
        with open("config.json", "r", encoding="utf-8") as fh:
            config = json.load(fh)
    except Exception:
        config = {}
    allowed = [os.path.expanduser("~")]
    allowed.extend(config.get("system", {}).get("allowed_paths", []))
    lowered = candidate.lower()
    return any(lowered.startswith(os.path.normpath(root).lower()) for root in allowed)

# ─────────────────────────────────────────────────────────────
# CLIPBOARD — Windows Native (no pyperclip)
# ─────────────────────────────────────────────────────────────

_CLIPBOARD_RETRIES = 3       # تعداد تلاش (طبق مشخصات پروژه)
_CLIPBOARD_RETRY_DELAY = 0.1  # ثانیه بین هر تلاش


# ─────────────────────────────────────────────────────────────
# CONTACT / PHONE UNIVERSAL CLEANERS
# ─────────────────────────────────────────────────────────────

# کلمات زائد فارسی / کردی / انگلیسی که ممکنه دور contact یا phone باشن
_STOP_WORDS = {
    # حروف اضافه فارسی
    "به", "بو", "را", "رو", "برای", "از", "تا", "با", "در", "بر",
    # کلمات مرتبط با شماره
    "شماره", "شماره‌ی", "تلفن", "موبایل", "نمبر",
    # فعل‌های دستوری
    "ارسال", "ارسال‌کن", "بفرست", "بده", "بزن", "بگو",
    "send", "call", "message", "forward",
    # اسم اپ‌ها (نباید تو contact باشن)
    "واتساپ", "تلگرام", "whatsapp", "telegram",
    # کردی
    "بۆ", "لەگەڵ", "ئەوەی",
}


# ─────────────────────────────────────────────────────────────
# INTERNATIONAL COUNTRY CODE TABLE
# ─────────────────────────────────────────────────────────────
_COUNTRY_CODES: dict = {
    "IR": "98",    # Iran
    "AE": "971",   # UAE
    "SA": "966",   # Saudi Arabia
    "KW": "965",   # Kuwait
    "QA": "974",   # Qatar
    "OM": "968",   # Oman
    "BH": "973",   # Bahrain
}


def _load_phone_config() -> dict:
    """config.json → phone section (cached read)"""
    try:
        import json
        from pathlib import Path
        cfg_file = Path(__file__).parent.parent / "config.json"
        cfg = json.loads(cfg_file.read_text(encoding="utf-8"))
        return cfg.get("phone", {})
    except Exception:
        return {}


def _clean_phone(raw: str) -> str:
    """
    Smart E.164 normalizer — config-driven prefix detection.

    Priority:
      1. Already E.164 (+XXXX...)         → return as-is
      2. Config known_prefixes match       → strip leading 0, prefix country code
      3. Hardcoded Iranian formats         → +98 normalization
      4. Config default_country fallback   → strip leading 0, use default CC
      5. Unknown                           → return digits as-is

    Examples:
      "0552069008"    → "+971552069008"   (UAE via config prefix 055)
      "+989179790848" → "+989179790848"   (already E.164)
      "09179790848"   → "+989179790848"   (Iran hardcoded)
      "989179790848"  → "+989179790848"   (Iran without +)
      "9179790848"    → "+989179790848"   (Iran short)
    """
    if not raw:
        return ""

    # Strip everything except digits and +
    digits = "".join(c for c in raw.strip() if c.isdigit() or c == "+")
    if not digits:
        return ""

    # + only at start
    if "+" in digits:
        digits = "+" + digits.replace("+", "")
        if len(digits) <= 1:
            return ""

    # ── 1. Already E.164 ────────────────────────────────────────────
    if digits.startswith("+") and len(digits) >= 9:
        return digits

    local = digits  # no leading + from here on

    # ── Load config ──────────────────────────────────────────────────
    pcfg     = _load_phone_config()
    prefixes = pcfg.get("known_prefixes", {})
    default  = pcfg.get("default_country", "IR")

    # ── 2. Config prefix table (longest match wins) ─────────────────
    for pfx in sorted(prefixes.keys(), key=len, reverse=True):
        if local.startswith(pfx):
            country = prefixes[pfx]
            cc      = _COUNTRY_CODES.get(country, "")
            if cc:
                # Strip the leading 0 of the local number
                stripped = local[1:] if pfx.startswith("0") else local
                result   = "+" + cc + stripped
                logger.debug(f"[Phone] Prefix '{pfx}' → {country} ({cc}): {result}")
                return result

    # ── 3. Hardcoded Iranian formats ─────────────────────────────────
    if local.startswith("09") and len(local) >= 10:
        return "+98" + local[1:]         # 09179790848 → +989179790848
    if local.startswith("98") and len(local) >= 12:
        return "+" + local               # 989179790848 → +989179790848
    if (local.startswith("9") and not local.startswith("98")
            and len(local) >= 9):
        return "+98" + local             # 9179790848 → +989179790848

    # ── 4. Default country fallback ──────────────────────────────────
    cc_default = _COUNTRY_CODES.get(default, "")
    if cc_default:
        stripped = local.lstrip("0")
        if stripped and len(stripped) >= 7:
            result = "+" + cc_default + stripped
            logger.debug(f"[Phone] Default country fallback ({default}): {result}")
            return result

    # ── 5. Unknown — return as-is ────────────────────────────────────
    logger.warning(f"[Phone] Could not resolve country code for: {local!r}")
    return local


def _clean_contact(raw: str) -> str:
    """
    اسم مخاطب رو از کلمات زائد فارسی/کردی/انگلیسی پاک میکنه.
    کلمات اول و آخر که در لیست stop-words هستن حذف میشن.
    Examples:
      "به احمد بفرست"  → "احمد"
      "علی رو پیام بده" → "علی"
      "برای مریم"      → "مریم"
    """
    if not raw:
        return ""
    words = raw.strip().split()
    # حذف کلمات زائد از ابتدا
    while words and words[0].strip("،,؛.").lower() in _STOP_WORDS:
        words.pop(0)
    # حذف کلمات زائد از انتها
    while words and words[-1].strip("،,؛.").lower() in _STOP_WORDS:
        words.pop()
    return " ".join(words).strip()


def _win_copy(text: str) -> bool:
    """
    کپی متن به کلیپ‌بورد — حالا از strategy_registry استفاده میکنه.
    S1: win32clipboard  →  S2: clip.exe  →  S3: PowerShell
    """
    from modules.strategy_registry import set_clipboard
    result = set_clipboard(text)
    if result.success:
        logger.debug(f"✅ Clipboard set via S{result.strategy_used} ({result.strategy_name}): {text[:30]!r}")
    else:
        logger.error(f"❌ Clipboard failed all strategies: {result.error}")
    return result.success


# ─────────────────────────────────────────────────────────────
# SCREENSHOT
# ─────────────────────────────────────────────────────────────

def _take_screenshot() -> str:
    """اسکرین‌شات میگیره و مسیر فایل رو برمیگردونه"""
    try:
        tmp = tempfile.mktemp(suffix=".png", prefix="kazi_shot_",
                              dir=os.path.join(os.environ.get("TEMP", "C:\\Temp")))
        img = pyautogui.screenshot()
        img.save(tmp)
        logger.info(f"📸 Screenshot saved: {tmp}")
        return tmp
    except Exception as e:
        logger.error(f"❌ Screenshot error: {e}")
        return ""


# ─────────────────────────────────────────────────────────────
# WINDOW HELPERS
# ─────────────────────────────────────────────────────────────

def _find_window(title_contains: str) -> int:
    """پنجره رو با بخشی از عنوانش پیدا میکنه"""
    found = []

    def _cb(hwnd, _):
        if win32gui.IsWindowVisible(hwnd):
            t = win32gui.GetWindowText(hwnd)
            if title_contains.lower() in t.lower():
                found.append(hwnd)

    win32gui.EnumWindows(_cb, None)
    return found[0] if found else 0


def _get_chat_input_position(window_title: str = "WhatsApp") -> tuple[int, int] | None:
    """
    موقعیت input box چت رو نسبت به پنجره‌ی واقعی محاسبه می‌کنه.
    اول از win32gui.GetWindowRect استفاده می‌کند و در صورت نیاز به pygetwindow fallback می‌دهد.
    """
    hwnd = _find_window(window_title)
    if hwnd:
        try:
            left, top, right, bottom = win32gui.GetWindowRect(hwnd)
            win_w = max(1, right - left)
            win_h = max(1, bottom - top)
            return left + win_w // 2, top + int(win_h * 0.88)
        except Exception as e:
            logger.warning(f"⚠️ GetWindowRect failed for {window_title}: {e}")

    try:
        import pygetwindow as gw
        win = gw.getWindowsWithTitle(window_title)
        if win:
            rect = win[0].left, win[0].top, win[0].width, win[0].height
            left, top, width, height = rect
            return left + width // 2, top + int(height * 0.88)
    except Exception as e:
        logger.warning(f"⚠️ pygetwindow fallback failed for {window_title}: {e}")

    return None


def _force_foreground(hwnd: int) -> bool:
    """
    پنجره رو با تمام قدرت بیاره جلو — از strategy_registry استفاده میکنه.
    S1: SetForegroundWindow  →  S2: AttachThreadInput  →  S3: Alt-tap trick
    """
    from modules.strategy_registry import focus_window
    result = focus_window(hwnd)
    if result.success:
        logger.info(f"✅ Window focused via S{result.strategy_used} ({result.strategy_name}) hwnd={hwnd}")
    else:
        logger.error(f"❌ focus_window failed all strategies for hwnd={hwnd}: {result.error}")
    return result.success


# backward compat alias
def _bring_to_front(hwnd: int):
    _force_foreground(hwnd)


# ─────────────────────────────────────────────────────────────
# OPEN WHATSAPP
# ─────────────────────────────────────────────────────────────

def _open_whatsapp() -> bool:
    """واتساپ دسکتاپ رو باز میکنه و focus میده"""
    hwnd = _find_window("WhatsApp")
    if hwnd:
        _force_foreground(hwnd)
        logger.info("✅ WhatsApp already open, brought to front")
        return True

    try:
        os.startfile("whatsapp:")
        logger.info("🟢 WhatsApp opened via protocol")
        time.sleep(4)
        hwnd = _find_window("WhatsApp")
        if hwnd:
            _force_foreground(hwnd)
        return True
    except Exception as e:
        logger.warning(f"⚠️ whatsapp: protocol failed: {e}")

    try:
        subprocess.Popen(["cmd", "/c", "start", "WhatsApp"], shell=False)
        time.sleep(5)
        hwnd = _find_window("WhatsApp")
        if hwnd:
            _force_foreground(hwnd)
        return bool(hwnd)
    except Exception as e2:
        logger.error(f"❌ Cannot open WhatsApp: {e2}")
        return False


def _format_phone_for_wa_url(phone: str) -> str:
    """
    شماره رو برای URL واتساپ فرمت میکنه (بدون +، با کد کشور).
    _clean_phone() شماره رو به E.164 (+XXXX...) تبدیل میکنه — ما فقط + رو حذف میکنیم.
    Examples:
      "0552069008"   → "971552069008"   (UAE via config prefix 055)
      "+989179..."   → "989179..."      (already E.164)
      "09179790848"  → "989179790848"   (Iran hardcoded)
    """
    e164 = _clean_phone(phone)
    if e164.startswith("+"):
        return e164[1:]
    return e164


def _open_chat_by_phone_url(phone: str) -> bool:
    """
    واتساپ رو مستقیم به chat مخاطب باز میکنه — بدون نیاز به Ctrl+F.
    از URL scheme واتساپ استفاده میکنه: whatsapp://send?phone=989179790848

    این روش کاملاً search bar رو bypass میکنه:
      ✓ مستقیم chat باز میشه
      ✓ واتساپ به عنوان foreground window باز میشه (focus گرفتن آسان‌تره)
      ✓ نیازی به Ctrl+F و Enter نیست
    """
    formatted = _format_phone_for_wa_url(phone)
    url = f"whatsapp://send?phone={formatted}"
    logger.info(f"📲 Opening WhatsApp chat via URL: {url}")

    try:
        os.startfile(url)
    except Exception:
        try:
            subprocess.Popen(f'start "" "{url}"', shell=True)
        except Exception as e:
            logger.error(f"❌ Cannot open URL: {e}")
            return False

    # صبر میکنیم واتساپ chat رو load کنه
    time.sleep(3.5)

    # پنجره رو پیدا کن و force foreground بده
    hwnd = _find_window("WhatsApp")
    if hwnd:
        _force_foreground(hwnd)
        return True

    logger.warning("⚠️ WhatsApp window not found after URL open")
    return False


# ─────────────────────────────────────────────────────────────
# OPEN TELEGRAM
# ─────────────────────────────────────────────────────────────

def _open_telegram() -> bool:
    """تلگرام دسکتاپ رو باز میکنه"""
    hwnd = _find_window("Telegram")
    if hwnd:
        _bring_to_front(hwnd)
        return True
    try:
        os.startfile("tg:")
        time.sleep(4)
        return True
    except Exception:
        pass
    try:
        tg_path = os.path.expandvars(
            r"%APPDATA%\Telegram Desktop\Telegram.exe"
        )
        if os.path.exists(tg_path):
            subprocess.Popen([tg_path])
            time.sleep(4)
            return True
    except Exception as e:
        logger.error(f"❌ Cannot open Telegram: {e}")
    return False


# ─────────────────────────────────────────────────────────────
# SEARCH CONTACT (Ctrl+F / search box)
# ─────────────────────────────────────────────────────────────

def _search_contact_whatsapp(contact: str = "", phone: str = "") -> bool:
    """
    مخاطب رو تو واتساپ با Ctrl+F سرچ میکنه.
    فقط وقتی contact name داریم (نه phone) استفاده میشه —
    برای phone از _open_chat_by_phone_url استفاده کن.
    """
    phone   = _clean_phone(phone)
    contact = _clean_contact(contact)

    query = phone if phone else contact
    if not query:
        logger.warning("⚠️ No valid contact or phone after cleaning")
        return False

    # مطمئن شو واتساپ focus داره قبل از کلیدهای ترکیبی
    hwnd = _find_window("WhatsApp")
    if hwnd:
        _force_foreground(hwnd)

    logger.info(f"🔍 WhatsApp search query (cleaned): {query!r}")

    pyautogui.hotkey("ctrl", "f")
    time.sleep(1.2)        # صبر کن search bar باز بشه

    pyautogui.hotkey("ctrl", "a")
    time.sleep(0.2)
    _win_copy(query)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(1.5)        # صبر کن نتایج جستجو بیان

    pyautogui.press("enter")
    time.sleep(1.2)        # صبر کن chat باز بشه
    return True


# ─────────────────────────────────────────────────────────────
# TYPE MESSAGE IN CHAT BOX
# ─────────────────────────────────────────────────────────────

def _type_message(message: str) -> bool:
    """
    پیام رو تو input box واتساپ تایپ/paste میکنه.

    مراحل:
      1. پنجره واتساپ رو پیدا کن و focus بده (strategy_registry.focus_window)
      2. کلیک روی input box — مختصات window-relative (88% ارتفاع)
      3. متن رو paste کن (strategy_registry.type_text → clipboard+Ctrl+V یا fallback)
    """
    if not message:
        return True

    from modules.strategy_registry import focus_window, type_text

    try:
        hwnd = _find_window("WhatsApp")
        if not hwnd:
            logger.error("❌ WhatsApp window not found for typing")
            return False

        # ── Focus ────────────────────────────────────────────────
        focus_result = focus_window(hwnd)
        if not focus_result.success:
            logger.warning(f"⚠️ focus_window failed — continuing anyway: {focus_result.error}")

        # ── کلیک روی input box (window-relative) ────────────────
        pos = _get_chat_input_position("WhatsApp")
        if pos is None:
            sw, sh = pyautogui.size()
            click_x = sw // 2
            click_y = sh - 100
        else:
            click_x, click_y = pos

        logger.info(f"🖱️ Clicking chat input at ({click_x},{click_y}) using window-relative bottom area")
        pyautogui.click(click_x, click_y)
        time.sleep(0.5)

        # ── type_text: clipboard+paste → typewrite → keyboard ───
        result = type_text(message)
        if result.success:
            logger.info(f"✅ Message typed via S{result.strategy_used} "
                        f"({result.strategy_name}): {message[:30]!r}")
        else:
            logger.error(f"❌ type_text failed all strategies: {result.error}")
            return False

        time.sleep(0.3)
        return True

    except Exception as e:
        logger.error(f"❌ _type_message error: {e}")
        return False


# ─────────────────────────────────────────────────────────────
# SEND WHATSAPP MESSAGE
# ─────────────────────────────────────────────────────────────

def send_whatsapp_message(contact: str = "", phone: str = "", message: str = "") -> dict:
    """
    پیام واتساپ میفرسته.

    استراتژی:
      ① اگه phone داریم → URL scheme (whatsapp://send?phone=...) — مستقیم chat باز میشه
      ② اگه فقط contact name داریم → Ctrl+F search (fallback)

    URL scheme کاملاً search bar رو bypass میکنه و قابل‌اعتمادتره.
    """
    # ── چک متن پیام ────────────────────────────────────────────
    if not message or not message.strip():
        logger.warning("⚠️ send_whatsapp_message: متن پیام خالی است")
        return {
            "success": False,
            "reply": "متنی برای ارسال وجود ندارد. لطفاً پیام خود را وارد کنید.",
        }

    message = message.strip()
    phone_clean   = _clean_phone(phone)
    contact_clean = _clean_contact(contact)
    logger.info(
        f"📱 WA msg → phone={phone_clean!r} contact={contact_clean!r} "
        f"msg={message[:30]!r}"
    )

    # ── روش ①: URL scheme (وقتی شماره داریم) ──────────────────
    if phone_clean:
        if not _open_chat_by_phone_url(phone_clean):
            # fallback به search
            logger.warning("⚠️ URL open failed — falling back to search")
            if not _open_whatsapp():
                return {"success": False, "reply": "واتساپ باز نشد"}
            if not _search_contact_whatsapp(phone=phone_clean):
                return {"success": False, "reply": "مخاطب پیدا نشد"}
    # ── روش ②: search (فقط contact name) ──────────────────────
    elif contact_clean:
        if not _open_whatsapp():
            return {"success": False, "reply": "واتساپ باز نشد"}
        if not _search_contact_whatsapp(contact=contact_clean):
            return {"success": False, "reply": "مخاطب پیدا نشد"}
    else:
        return {"success": False, "reply": "شماره یا اسم مخاطب مشخص نشده"}

    # ── تایپ و ارسال پیام ──────────────────────────────────────
    if not _type_message(message):
        return {"success": False, "reply": "تایپ پیام ناموفق"}

    time.sleep(0.3)
    pyautogui.press("enter")
    time.sleep(0.5)

    target = contact_clean or phone_clean
    logger.info(f"✅ WhatsApp message sent to {target}")
    return {"success": True, "reply": f"پیام فرستاده شد به {target}"}


# ─────────────────────────────────────────────────────────────
# COPY FILE TO CLIPBOARD (CF_HDROP)
# ─────────────────────────────────────────────────────────────

def _copy_file_to_clipboard(file_path: str) -> bool:
    """
    فایل رو با CF_HDROP به clipboard کپی میکنه — از strategy_registry استفاده میکنه.
    S1: win32clipboard CF_HDROP  →  S2: PowerShell SetFileDropList
    """
    from modules.strategy_registry import set_clipboard_file
    result = set_clipboard_file(file_path)
    if result.success:
        logger.info(f"✅ CF_HDROP set via S{result.strategy_used} ({result.strategy_name}): {file_path}")
    else:
        logger.error(f"❌ set_clipboard_file failed: {result.error}")
    return result.success


# ─────────────────────────────────────────────────────────────
# SEND WHATSAPP FILE
# ─────────────────────────────────────────────────────────────

def send_whatsapp_file(contact: str = "", phone: str = "", file_path: str = "") -> dict:
    """
    فایل رو از طریق واتساپ دسکتاپ میفرسته.
    روش: CF_HDROP clipboard → Ctrl+V در چت باکس → Enter

    اگه file_path == 'screenshot' اول اسکرین‌شات میگیره.
    """
    logger.info(f"📎 WhatsApp file → contact={contact!r} phone={phone!r} file={file_path!r}")

    # ── اسکرین‌شات ────────────────────────────────────────────
    if file_path.lower() in ("screenshot", "screen", "اسکرین‌شات", "اسکرین شات"):
        file_path = _take_screenshot()
        if not file_path:
            return {"success": False, "reply": "اسکرین‌شات گرفته نشد"}

    file_path = _normalize_file_path(file_path)
    if not file_path or not os.path.exists(file_path):
        return {"success": False, "reply": f"فایل پیدا نشد: {file_path}"}
    if not _is_safe_file_path(file_path):
        return {"success": False, "reply": "مسیر فایل امن نیست"}

    phone_clean   = _clean_phone(phone)
    contact_clean = _clean_contact(contact)

    # ── باز کردن chat ─────────────────────────────────────────
    if phone_clean:
        if not _open_chat_by_phone_url(phone_clean):
            if not _open_whatsapp():
                return {"success": False, "reply": "واتساپ باز نشد"}
            if not _search_contact_whatsapp(phone=phone_clean):
                return {"success": False, "reply": "مخاطب پیدا نشد"}
    elif contact_clean:
        if not _open_whatsapp():
            return {"success": False, "reply": "واتساپ باز نشد"}
        if not _search_contact_whatsapp(contact=contact_clean):
            return {"success": False, "reply": "مخاطب پیدا نشد"}
    else:
        return {"success": False, "reply": "شماره یا اسم مخاطب مشخص نشده"}

    # ── focus + کلیک روی chat input (window-relative) ─────────
    # مهم: اول focus و click، بعد clipboard — تا مطمئن بشیم
    # که پنجره کاملاً جلوئه وقتی Ctrl+V رو میزنیم.
    try:
        from modules.strategy_registry import focus_window

        hwnd = _find_window("WhatsApp")
        if hwnd:
            focus_window(hwnd)
            time.sleep(1.0)   # Restored stable window-focus delay

        pos = _get_chat_input_position("WhatsApp")
        if pos is None:
            sw, sh = pyautogui.size()
            click_x = sw // 2
            click_y = sh - 100
        else:
            click_x, click_y = pos

        logger.info(f"🖱️ Clicking file-chat input at ({click_x},{click_y}) using window-relative bottom area")
        pyautogui.click(click_x, click_y)
        time.sleep(0.5)   # post-click settle

        # ── کپی فایل به clipboard با CF_HDROP (بعد از focus) ────
        # تنها فایل‌های معتبر و غیر خالی پاس میشن
        fp_clean = file_path.strip()
        if not fp_clean:
            return {"success": False, "reply": "مسیر فایل خالی است"}
        if not _copy_file_to_clipboard(fp_clean):
            return {"success": False, "reply": "خطا در کپی فایل به clipboard"}
        time.sleep(0.3)   # clipboard settle before paste

        pyautogui.hotkey("ctrl", "v")
        time.sleep(2.5)   # واتساپ به زمان نیاز داره تا preview فایل رو بسازه

        pyautogui.press("enter")
        time.sleep(1.0)

        target = contact_clean or phone_clean
        logger.info(f"✅ File sent via CF_HDROP: {os.path.basename(file_path)}")
        return {"success": True, "reply": f"فایل '{os.path.basename(file_path)}' فرستاده شد به {target}"}

    except Exception as e:
        logger.error(f"❌ File send error: {e}")
        return {"success": False, "reply": f"ارسال فایل ناموفق: {e}"}


# ─────────────────────────────────────────────────────────────
# SEND TELEGRAM MESSAGE
# ─────────────────────────────────────────────────────────────

def send_telegram_message(contact: str = "", phone: str = "", message: str = "") -> dict:
    """پیام تلگرام میفرسته"""
    logger.info(f"📱 Telegram message → contact={contact} msg={message[:30]}")

    if not _open_telegram():
        return {"success": False, "reply": "تلگرام باز نشد"}

    time.sleep(1)

    # سرچ مخاطب (Ctrl+F در تلگرام)
    query = phone.strip() if phone.strip() else contact.strip()
    if query:
        pyautogui.hotkey("ctrl", "f")
        time.sleep(1)
        _win_copy(query)
        pyautogui.hotkey("ctrl", "v")
        time.sleep(1.5)
        pyautogui.press("enter")
        time.sleep(1)

    if message:
        from modules.strategy_registry import focus_window, type_text

        hwnd = _find_window("Telegram")
        if hwnd:
            focus_window(hwnd)

        pos = _get_chat_input_position("Telegram")
        if pos is None:
            sw, sh = pyautogui.size()
            click_x = sw // 2
            click_y = sh - 100
        else:
            click_x, click_y = pos

        pyautogui.click(click_x, click_y)
        time.sleep(0.5)
        type_text(message)
        time.sleep(0.3)
        pyautogui.press("enter")
        time.sleep(0.5)
        return {"success": True, "reply": f"پیام تلگرام فرستاده شد به {contact or phone}"}

    return {"success": True, "reply": f"چت تلگرام {contact or phone} باز شد"}


# ─────────────────────────────────────────────────────────────
# HANDLE MESSENGER CONTEXT
# وقتی context=messenger فعاله و کاربر پیام جدید میده
# ─────────────────────────────────────────────────────────────

_SEND_WORDS = {"بفرست", "ارسال کن", "send", "بزن", "ok", "اوکی", "باشه", "بده"}


def _strip_send_words(text: str) -> str:
    words = text.strip().split()
    while words and words[-1].lower() in _SEND_WORDS:
        words.pop()
    return " ".join(words).strip()


def _is_phone_number(text: str) -> bool:
    """بررسی میکنه که آیا متن شبیه شماره تلفنه"""
    import re
    cleaned = text.strip().replace(" ", "").replace("-", "")
    return bool(re.match(r'^\+?[\d]{8,15}$', cleaned))


def _resolve_file_path(file_hint: str) -> str:
    """
    مسیر واقعی فایل رو پیدا کن.
    اگه مسیر کامله → همونو برگردون.
    اگه اسم/کلمه‌ایه → تو Desktop و زیرفولدرهاش جستجو کن.
    """
    if not file_hint:
        return ""

    if file_hint.lower() in ("screenshot", "screen", "اسکرین شات", "اسکرین‌شات"):
        return "screenshot"

    candidate = _normalize_file_path(file_hint)
    if os.path.exists(candidate) and _is_safe_file_path(candidate):
        return candidate

    desktop = os.path.expanduser(r"~\Desktop")
    search_roots = [
        desktop,
        os.path.expanduser(r"~\Documents"),
        os.path.expanduser(r"~\Downloads"),
    ]

    # زیرفولدرهای Desktop (Body&Mind و ...) رو اول سرچ کن
    try:
        for item in os.listdir(desktop):
            full = os.path.join(desktop, item)
            if os.path.isdir(full):
                search_roots.insert(0, full)
    except Exception:
        pass

    hint_lower = file_hint.lower().strip()
    for root_dir in search_roots:
        try:
            for root, _, files in os.walk(root_dir):
                for fname in files:
                    if hint_lower in fname.lower():
                        resolved = os.path.normpath(os.path.join(root, fname))
                        if _is_safe_file_path(resolved):
                            return resolved
        except Exception:
            pass

    return ""


def _r(response: str, action: str = "asking") -> dict:
    return {"intent": "messenger", "action": action,
            "response": response, "success": True}


async def handle_messenger_context(
    client_id: int,
    text: str,
    websocket,
    ctx,
    executor=None,
) -> dict | None:
    """
    مدیریت پیام‌ها وقتی context=messenger فعاله.
    IMPORTANT: هیچ send_response مستقیمی نمیکنه — فقط dict برمیگردونه.
    سرور یه بار میفرسته. (fix duplicate)
    """
    app            = ctx.app_name
    wait           = ctx.waiting_for
    pending_action = ctx.extra.get("pending_action", "send_message")

    # ── منتظر شماره/اسم مخاطبیم ─────────────────────────────────
    if wait == "phone":
        contact_raw = text.strip()
        phone_m = re.search(r'(\+?[\d\s\-]{9,15})', contact_raw)
        if phone_m:
            # شماره تلفن → clean کن
            ctx.phone   = _clean_phone(phone_m.group(1))
            ctx.contact = ""
        else:
            # اسم مخاطب → کلمات زائد حذف کن
            ctx.contact = _clean_contact(contact_raw)
            ctx.phone   = ""

        target = ctx.phone or ctx.contact

        # اگه pending_file_attachment / pending_file داریم → مستقیم فایل بفرست
        pending_path = (
            ctx.pending_file_attachment
            or ctx.extra.get("pending_file_attachment", "")
            or ctx.pending_file
            or ctx.extra.get("pending_file_path", "")
        )
        if pending_path and (pending_action == "send_file" or "send_file" in str(pending_action)):
            actual_path = _resolve_file_path(pending_path) or pending_path
            if not os.path.exists(actual_path) and actual_path != "screenshot":
                ctx.waiting_for = "file_path"
                return _r(f"فایل '{pending_path}' رو پیدا نکردم. مسیر کامل فایل رو بده:")

            if app == "telegram":
                result = send_telegram_message(ctx.contact, ctx.phone, "")
            else:
                result = send_whatsapp_file(ctx.contact, ctx.phone, actual_path)

            ctx.waiting_for = "confirm"
            ctx.pending_file = ""
            ctx.pending_file_attachment = ""
            ctx.extra["pending_file_attachment"] = ""
            ctx.extra["pending_file_path"] = ""
            ctx.extra["pending_action"] = ""
            if result.get("success"):
                return _r(f"✅ فایل به {target} فرستاده شد!\nپیام دیگه‌ای میخوای؟", "send_file")
            else:
                return _r(f"❌ {result.get('reply', 'خطا')}\nدوباره امتحان کنیم؟", "error")

        # ارسال پیام معمولی → متن بخواه
        ctx.waiting_for = "message"
        return _r(f"📲 باشه — پیامت رو برای {target} بنویس:")

    # ── انتخاب فایل از لیست شماره‌دار ──────────────────────────
    if wait == "file_pick":
        files  = ctx.extra.get("pick_files", [])
        cwd    = ctx.extra.get("pick_cwd", "")
        app_p  = ctx.extra.get("pick_app", ctx.app_name or "whatsapp")
        target = ctx.phone or ctx.contact

        chosen = ""
        try:
            idx = int(text.strip()) - 1
            if 0 <= idx < len(files):
                chosen = os.path.normpath(os.path.join(cwd, files[idx]))
                chosen = _normalize_file_path(chosen)
            else:
                return _r(f"عدد بین ۱ تا {len(files)} وارد کن:")
        except ValueError:
            hint    = text.strip().lower()
            matched = [f for f in files if hint in f.lower()]
            if len(matched) == 1:
                chosen = os.path.normpath(os.path.join(cwd, matched[0]))
                chosen = _normalize_file_path(chosen)
            elif len(matched) > 1:
                numbered = "\n".join(f"  {i+1}. {f}" for i, f in enumerate(matched))
                return _r(f"چند فایل پیدا شد، عدد وارد کن:\n{numbered}")
            else:
                return _r("فایلی پیدا نشد. عدد از لیست رو وارد کن:")

        if not _is_safe_file_path(chosen) or not os.path.exists(chosen):
            return _r(f"❌ فایل پیدا نشد: {chosen}", "error")

        if not target:
            ctx.pending_file = chosen
            ctx.pending_file_attachment = chosen
            ctx.extra["pending_file_attachment"] = chosen
            ctx.extra["pending_file_path"] = chosen
            ctx.extra["pending_action"] = "send_file"
            ctx.last_action = "send_file"
            ctx.waiting_for = "phone"
            return _r(f"✅ فایل «{os.path.basename(chosen)}» انتخاب شد.\n"
                      f"شماره یا اسم مخاطب رو بده:")

        # نمایش پیش‌نمایش — کاربر باید تایید کنه قبل از ارسال (Choice D)
        app_fa  = "واتساپ" if app_p != "telegram" else "تلگرام"
        fname   = os.path.basename(chosen)
        ctx.extra["preview_file"] = chosen
        ctx.extra["preview_app"]  = app_p
        ctx.waiting_for = "send_preview"
        return _r(
            f"📤 آماده ارسال:\n"
            f"  📁 فایل: {fname}\n"
            f"  📱 به: {target}\n"
            f"  📲 از طریق: {app_fa}\n\n"
            f"تأیید کنم؟ (بله / خیر)",
            "preview"
        )

    # ── تأیید ارسال فایل (پیش‌نمایش) ───────────────────────────
    if wait == "send_preview":
        from modules.universal_context import is_yes, is_no
        chosen = ctx.extra.get("preview_file", "")
        app_p  = ctx.extra.get("preview_app", ctx.app_name or "whatsapp")

        if is_no(text):
            ctx.waiting_for = "file_pick"
            files = ctx.extra.get("pick_files", [])
            if files:
                numbered = "\n".join(f"  {i+1}. {f}" for i, f in enumerate(files))
                return _r(f"کنسل شد. کدوم فایل رو میخوای؟\n{numbered}")
            return _r("کنسل شد.", "cancelled")

        if not is_yes(text):
            return _r("بله یا خیر؟")

        if not chosen or not os.path.exists(chosen):
            ctx.reset()
            return _r(f"❌ فایل پیدا نشد: {chosen}", "error")

        if app_p == "telegram":
            result = send_telegram_message(ctx.contact, ctx.phone, chosen)
        else:
            result = send_whatsapp_file(ctx.contact, ctx.phone, chosen)

        ctx.waiting_for = "confirm"
        target = ctx.phone or ctx.contact
        if result.get("success"):
            ctx.extra["locked_phone"]   = ctx.phone
            ctx.extra["locked_contact"] = ctx.contact
            return _r(f"✅ فایل «{os.path.basename(chosen)}» به {target} فرستاده شد!\n"
                      f"پیام دیگه‌ای میخوای؟", "send_file")
        else:
            return _r(f"❌ {result.get('reply', 'خطا')}", "error")

    # ── مسیر فایل خواسته شده ────────────────────────────────────
    if wait == "file_path":
        actual_path = _resolve_file_path(text.strip()) or text.strip()
        if not os.path.exists(actual_path) and actual_path != "screenshot":
            return _r(f"این مسیر هم پیدا نشد. یه بار دیگه مسیر کامل فایل رو بده:")

        if app == "telegram":
            result = send_telegram_message(ctx.contact, ctx.phone, "")
        else:
            result = send_whatsapp_file(ctx.contact, ctx.phone, actual_path)

        ctx.waiting_for = "confirm"
        target = ctx.contact or ctx.phone or "مخاطب"
        if result.get("success"):
            return _r(f"✅ فایل به {target} فرستاده شد!\nپیام دیگه‌ای میخوای؟", "send_file")
        else:
            return _r(f"❌ {result.get('reply', 'خطا')}\nدوباره امتحان کنیم؟", "error")

    # ── منتظر متن پیام هستیم ─────────────────────────────────────
    if wait == "message":
        # اگه کاربر یه شماره تلفن داد → update contact (نه متن پیام)
        if _is_phone_number(text):
            ctx.phone   = _clean_phone(text)
            ctx.contact = ""
            ctx.waiting_for = "message"
            return _r(f"باشه، {ctx.phone} تنظیم شد. حالا پیامت رو بنویس:")

        # ─────────────────────────────────────────────────────────
        # IMPORTANT: وقتی منتظر متن پیامیم، هیچ کلمه‌ای رو به عنوان
        # دستور تفسیر نکن — کاربر ممکنه "باز کن" رو بخواد بفرسته!
        # فقط exit واقعی (تموم / کنسل / ...) context رو reset میکنه.
        # ─────────────────────────────────────────────────────────
        from modules.universal_context import EXIT_WORDS
        if any(w in text.lower() for w in EXIT_WORDS):
            ctx.reset()
            return _r("✅ کنسل شد. دستور جدیدت رو بگو.", "done")

        message = _strip_send_words(text)
        if not message:
            return _r("متن پیامت رو بنویس:")

        if not ctx.phone and not ctx.contact:
            ctx.waiting_for = "phone"
            return _r("شماره یا اسم مخاطب رو بگو:")

        logger.info(f"[Messenger] Sending via {app} to {ctx.contact or ctx.phone}: {message[:30]}")
        if app == "telegram":
            result = send_telegram_message(ctx.contact, ctx.phone, message)
        else:
            result = send_whatsapp_message(ctx.contact, ctx.phone, message)

        ctx.waiting_for = "confirm"
        target = ctx.contact or ctx.phone or "مخاطب"
        if result.get("success"):
            return _r(f"✅ پیام به {target} ارسال شد!\nپیام دیگه‌ای میخوای بفرستی؟", "send_message")
        else:
            return _r(f"❌ {result.get('reply', 'خطا')}\nدوباره امتحان کنیم؟", "error")

    # ── منتظر تایید ──────────────────────────────────────────────
    if wait == "confirm":
        from modules.universal_context import is_yes, is_no

        phone_m = re.search(r'(\+?[\d\s\-]{9,15})', text)
        if phone_m:
            ctx.phone   = _clean_phone(phone_m.group(1))   # ← cleaner اعمال میشه
            ctx.contact = ""
            ctx.waiting_for = "message"
            return _r(f"📲 رفتم سراغ {ctx.phone}. پیامت رو بگو:")

        if is_yes(text):
            ctx.waiting_for = "message"
            target = ctx.contact or ctx.phone or "همون مخاطب"
            return _r(f"باشه — پیام بعدی رو بگو ({target}):")

        if is_no(text):
            ctx.reset()
            return _r("✅ تموم. دستور جدیدت رو بگو.", "done")

        ctx.reset()
        return None

    return None

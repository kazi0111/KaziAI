"""
KAZI AI — Messenger Handler
WhatsApp Desktop (URI scheme + pyautogui) | Telegram Desktop (pyautogui)
"""
import os
import time
import logging
import subprocess
import urllib.parse
from typing import Dict, Optional

logger = logging.getLogger("KaziAI.Messenger")

try:
    import pyautogui
    import pyperclip
    PYAUTOGUI_OK = True
except ImportError:
    PYAUTOGUI_OK = False
    logger.warning("pyautogui/pyperclip نصب نیست — ارسال پیام محدود میشه")

try:
    import psutil
    PSUTIL_OK = True
except ImportError:
    PSUTIL_OK = False


# ────────────────────────────────────────────────────────────────────
# HELPER
# ────────────────────────────────────────────────────────────────────

def _clean_phone(phone: str) -> str:
    """شماره رو استاندارد می‌کنه: +98..."""
    if not phone:
        return ""
    p = phone.replace(" ", "").replace("-", "").replace("(", "").replace(")", "")
    if p.startswith("0098"):
        p = "+" + p[2:]
    elif p.startswith("098"):
        p = "+" + p[1:]
    elif p.startswith("09"):
        p = "+98" + p[1:]
    elif not p.startswith("+") and p.isdigit():
        p = "+" + p
    return p


def _is_running(name: str) -> bool:
    if not PSUTIL_OK:
        return False
    name_l = name.lower()
    for p in psutil.process_iter(["name"]):
        try:
            if name_l in p.info["name"].lower():
                return True
        except Exception:
            pass
    return False


def _focus_window(keyword: str):
    """focus دادن به پنجره با PowerShell"""
    script = f"""
Add-Type @"
using System;
using System.Runtime.InteropServices;
public class Win32 {{
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int n);
}}
"@
$proc = Get-Process | Where-Object {{$_.MainWindowTitle -like "*{keyword}*"}} | Select-Object -First 1
if ($proc) {{
    [Win32]::ShowWindow($proc.MainWindowHandle, 9)
    [Win32]::SetForegroundWindow($proc.MainWindowHandle)
}}
"""
    try:
        subprocess.run(["powershell", "-c", script],
                       capture_output=True, timeout=5, creationflags=0x08000000)
    except Exception:
        pass


def _launch_app(app_name: str, wait: float = 4.0):
    try:
        subprocess.Popen(f'start "" "{app_name}"', shell=True,
                         creationflags=0x08000000)
        time.sleep(wait)
    except Exception:
        pass


# ────────────────────────────────────────────────────────────────────
# MESSENGER HANDLER
# ────────────────────────────────────────────────────────────────────

class MessengerHandler:
    def __init__(self, config: Dict = None):
        self.telegram_token = ""
        if config:
            self.telegram_token = config.get("telegram", {}).get("bot_token", "")

    # ════════════════════════════════════════════════════════
    # WHATSAPP
    # ════════════════════════════════════════════════════════

    def send_whatsapp_message(self,
                              phone: str = "",
                              message: str = "",
                              contact: str = "") -> Dict:
        phone = _clean_phone(phone or contact)

        # ── روش ۱: WhatsApp URI scheme ──────────────────────────────
        try:
            encoded = urllib.parse.quote(message)
            if phone:
                uri = f"whatsapp://send?phone={phone}&text={encoded}"
            else:
                uri = f"whatsapp://send?text={encoded}"

            subprocess.Popen(f'start "" "{uri}"', shell=True,
                             creationflags=0x08000000)
            time.sleep(4)

            # اگه شماره داشتیم و whatsapp باز شد → Enter برای ارسال
            if phone and PYAUTOGUI_OK:
                _focus_window("WhatsApp")
                time.sleep(2)
                pyautogui.press("enter")
                time.sleep(0.5)

            target = phone or contact or "مخاطب"
            return {"success": True,
                    "message": f"✅ پیام واتساپ به {target} ارسال شد"}

        except Exception as e:
            logger.warning(f"[WA] URI scheme failed: {e} — trying pyautogui")

        # ── روش ۲: pyautogui fallback ────────────────────────────────
        return self._whatsapp_pyautogui(phone, message, contact)

    def send_whatsapp_file(self,
                           phone: str = "",
                           file_path: str = "",
                           contact: str = "",
                           caption: str = "") -> Dict:
        if not PYAUTOGUI_OK:
            return {"success": False, "error": "pyautogui نصب نیست"}
        if not os.path.exists(file_path):
            return {"success": False, "error": f"❌ فایل پیدا نشد: {file_path}"}

        phone = _clean_phone(phone or contact)

        open_r = self._open_whatsapp()
        if not open_r["success"]:
            return open_r

        nav_r = self._navigate_to_contact(phone, contact)
        if not nav_r["success"]:
            return nav_r

        try:
            # Attach با Ctrl+O (در اکثر نسخه‌های WhatsApp Desktop)
            pyautogui.hotkey("ctrl", "o")
            time.sleep(2)

            # تایپ مسیر فایل در dialog
            pyperclip.copy(os.path.abspath(file_path))
            pyautogui.hotkey("ctrl", "a")
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.5)
            pyautogui.press("enter")
            time.sleep(2)

            # caption
            if caption:
                pyperclip.copy(caption)
                pyautogui.hotkey("ctrl", "v")
                time.sleep(0.3)

            pyautogui.press("enter")
            time.sleep(0.5)

            target = phone or contact or "مخاطب"
            return {"success": True,
                    "message": f"✅ فایل به {target} ارسال شد"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _open_whatsapp(self) -> Dict:
        if _is_running("whatsapp"):
            _focus_window("WhatsApp")
            time.sleep(1)
            return {"success": True}
        _launch_app("WhatsApp", wait=5)
        _focus_window("WhatsApp")
        if _is_running("whatsapp"):
            return {"success": True}
        return {"success": False, "error": "❌ WhatsApp باز نشد"}

    def _navigate_to_contact(self, phone: str, name: str) -> Dict:
        if not PYAUTOGUI_OK:
            return {"success": False, "error": "pyautogui نصب نیست"}
        try:
            time.sleep(0.5)
            pyautogui.hotkey("ctrl", "n")   # New chat
            time.sleep(1.5)
            search = phone if phone else name
            pyperclip.copy(search)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(2)
            pyautogui.press("down")
            time.sleep(0.3)
            pyautogui.press("enter")
            time.sleep(1.5)
            return {"success": True}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _whatsapp_pyautogui(self, phone: str, message: str, contact: str) -> Dict:
        if not PYAUTOGUI_OK:
            return {"success": False, "error": "❌ pyautogui نصب نیست"}

        open_r = self._open_whatsapp()
        if not open_r["success"]:
            return open_r

        nav_r = self._navigate_to_contact(phone, contact)
        if not nav_r["success"]:
            return nav_r

        try:
            pyperclip.copy(message)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.4)
            pyautogui.press("enter")
            target = phone or contact or "مخاطب"
            return {"success": True,
                    "message": f"✅ پیام واتساپ به {target} ارسال شد"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ════════════════════════════════════════════════════════
    # TELEGRAM
    # ════════════════════════════════════════════════════════

    def send_telegram_message(self,
                              contact: str = "",
                              phone: str = "",
                              message: str = "") -> Dict:
        # ── روش ۱: URI scheme (برای username) ───────────────────────
        if contact and not contact.startswith("+"):
            try:
                username = contact.lstrip("@")
                encoded  = urllib.parse.quote(message)
                uri      = f"tg://resolve?domain={username}&text={encoded}"
                subprocess.Popen(f'start "" "{uri}"', shell=True,
                                 creationflags=0x08000000)
                time.sleep(3)
                if PYAUTOGUI_OK:
                    _focus_window("Telegram")
                    time.sleep(1)
                    pyautogui.press("enter")
                return {"success": True,
                        "message": f"✅ پیام تلگرام به @{username} ارسال شد"}
            except Exception as e:
                logger.warning(f"[TG] URI failed: {e}")

        # ── روش ۲: Bot API (اگه token داریم) ─────────────────────────
        if self.telegram_token and phone:
            return self._telegram_bot_api(phone, message)

        # ── روش ۳: pyautogui ─────────────────────────────────────────
        return self._telegram_pyautogui(contact, phone, message)

    def _telegram_bot_api(self, chat_id: str, message: str) -> Dict:
        try:
            import requests
            url  = f"https://api.telegram.org/bot{self.telegram_token}/sendMessage"
            resp = requests.post(url, json={"chat_id": chat_id, "text": message}, timeout=10)
            if resp.ok:
                return {"success": True, "message": "✅ پیام تلگرام ارسال شد"}
            return {"success": False, "error": resp.text}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _telegram_pyautogui(self, contact: str, phone: str, message: str) -> Dict:
        if not PYAUTOGUI_OK:
            return {"success": False, "error": "pyautogui نصب نیست"}

        if not _is_running("telegram"):
            _launch_app("Telegram", wait=5)
        _focus_window("Telegram")
        time.sleep(1)

        try:
            pyautogui.hotkey("ctrl", "f")   # Search in Telegram Desktop
            time.sleep(1)
            search = contact or phone or ""
            pyperclip.copy(search)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(2)
            pyautogui.press("down")
            time.sleep(0.3)
            pyautogui.press("enter")
            time.sleep(1)
            pyperclip.copy(message)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.4)
            pyautogui.press("enter")
            target = contact or phone or "مخاطب"
            return {"success": True,
                    "message": f"✅ پیام تلگرام به {target} ارسال شد"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def send_telegram_file(self,
                           contact: str = "",
                           phone: str = "",
                           file_path: str = "",
                           caption: str = "") -> Dict:
        if self.telegram_token:
            return self._telegram_bot_file(phone or contact, file_path, caption)
        return self._telegram_file_pyautogui(contact, phone, file_path, caption)

    def _telegram_bot_file(self, chat_id: str, file_path: str, caption: str) -> Dict:
        try:
            import requests
            if not os.path.exists(file_path):
                return {"success": False, "error": f"فایل پیدا نشد: {file_path}"}
            url  = f"https://api.telegram.org/bot{self.telegram_token}/sendDocument"
            with open(file_path, "rb") as f:
                resp = requests.post(url,
                                     data={"chat_id": chat_id, "caption": caption},
                                     files={"document": f}, timeout=30)
            if resp.ok:
                return {"success": True, "message": "✅ فایل تلگرام ارسال شد"}
            return {"success": False, "error": resp.text}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def _telegram_file_pyautogui(self, contact, phone, file_path, caption) -> Dict:
        if not PYAUTOGUI_OK:
            return {"success": False, "error": "pyautogui نصب نیست"}
        if not os.path.exists(file_path):
            return {"success": False, "error": f"❌ فایل پیدا نشد: {file_path}"}

        # باز کردن مکالمه
        nav_r = self._telegram_pyautogui(contact, phone, "")
        if not nav_r["success"]:
            return nav_r

        try:
            # Ctrl+O → attach file
            pyautogui.hotkey("ctrl", "o")
            time.sleep(2)
            pyperclip.copy(os.path.abspath(file_path))
            pyautogui.hotkey("ctrl", "a")
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.5)
            pyautogui.press("enter")
            time.sleep(1.5)
            if caption:
                pyperclip.copy(caption)
                pyautogui.hotkey("ctrl", "v")
                time.sleep(0.3)
            pyautogui.press("enter")
            return {"success": True, "message": "✅ فایل تلگرام ارسال شد"}
        except Exception as e:
            return {"success": False, "error": str(e)}

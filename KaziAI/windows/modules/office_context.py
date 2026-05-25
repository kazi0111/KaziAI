"""
Office Context Handler — Word / Excel / PowerPoint
وقتی کازی توی یه برنامه آفیس هست، دستورات رو با keyboard shortcut اجرا میکنه
"""
import time
import logging

logger = logging.getLogger("KaziAI.OfficeContext")

# ── کلمات تشخیص intent ─────────────────────────────────────────────
TYPE_WORDS = [
    "بنویس", "تایپ کن", "write", "type", "اضافه کن", "بزن", "بگذار"
]
SAVE_WORDS = ["ذخیره", "save", "سیو", "ctrl s"]
BOLD_WORDS = ["bold", "بولد", "ضخیم", "درشت کن", "توپر"]
ITALIC_WORDS = ["italic", "ایتالیک", "کج کن", "مایل"]
UNDERLINE_WORDS = ["underline", "زیرخط", "آندرلاین", "خط زیر"]
NEW_LINE_WORDS = ["خط جدید", "new line", "enter", "پاراگراف جدید", "صفحه جدید"]
UNDO_WORDS = ["برگردون", "undo", "لغو", "ctrl z", "آخریو برگردون"]
REDO_WORDS = ["دوباره", "redo", "ctrl y", "تکرار"]
SELECT_ALL_WORDS = ["همه رو انتخاب", "select all", "ctrl a", "همه"]
COPY_WORDS = ["کپی کن", "copy", "ctrl c"]
PASTE_WORDS = ["پیست کن", "paste", "ctrl v", "بچسبون"]
CUT_WORDS = ["cut", "برش", "ctrl x"]
FIND_WORDS = ["پیدا کن", "جستجو", "find", "ctrl f", "search"]
PRINT_WORDS = ["پرینت", "print", "چاپ", "ctrl p"]
CLOSE_WORDS = ["ببند", "close", "خروج", "alt f4"]
ZOOM_IN_WORDS = ["zoom in", "بزرگ‌تر", "بزرگ کن"]
ZOOM_OUT_WORDS = ["zoom out", "کوچک‌تر", "کوچک کن"]
NEW_FILE_WORDS = ["فایل جدید", "new file", "ctrl n", "سند جدید"]
OPEN_FILE_WORDS = ["باز کن", "open file", "ctrl o", "فایل باز کن"]


def _detect_intent(text: str) -> str:
    t = text.lower()
    if any(w in t for w in TYPE_WORDS):
        return "type"
    if any(w in t for w in SAVE_WORDS):
        return "save"
    if any(w in t for w in BOLD_WORDS):
        return "bold"
    if any(w in t for w in ITALIC_WORDS):
        return "italic"
    if any(w in t for w in UNDERLINE_WORDS):
        return "underline"
    if any(w in t for w in NEW_LINE_WORDS):
        return "new_line"
    if any(w in t for w in UNDO_WORDS):
        return "undo"
    if any(w in t for w in REDO_WORDS):
        return "redo"
    if any(w in t for w in SELECT_ALL_WORDS):
        return "select_all"
    if any(w in t for w in COPY_WORDS):
        return "copy"
    if any(w in t for w in PASTE_WORDS):
        return "paste"
    if any(w in t for w in CUT_WORDS):
        return "cut"
    if any(w in t for w in FIND_WORDS):
        return "find"
    if any(w in t for w in PRINT_WORDS):
        return "print"
    if any(w in t for w in ZOOM_IN_WORDS):
        return "zoom_in"
    if any(w in t for w in ZOOM_OUT_WORDS):
        return "zoom_out"
    if any(w in t for w in NEW_FILE_WORDS):
        return "new_file"
    return "general"


def _extract_text_to_type(text: str) -> str:
    """استخراج متنی که باید تایپ بشه"""
    for kw in ["بنویس ", "تایپ کن ", "write ", "type ", "اضافه کن ", "بگذار ", "بزن "]:
        if kw in text:
            return text.split(kw, 1)[1].strip()
    return text.strip()


async def handle_office_context(
    client_id: int,
    text: str,
    websocket,
    ctx
) -> bool:
    """
    Handle دستور در context برنامه آفیس
    True → handle شد
    False → باید به AI بره
    """
    from modules.universal_context import send_response
    import pyautogui
    import pyperclip

    app_map = {
        "word": "Word", "ورد": "Word",
        "excel": "Excel", "اکسل": "Excel",
        "powerpoint": "PowerPoint", "پاورپوینت": "PowerPoint",
    }
    app_display = app_map.get(ctx.app_name, ctx.app_name)

    intent = _detect_intent(text)

    if intent == "type":
        content = _extract_text_to_type(text)
        try:
            pyperclip.copy(content)
            pyautogui.hotkey("ctrl", "v")
            time.sleep(0.3)
            await send_response(websocket, f"✅ نوشتم: {content[:60]}")
        except Exception as e:
            await send_response(websocket, f"❌ خطا در تایپ: {e}")
        return True

    elif intent == "save":
        try:
            pyautogui.hotkey("ctrl", "s")
            time.sleep(0.5)
            await send_response(websocket, f"✅ {app_display} ذخیره شد")
        except Exception as e:
            await send_response(websocket, f"❌ خطا: {e}")
        return True

    elif intent == "bold":
        pyautogui.hotkey("ctrl", "b")
        await send_response(websocket, "✅ **Bold** اعمال شد")
        return True

    elif intent == "italic":
        pyautogui.hotkey("ctrl", "i")
        await send_response(websocket, "✅ *Italic* اعمال شد")
        return True

    elif intent == "underline":
        pyautogui.hotkey("ctrl", "u")
        await send_response(websocket, "✅ Underline اعمال شد")
        return True

    elif intent == "new_line":
        if "صفحه" in text:
            pyautogui.hotkey("ctrl", "enter")
            await send_response(websocket, "✅ صفحه جدید اضافه شد")
        else:
            pyautogui.press("enter")
            await send_response(websocket, "✅ خط جدید")
        return True

    elif intent == "undo":
        pyautogui.hotkey("ctrl", "z")
        await send_response(websocket, "✅ لغو شد")
        return True

    elif intent == "redo":
        pyautogui.hotkey("ctrl", "y")
        await send_response(websocket, "✅ دوباره انجام شد")
        return True

    elif intent == "select_all":
        pyautogui.hotkey("ctrl", "a")
        await send_response(websocket, "✅ همه انتخاب شد")
        return True

    elif intent == "copy":
        pyautogui.hotkey("ctrl", "c")
        await send_response(websocket, "✅ کپی شد")
        return True

    elif intent == "paste":
        pyautogui.hotkey("ctrl", "v")
        await send_response(websocket, "✅ پیست شد")
        return True

    elif intent == "cut":
        pyautogui.hotkey("ctrl", "x")
        await send_response(websocket, "✅ برش خورد")
        return True

    elif intent == "find":
        query = text
        for kw in ["پیدا کن ", "جستجو کن ", "find ", "search "]:
            if kw in text.lower():
                query = text.lower().split(kw, 1)[1].strip()
                break
        pyautogui.hotkey("ctrl", "f")
        time.sleep(0.5)
        if query and query != text:
            import pyperclip
            pyperclip.copy(query)
            pyautogui.hotkey("ctrl", "v")
        await send_response(websocket, f"🔍 جستجو باز شد")
        return True

    elif intent == "print":
        pyautogui.hotkey("ctrl", "p")
        await send_response(websocket, "🖨️ پنجره پرینت باز شد")
        return True

    elif intent == "zoom_in":
        pyautogui.hotkey("ctrl", "+")
        await send_response(websocket, "🔍 بزرگ‌تر شد")
        return True

    elif intent == "zoom_out":
        pyautogui.hotkey("ctrl", "-")
        await send_response(websocket, "🔍 کوچک‌تر شد")
        return True

    elif intent == "new_file":
        pyautogui.hotkey("ctrl", "n")
        await send_response(websocket, f"✅ {app_display} جدید باز شد")
        return True

    # دستور ناشناخته — به AI بده
    return False

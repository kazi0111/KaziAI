"""
KAZI AI — Universal Context Manager
مدیریت context فعال (سایت / پوشه / اپ) و مکالمات چند مرحله‌ای
"""
import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, Optional, Any

logger = logging.getLogger("KaziAI.Context")

# ────────────────────────────────────────────────────────────────────
# DATA CLASSES
# ────────────────────────────────────────────────────────────────────

@dataclass
class ClientContext:
    # context فعلی (browser / folder / app)
    context_type: Optional[str] = None   # "browser" | "folder" | None
    context_value: Optional[str] = None  # URL یا مسیر

    # مکالمه چند مرحله‌ای — منتظر اطلاعات ناقص
    pending_action:  Optional[str] = None   # e.g. "messenger_send_message"
    pending_params:  Dict          = field(default_factory=dict)
    pending_missing: Optional[str] = None   # کدام فیلد کمه

    # آخرین نتیجه برای reference
    last_result: Optional[Dict] = None
    last_text:   Optional[str]  = None


_contexts: Dict[int, ClientContext] = {}


def get_context(client_id: int) -> ClientContext:
    if client_id not in _contexts:
        _contexts[client_id] = ClientContext()
    return _contexts[client_id]


def set_context(client_id: int, ctx: ClientContext):
    _contexts[client_id] = ctx


def remove_context(client_id: int):
    _contexts.pop(client_id, None)


# ────────────────────────────────────────────────────────────────────
# HELPERS
# ────────────────────────────────────────────────────────────────────

async def send_response(websocket, text: str):
    await websocket.send_json({
        "type": "response",
        "result": {
            "success":   True,
            "response":  text,
            "data":      None,
            "data_type": "text",
            "intent":    "context",
            "action":    "handled",
            "lang":      "fa",
            "timestamp": datetime.now().isoformat(),
        }
    })


async def send_question(websocket, question: str):
    await websocket.send_json({
        "type": "response",
        "result": {
            "success":   True,
            "response":  question,
            "data":      None,
            "data_type": "text",
            "intent":    "context",
            "action":    "asking",
            "lang":      "fa",
            "timestamp": datetime.now().isoformat(),
        }
    })


# ────────────────────────────────────────────────────────────────────
# MISSING PARAM HELPERS
# ────────────────────────────────────────────────────────────────────

def _check_missing(action: str, params: dict) -> Optional[str]:
    if action in ("messenger_send_message", "messenger_send_file"):
        if not params.get("phone") and not params.get("contact"):
            return "phone"
        if action == "messenger_send_message" and not params.get("message"):
            return "message"
        if action == "messenger_send_file" and not params.get("file_path"):
            return "file_path"
    elif action == "email_send":
        if not params.get("to"):
            return "to"
        if not params.get("subject"):
            return "subject"
        if not params.get("body"):
            return "body"
    return None


_QUESTIONS: Dict[str, str] = {
    "phone":     "شماره یا اسم مخاطب رو بگو:",
    "message":   "متن پیامت رو بنویس:",
    "file_path": "مسیر فایل یا اسمش رو بگو:",
    "to":        "آدرس ایمیل گیرنده رو بگو:",
    "subject":   "موضوع ایمیل چیه؟",
    "body":      "متن ایمیل رو بنویس:",
}

# کلماتی که کاربر ممکنه در پایان متن ارسال بده (نباید به محتوا اضافه بشن)
_SEND_WORDS = {"بفرست", "ارسال کن", "send", "بزن", "ok", "اوکی", "باشه", "بده"}


def _strip_send_words(text: str) -> str:
    words = text.strip().split()
    while words and words[-1].lower() in _SEND_WORDS:
        words.pop()
    return " ".join(words).strip()


# ────────────────────────────────────────────────────────────────────
# MAIN ENTRY POINT
# ────────────────────────────────────────────────────────────────────

async def handle_universal_context(
    client_id: int,
    text: str,
    websocket,
    executor,
) -> Optional[Dict]:
    """
    اگه context یا pending داریم → handle میکنه و dict برمیگردونه
    اگه نه → None برمیگردونه تا AI پروسس کنه
    """
    ctx = get_context(client_id)

    # ── ۱. Pending: منتظر اطلاعات ناقص هستیم ─────────────────────────
    if ctx.pending_action and ctx.pending_missing:
        return await _handle_pending(client_id, text, websocket, executor, ctx)

    # ── ۲. Browser context فعال ──────────────────────────────────────
    if ctx.context_type == "browser" and ctx.context_value:
        return await _handle_browser_context(client_id, text, websocket, executor, ctx)

    return None


# ────────────────────────────────────────────────────────────────────
# PENDING HANDLER
# ────────────────────────────────────────────────────────────────────

async def _handle_pending(client_id, text, websocket, executor, ctx):
    action  = ctx.pending_action
    params  = dict(ctx.pending_params)
    missing = ctx.pending_missing

    # مقدار کاربر رو بگیر (کلمات اضافی مثل "بفرست" رو حذف کن)
    user_value = _strip_send_words(text)
    if not user_value:
        await send_question(websocket, _QUESTIONS.get(missing, f"لطفاً {missing} رو بگو:"))
        return {"success": True, "intent": "context", "action": "asking",
                "response": _QUESTIONS.get(missing, ""), "lang": "fa",
                "timestamp": datetime.now().isoformat()}

    params[missing] = user_value

    # چک کن آیا هنوز چیزی کمه
    next_missing = _check_missing(action, params)
    if next_missing:
        ctx.pending_missing = next_missing
        ctx.pending_params  = params
        set_context(client_id, ctx)
        q = _QUESTIONS.get(next_missing, f"لطفاً {next_missing} رو بگو:")
        await send_question(websocket, q)
        return {"success": True, "intent": "context", "action": "asking",
                "response": q, "lang": "fa",
                "timestamp": datetime.now().isoformat()}

    # همه اطلاعات داریم → پاک کن و execute کن
    ctx.pending_action  = None
    ctx.pending_missing = None
    ctx.pending_params  = {}
    set_context(client_id, ctx)

    # ساختن cmd و execute
    parts  = action.split("_", 1)
    intent = parts[0]
    act    = parts[1] if len(parts) > 1 else action

    cmd = {
        "intent": intent,
        "action": act,
        "params": params,
        "lang":   "fa",
        "reply":  "",
    }
    result = await _execute_parsed(executor, cmd)
    return result


# ────────────────────────────────────────────────────────────────────
# BROWSER CONTEXT HANDLER
# ────────────────────────────────────────────────────────────────────

# کلماتی که نشون میده کاربر میخواد از browser context خارج بشه
_BROWSER_EXIT_WORDS = {
    "ایمیل", "email", "واتساپ", "whatsapp", "تلگرام", "telegram",
    "خاموش", "shutdown", "ریستارت", "restart", "اطلاعات سیستم",
    "برنامه باز کن", "open app",
}


async def _handle_browser_context(client_id, text, websocket, executor, ctx):
    text_lower = text.lower()

    # اگه دستور مربوط به browser نیست → context رو پاک کن، بذار AI handle کنه
    if any(p in text_lower for p in _BROWSER_EXIT_WORDS):
        ctx.context_type  = None
        ctx.context_value = None
        set_context(client_id, ctx)
        return None

    try:
        from modules.browser_handler import get_browser_handler
        handler = get_browser_handler()
        if handler and handler.current_url:
            ai = getattr(executor, "ai", None)
            result = await handler.execute_on_current_page(text, ai)
            if result:
                result.setdefault("timestamp", datetime.now().isoformat())
                return result
    except Exception as e:
        logger.error(f"[Context] Browser context error: {e}")

    return None


# ────────────────────────────────────────────────────────────────────
# EXECUTE PARSED COMMAND
# ────────────────────────────────────────────────────────────────────

async def _execute_parsed(executor, cmd: Dict) -> Dict:
    """execute یه command که قبلاً parse شده"""
    try:
        if hasattr(executor, "execute_parsed"):
            return await executor.execute_parsed(cmd)
        # fallback
        return {
            "success":   False,
            "error":     "execute_parsed not available",
            "response":  "خطای داخلی",
            "intent":    cmd.get("intent", ""),
            "action":    cmd.get("action", ""),
            "lang":      "fa",
            "timestamp": datetime.now().isoformat(),
        }
    except Exception as e:
        return {
            "success":   False,
            "error":     str(e),
            "response":  f"خطا: {e}",
            "intent":    cmd.get("intent", ""),
            "action":    cmd.get("action", ""),
            "lang":      "fa",
            "timestamp": datetime.now().isoformat(),
        }


# ────────────────────────────────────────────────────────────────────
# SET CONTEXT FROM RESULT
# ────────────────────────────────────────────────────────────────────

def set_context_from_result(client_id: int, result: Dict, text: str):
    """بعد از execute، context رو به‌روز کن"""
    if not result:
        return

    ctx = get_context(client_id)
    ctx.last_result = result
    ctx.last_text   = text

    intent = result.get("intent", "")
    action = result.get("action", "")
    data   = result.get("data") or {}

    # ── اگه pending state داریم از result ──────────────────────────
    if action == "asking":
        ctx.pending_action  = result.get("pending_action", "")
        ctx.pending_params  = result.get("pending_params", {})
        ctx.pending_missing = result.get("pending_missing", "")
        set_context(client_id, ctx)
        return

    # ── Browser context ────────────────────────────────────────────
    if intent == "browser" and action in ("navigate",) and result.get("success"):
        url = (data.get("url") if isinstance(data, dict) else None) or ""
        if url:
            ctx.context_type  = "browser"
            ctx.context_value = url
            logger.info(f"[Context] Browser context → {url}")

    elif intent == "system" and action == "open_url" and result.get("success"):
        # open_url هم browser context ست میکنه
        params = result.get("params") or {}
        url = params.get("url", "")
        if url:
            ctx.context_type  = "browser"
            ctx.context_value = url

    set_context(client_id, ctx)

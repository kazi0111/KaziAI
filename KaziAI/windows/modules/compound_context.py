"""
KaziAI — Compound Context Handler
-----------------------------------
مدیریت دستورات چند مرحله‌ای:
  email_files    : فایل‌های یه فولدر رو با attachment ایمیل میکنه
  whatsapp_files : فایل‌های یه فولدر رو واتساپ میکنه
  telegram_files : فایل‌های یه فولدر رو تلگرام میکنه

Flow email_files:
  1. پیدا کردن فولدر + لیست فایل‌ها
  2. گرفتن ایمیل گیرنده (اگه نداریم)
  3. گرفتن subject
  4. گرفتن متن ایمیل
  5. نشون دادن preview و تأیید گرفتن
  6. ارسال با attachment
"""

import os
import logging
import re

logger = logging.getLogger("KaziAI.Compound")


# ─────────────────────────────────────────────────────────────
# helpers
# ─────────────────────────────────────────────────────────────

def _get_files_in_folder(folder_path: str) -> list:
    """لیست فایل‌های مستقیم داخل یه فولدر (نه recursive)"""
    if not os.path.isdir(folder_path):
        return []
    try:
        return sorted(
            os.path.join(folder_path, f)
            for f in os.listdir(folder_path)
            if os.path.isfile(os.path.join(folder_path, f))
        )
    except Exception:
        return []


def _resolve_folder(raw: str) -> str:
    """
    مسیر فولدر رو resolve میکنه.
    اگه مسیر کامل و معتبره → همونو برمیگردونه.
    وگرنه زیر Desktop جستجو میکنه.
    """
    if not raw:
        return ""
    if os.path.isdir(raw):
        return os.path.normpath(raw)

    desktop = os.path.expanduser(r"~\Desktop")

    # تلاش مستقیم زیر Desktop
    candidate = os.path.join(desktop, raw.lstrip("\\/"))
    if os.path.isdir(candidate):
        return os.path.normpath(candidate)

    # جستجوی بازگشتی زیر Desktop (برای پیدا کردن اسم‌های تقریبی)
    target = raw.lower().strip().strip("\\/")
    try:
        for root, dirs, _ in os.walk(desktop):
            for d in dirs:
                if target in d.lower():
                    return os.path.normpath(os.path.join(root, d))
    except Exception:
        pass

    return ""


def _r(response: str, action: str = "asking") -> dict:
    return {
        "intent":   "compound",
        "action":   action,
        "response": response,
        "success":  True,
    }


# ─────────────────────────────────────────────────────────────
# main entry
# ─────────────────────────────────────────────────────────────

async def handle_compound_context(
    client_id: int,
    text: str,
    websocket,
    ctx,
    executor=None,
) -> dict | None:
    """
    None  → به AI بده
    dict  → handle شد
    """
    op = ctx.extra.get("compound_op", "")

    if op == "email_files":
        return await _email_files_flow(text, ctx, executor)
    elif op in ("whatsapp_files", "telegram_files"):
        return await _messenger_files_flow(text, ctx, executor)

    return None


# ─────────────────────────────────────────────────────────────
# EMAIL FILES FLOW
# ─────────────────────────────────────────────────────────────

async def _email_files_flow(text: str, ctx, executor) -> dict | None:
    wait   = ctx.waiting_for
    folder = ctx.extra.get("compound_folder", "")
    text   = text.strip()

    # ── گرفتن ایمیل گیرنده ──────────────────────────────────
    if wait == "email_to":
        # ممکنه ایمیل تو متن باشه
        email_m = re.search(r'[\w.\-+]+@[\w.\-]+\.\w+', text)
        to = email_m.group(0) if email_m else text
        if "@" not in to or "." not in to.split("@")[-1]:
            return _r("آدرس ایمیل معتبر نیست. دوباره وارد کن:")
        ctx.extra["email_to"] = to
        ctx.waiting_for = "email_subject"
        return _r(f"✅ گیرنده: {to}\nموضوع ایمیل چی باشه؟")

    # ── گرفتن subject ─────────────────────────────────────────
    if wait == "email_subject":
        ctx.extra["email_subject"] = text
        ctx.waiting_for = "email_body"
        return _r(
            "متن ایمیل چی باشه؟\n"
            "(اگه متن نمیخوای بگو: «بدون متن»)"
        )

    # ── گرفتن body و نمایش preview ────────────────────────────
    if wait == "email_body":
        no_body = ["بدون متن", "ندارم", "خالی", "نه", "empty", "none", "بدون", "نمیخوام"]
        body = "" if any(w in text.lower() for w in no_body) else text
        ctx.extra["email_body"] = body

        files = _get_files_in_folder(folder)
        if not files:
            ctx.reset()
            return _r(f"❌ هیچ فایلی در این فولدر پیدا نشد:\n{folder}", "error")

        to      = ctx.extra.get("email_to", "")
        subject = ctx.extra.get("email_subject", "")
        names   = "\n".join(f"  • {os.path.basename(f)}" for f in files)

        ctx.waiting_for = "email_confirm"
        return _r(
            f"تأیید ارسال:\n"
            f"📧 به: {to}\n"
            f"📌 موضوع: {subject}\n"
            f"💬 متن: {body or '(بدون متن)'}\n"
            f"📎 {len(files)} فایل:\n{names}\n\n"
            f"ارسال کنم؟ (بله / خیر)",
            "confirm"
        )

    # ── تأیید نهایی و ارسال ───────────────────────────────────
    if wait == "email_confirm":
        from modules.universal_context import is_yes, is_no

        if is_no(text):
            ctx.reset()
            return _r("✅ کنسل شد. دستور جدیدت رو بگو.", "cancelled")

        if not is_yes(text):
            return _r("بله یا خیر؟")

        files   = _get_files_in_folder(folder)
        to      = ctx.extra.get("email_to", "")
        subject = ctx.extra.get("email_subject", "")
        body    = ctx.extra.get("email_body", "")

        if not executor:
            ctx.reset()
            return _r("❌ خطای داخلی: executor در دسترس نیست", "error")

        result = executor.email.send_email_with_attachments(to, subject, body, files)
        ctx.reset()
        if result.get("success"):
            msg = result.get("message", "ایمیل ارسال شد")
            warn = result.get("warning", "")
            return _r(f"✅ {msg}{chr(10) + '⚠️ ' + warn if warn else ''}", "done")
        else:
            return _r(f"❌ خطا در ارسال: {result.get('error', '')}", "error")

    return None


# ─────────────────────────────────────────────────────────────
# MESSENGER FILES FLOW (WhatsApp / Telegram)
# ─────────────────────────────────────────────────────────────

async def _messenger_files_flow(text: str, ctx, executor) -> dict | None:
    wait   = ctx.waiting_for
    folder = ctx.extra.get("compound_folder", "")
    op     = ctx.extra.get("compound_op", "")
    app_fa = "واتساپ" if "whatsapp" in op else "تلگرام"
    text   = text.strip()

    # ── گرفتن شماره/مخاطب ────────────────────────────────────
    if wait == "phone":
        from modules.messenger_context import _clean_phone, _clean_contact
        phone_m = re.search(r'(\+?[\d\s\-]{8,15})', text)
        if phone_m:
            ctx.extra["w_phone"]   = _clean_phone(phone_m.group(1))
            ctx.extra["w_contact"] = ""
        else:
            ctx.extra["w_contact"] = _clean_contact(text)
            ctx.extra["w_phone"]   = ""

        files  = _get_files_in_folder(folder)
        target = ctx.extra.get("w_phone") or ctx.extra.get("w_contact", "")

        if not files:
            ctx.reset()
            return _r(f"❌ هیچ فایلی در {folder} پیدا نشد", "error")

        names = "\n".join(f"  • {os.path.basename(f)}" for f in files)
        ctx.waiting_for = "messenger_confirm"
        return _r(
            f"تأیید ارسال از طریق {app_fa}:\n"
            f"👤 به: {target}\n"
            f"📎 {len(files)} فایل:\n{names}\n\n"
            f"بفرستم؟ (بله / خیر)",
            "confirm"
        )

    # ── تأیید و ارسال ─────────────────────────────────────────
    if wait == "messenger_confirm":
        from modules.universal_context import is_yes, is_no

        if is_no(text):
            ctx.reset()
            return _r("✅ کنسل شد.", "cancelled")

        if not is_yes(text):
            return _r("بله یا خیر؟")

        files   = _get_files_in_folder(folder)
        phone   = ctx.extra.get("w_phone", "")
        contact = ctx.extra.get("w_contact", "")

        from modules.messenger_context import send_whatsapp_file, send_telegram_message
        sent, errors = 0, []
        for fp in files:
            try:
                if "whatsapp" in op:
                    r = send_whatsapp_file(contact, phone, fp)
                else:
                    r = send_telegram_message(contact, phone, fp)
                if r.get("success"):
                    sent += 1
                else:
                    errors.append(os.path.basename(fp))
            except Exception:
                errors.append(os.path.basename(fp))

        ctx.reset()
        target = phone or contact
        if not errors:
            return _r(f"✅ همه {sent} فایل به {target} از طریق {app_fa} فرستاده شد!", "done")
        else:
            return _r(
                f"⚠️ {sent} فایل فرستاده شد.\n"
                f"خطا در: {', '.join(errors)}",
                "partial"
            )

    return None

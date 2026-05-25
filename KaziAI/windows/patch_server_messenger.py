"""
patch_server_messenger.py
--------------------------
kazi_server.py رو ویرایش میکنه تا intent=messenger رو هندل کنه.
اجرا: python patch_server_messenger.py
"""

import re
import sys
import shutil
from datetime import datetime

SERVER_PATH = r"C:\KaziAI\windows\kazi_server.py"
BACKUP_PATH = r"C:\KaziAI\windows\kazi_server.py.bak_" + datetime.now().strftime("%Y%m%d_%H%M%S")

# ─── کد جدیدی که اضافه میشه ───────────────────────────────────────
MESSENGER_BLOCK = '''
            elif intent == "messenger":
                action  = parsed.get("action", "")
                params  = parsed.get("params", {})
                app     = params.get("app", "whatsapp").lower()
                contact = params.get("contact", "")
                phone   = params.get("phone", "")
                message = params.get("message", "")
                fp      = params.get("file_path", "")
                try:
                    from modules.messenger_context import (
                        send_whatsapp_message, send_whatsapp_file,
                        send_telegram_message
                    )
                    if action == "send_message":
                        if app == "telegram":
                            result = send_telegram_message(contact, phone, message)
                        else:
                            result = send_whatsapp_message(contact, phone, message)
                    elif action == "send_file":
                        result = send_whatsapp_file(contact, phone, fp)
                    else:
                        result = {"success": False, "reply": f"messenger action ناشناخته: {action}"}
                except Exception as e:
                    result = {"success": False, "reply": f"خطا در ارسال پیام: {e}"}
'''

def patch():
    # خوندن فایل
    try:
        with open(SERVER_PATH, "r", encoding="utf-8") as f:
            src = f.read()
    except Exception as e:
        print(f"❌ Cannot read {SERVER_PATH}: {e}")
        sys.exit(1)

    # چک کردن اینکه قبلاً patch شده یا نه
    if 'intent == "messenger"' in src:
        print("✅ Already patched — messenger intent already exists.")
        return

    # بک‌آپ
    shutil.copy2(SERVER_PATH, BACKUP_PATH)
    print(f"📦 Backup: {BACKUP_PATH}")

    # پیدا کردن جای مناسب برای درج
    # میخوایم بعد از آخرین elif intent == "..." بذاریم
    # الگو: دنبال "elif intent ==" میگردیم و بعد از آخرین بلاک میذاریم

    # استراتژی: پیدا کردن اولین elif intent == یا if intent ==
    # سپس پیدا کردن جایی که اون بلاک تموم میشه (با else: یا except: یا بلاک بعدی)

    # روش ساده‌تر: دنبال elif intent == "system" میگردیم و بلوک رو بعدش اضافه میکنیم
    patterns_to_try = [
        r'(elif intent == "system"[^\n]*\n)',
        r'(elif intent == "file"[^\n]*\n)',
        r'(elif intent == "email"[^\n]*\n)',
        r'(if intent == "system"[^\n]*\n)',
        r'(if intent == "email"[^\n]*\n)',
    ]

    for pat in patterns_to_try:
        match = list(re.finditer(pat, src))
        if match:
            # آخرین match رو بگیر
            m = match[-1]
            insert_pos = m.end()

            # پیدا کردن بلاک این intent (تا elif/else بعدی)
            rest = src[insert_pos:]
            # پیدا کردن elif بعدی در همون indent
            next_elif = re.search(r'\n( {12}|\t{3})(?:elif |else:)', rest)
            if next_elif:
                insert_pos = insert_pos + next_elif.start() + 1  # قبل از elif

            new_src = src[:insert_pos] + MESSENGER_BLOCK + src[insert_pos:]
            with open(SERVER_PATH, "w", encoding="utf-8") as f:
                f.write(new_src)
            print(f"✅ Patched! messenger intent inserted after pattern: {pat}")
            return

    # اگه هیچ‌کدوم پیدا نشد
    print("⚠️ Could not find intent block automatically.")
    print("   Please manually add the following after the last 'elif intent ==' block in kazi_server.py:")
    print(MESSENGER_BLOCK)
    print("\n📝 A patch file has been saved to: C:\\KaziAI\\windows\\messenger_patch_manual.txt")
    with open(r"C:\KaziAI\windows\messenger_patch_manual.txt", "w", encoding="utf-8") as f:
        f.write("# Add this block after the last 'elif intent ==' in kazi_server.py:\n")
        f.write(MESSENGER_BLOCK)


if __name__ == "__main__":
    patch()

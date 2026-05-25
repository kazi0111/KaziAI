"""
Email Handler — Direct IMAP/SMTP (Gmail)
No n8n required.
"""

import imaplib
import smtplib
import email
import logging
from email.header import decode_header
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from typing import Dict, List, Any

logger = logging.getLogger("KaziAI.Email")


def _decode_str(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8")
        except Exception:
            return value.decode("latin-1", errors="replace")
    parts = decode_header(value)
    result = []
    for part, enc in parts:
        if isinstance(part, bytes):
            result.append(part.decode(enc or "utf-8", errors="replace"))
        else:
            result.append(str(part))
    return " ".join(result)


class EmailHandler:
    def __init__(self, config: Dict):
        email_cfg = config.get("email", {})
        self.gmail_user     = email_cfg.get("gmail_user", "")
        self.gmail_password = email_cfg.get("gmail_app_password", "")
        self.imap_host      = "imap.gmail.com"
        self.imap_port      = 993
        self.smtp_host      = "smtp.gmail.com"
        self.smtp_port      = 587

    # ── helpers ──────────────────────────────────────────────────────

    def _imap_connect(self):
        mail = imaplib.IMAP4_SSL(self.imap_host, self.imap_port)
        mail.login(self.gmail_user, self.gmail_password)
        return mail

    def _fetch_messages(self, mail, uid_list, max_count=10) -> List[Dict]:
        messages = []
        for uid in uid_list[-max_count:][::-1]:
            try:
                _, data = mail.fetch(uid, "(RFC822)")
                raw = data[0][1]
                msg = email.message_from_bytes(raw)

                body = ""
                if msg.is_multipart():
                    for part in msg.walk():
                        if part.get_content_type() == "text/plain":
                            body = part.get_payload(decode=True).decode("utf-8", errors="replace")
                            break
                else:
                    payload = msg.get_payload(decode=True)
                    if payload:
                        body = payload.decode("utf-8", errors="replace")

                messages.append({
                    "uid":     uid.decode() if isinstance(uid, bytes) else str(uid),
                    "subject": _decode_str(msg.get("Subject", "")),
                    "from":    _decode_str(msg.get("From", "")),
                    "date":    _decode_str(msg.get("Date", "")),
                    "body":    body[:500],
                })
            except Exception as e:
                logger.warning(f"Error fetching message: {e}")
        return messages

    # ── public methods ────────────────────────────────────────────────

    def get_unread(self, account=None, limit=10) -> Dict:
        if not self.gmail_user or not self.gmail_password:
            return {"success": False, "error": "Gmail تنظیم نشده. App Password رو در config.json بذار."}
        try:
            mail = self._imap_connect()
            mail.select("INBOX")
            _, uids = mail.search(None, "UNSEEN")
            uid_list = uids[0].split()
            max_count = int(limit) if limit else 10
            messages = self._fetch_messages(mail, uid_list, max_count=max_count)
            mail.logout()
            return {
                "success":  True,
                "account":  "gmail",
                "count":    len(uid_list),
                "messages": messages,
            }
        except imaplib.IMAP4.error as e:
            logger.error(f"IMAP error: {e}")
            return {"success": False, "error": f"خطای اتصال Gmail: {e}. App Password رو چک کن."}
        except Exception as e:
            logger.error(f"Email error: {e}")
            return {"success": False, "error": str(e)}

    def send_email(self, to="", subject="", body="", account=None) -> Dict:
        if not to:
            return {"success": False, "error": "آدرس گیرنده مشخص نشده"}
        if not self.gmail_user or not self.gmail_password:
            return {"success": False, "error": "Gmail تنظیم نشده"}
        subject = subject or "بدون موضوع"
        try:
            msg = MIMEMultipart()
            msg["From"]    = self.gmail_user
            msg["To"]      = to
            msg["Subject"] = subject
            msg.attach(MIMEText(body, "plain", "utf-8"))

            with smtplib.SMTP(self.smtp_host, self.smtp_port) as server:
                server.ehlo()
                server.starttls()
                server.login(self.gmail_user, self.gmail_password)
                server.sendmail(self.gmail_user, to, msg.as_string())

            return {"success": True, "message": f"ایمیل به {to} ارسال شد"}
        except Exception as e:
            logger.error(f"SMTP error: {e}")
            return {"success": False, "error": str(e)}

    def search_emails(self, query="", account=None, limit=10) -> Dict:
        if not query:
            return {"success": False, "error": "متن جستجو مشخص نشده"}
        try:
            mail = self._imap_connect()
            mail.select("INBOX")
            _, uids = mail.search(None, f'SUBJECT "{query}"')
            uid_list = uids[0].split()
            messages = self._fetch_messages(mail, uid_list, max_count=int(limit) if limit else 10)
            mail.logout()
            return {"success": True, "count": len(uid_list), "messages": messages}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def delete_email(self, uid="", account=None) -> Dict:
        if not uid:
            return {"success": False, "error": "شناسه ایمیل مشخص نشده"}
        try:
            mail = self._imap_connect()
            mail.select("INBOX")
            mail.store(uid, "+FLAGS", "\\Deleted")
            mail.expunge()
            mail.logout()
            return {"success": True, "message": "ایمیل حذف شد"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def list_accounts(self, account=None) -> Dict:
        status = "متصل" if (self.gmail_user and self.gmail_password) else "تنظیم نشده"
        return {
            "success": True,
            "accounts": [
                {"name": "Gmail", "email": self.gmail_user, "status": status}
            ],
        }

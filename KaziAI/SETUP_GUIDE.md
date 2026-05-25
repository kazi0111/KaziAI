# 🤖 KAZI AI — راهنمای کامل نصب و راه‌اندازی

---

## ساختار پروژه

```
KaziAI/
├── windows/
│   ├── kazi_server.py          ← سرور اصلی FastAPI
│   ├── modules/
│   │   ├── ai_brain.py         ← هوش مصنوعی (Groq)
│   │   ├── email_handler.py    ← مدیریت ایمیل (از طریق n8n)
│   │   ├── file_handler.py     ← مدیریت فایل
│   │   └── system_handler.py   ← کنترل ویندوز
│   ├── n8n_workflows/
│   │   ├── kazi_gmail_workflow.json
│   │   └── kazi_outlook_workflow.json
│   ├── config.json             ← تنظیمات (اتوماتیک ساخته میشه)
│   ├── requirements.txt
│   ├── setup.bat
│   └── start_kazi.bat
└── mobile/
    └── kazi_app.html           ← اپ موبایل (PWA)
```

---

## مرحله ۱ — Python و وابستگی‌ها

```bat
cd windows
setup.bat
```

اگه Python نداری: https://python.org (حتماً "Add to PATH" رو تیک بزن)

---

## مرحله ۲ — Groq API Key (رایگان)

1. برو به **https://console.groq.com**
2. ثبت‌نام کن (رایگانه)
3. از منوی **API Keys** → **Create API Key**
4. کلید رو کپی کن

در `config.json` این خط رو پیدا کن:
```json
"api_key": "YOUR_GROQ_API_KEY_HERE"
```
و کلیدت رو جاش بذار.

---

## مرحله ۳ — تنظیم n8n (Gmail)

### ۳-۱. باز کردن n8n
داکر داری، پس:
```
http://localhost:5678
```

### ۳-۲. اضافه کردن Credential برای Gmail
1. منوی چپ → **Credentials** → **Add Credential**
2. سرچ کن **Gmail OAuth2**
3. مراحل اتصال به گوگل رو دنبال کن

### ۳-۳. Import کردن Workflow
1. منوی چپ → **Workflows** → **Add Workflow**
2. بالا سمت راست → **⋮** → **Import from File**
3. فایل `n8n_workflows/kazi_gmail_workflow.json` رو انتخاب کن
4. روی نودهای Gmail کلیک کن → Credential رو انتخاب کن
5. **Save** → **Activate**

### ۳-۴. تست کردن Webhook
آدرس webhook داخل n8n نشون داده میشه، مثلاً:
```
http://localhost:5678/webhook/kazi-gmail-unread
```
اگه آدرسش فرق داشت، در `config.json` این بخش رو آپدیت کن:
```json
"webhooks": {
  "email_gmail_get_unread": "kazi-gmail-unread",
  ...
}
```

### ۳-۵. همین کار رو برای Outlook تکرار کن
فایل: `kazi_outlook_workflow.json`

---

## مرحله ۴ — اجرای سرور

```bat
start_kazi.bat
```

خروجی باید این باشه:
```
╔═══════════════════════════════════════╗
║    🤖  KAZI AI                        ║
║  📡  Server IP  : 192.168.1.x        ║
║  📱  Mobile App : http://192.168.1.x:8765/
║  🔑  Auth Token : abc123...          ║
╚═══════════════════════════════════════╝
```

---

## مرحله ۵ — موبایل (Android PWA)

1. اندروید و ویندوز باید روی **یه WiFi** باشن
2. کروم اندروید رو باز کن
3. بنویس: `http://[IP_ویندوز]:8765`
4. آیکون ⚙️ رو لمس کن
5. آدرس IP، پورت، و توکن رو پر کن (توکن از پنجره cmd)
6. **ذخیره و وصل شو**
7. **نصب به عنوان PWA**: کروم → منوی ⋮ → **افزودن به صفحه اصلی**

---

## نمونه دستورات

| فارسی | English |
|-------|---------|
| `Hey Kazi، ایمیل‌های خوانده نشده‌ام رو نشونم بده` | `Hey Kazi, show my unread emails` |
| `Hey Kazi، یه ایمیل به info@example.com با موضوع تست بفرست` | `Hey Kazi, send email to...` |
| `Hey Kazi، فولدر دانلودم رو باز کن` | `Hey Kazi, open downloads folder` |
| `Hey Kazi، وضعیت سیستم چیه` | `Hey Kazi, system status` |
| `Hey Kazi، کروم رو باز کن` | `Hey Kazi, open Chrome` |
| `Hey Kazi، از صفحه اسکرین‌شات بگیر` | `Hey Kazi, take a screenshot` |
| `Hey Kazi، فایل‌های PDF تو دانلودم رو پیدا کن` | `Hey Kazi, find PDF files in downloads` |

---

## عیب‌یابی

**اتصال WebSocket برقرار نمیشه:**
- مطمئن شو هر دو دستگاه روی یه WiFi هستن
- ویندوز فایروال → python رو مجاز کن
- پورت ۸۷۶۵ رو چک کن

**n8n webhook جواب نمیده:**
- Docker Desktop رو چک کن (باید در حال اجرا باشه)
- `http://localhost:5678` رو باز کن
- Workflow رو Activate کن

**Groq API خطا میده:**
- API key رو در config.json چک کن
- Rate limit رایگان: ۳۰ req/min — برای استفاده عادی کافیه

---

## اجرای خودکار با ویندوز

برای اینکه Kazi با روشن شدن ویندوز شروع به کار کنه:
1. `Win+R` → `shell:startup`
2. فایل `start_kazi.bat` رو کپی کن یا shortcut بساز

---

*Kazi AI v1.0 — ساخته شده با n8n + FastAPI + Groq*

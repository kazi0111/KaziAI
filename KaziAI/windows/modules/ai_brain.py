"""
KAZI AI — Brain Module v2
--------------------------
fixes:
  1. JSON parse robust (Extra data حل شد)
  2. اسم برنامه‌ها عیناً حفظ میشن (body&mind → body&mind)
  3. intent=messenger اضافه شد برای واتساپ/تلگرام
"""

import re
import json
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger("KaziAI.Brain")


class AIBrain:
    def __init__(self, config: Dict):
        self.config = config
        ai_cfg = config.get("ai", {})
        self.provider = ai_cfg.get("provider", "groq")
        self.api_key = ai_cfg.get("api_key", "")
        self.model = ai_cfg.get("model", "llama-3.3-70b-versatile")
        self._init_client()

    def _init_client(self):
        if self.provider == "groq":
            try:
                from groq import Groq
                self.client = Groq(api_key=self.api_key)
                logger.info(f"✅ Groq AI initialized — model: {self.model}")
            except ImportError:
                logger.error("❌ groq not installed. Run: pip install groq")
                self.client = None
        else:
            self.client = None

    # ─────────────────────────────────────────────────────
    # PARSE COMMAND
    # ─────────────────────────────────────────────────────
    def parse_command(self, user_input: str) -> Dict:
        SYSTEM_PROMPT = """You are Kazi, an AI assistant controlling Windows 11.
You understand Persian (Farsi) and English.

Return ONLY one valid JSON object. Nothing before or after the JSON.

Schema:
{"intent":"email|file|system|messenger|conversation","action":"string","params":{},"lang":"fa|en","reply":"short reply in user language"}

═══ INTENT: messenger ═══
When user wants to send message or file via WhatsApp/Telegram.
actions: send_message | send_file
send_message params: {"app":"whatsapp|telegram","contact":"name","phone":"+98...","message":"text"}
send_file params:    {"app":"whatsapp|telegram","contact":"name","phone":"+98...","file_path":"C:\\path\\or\\screenshot"}

═══ INTENT: email ═══
actions: get_unread | send | search | delete
send params: {"to":"email","subject":"...","body":"...","account":"Gmail"}

═══ INTENT: file ═══
actions: list_dir | read_file | open_folder | search | copy | move | delete
list_dir params:    {"path":"C:\\Users\\kazem\\Desktop\\FolderName"}
open_folder params: {"path":"desktop|downloads|documents|C:\\..."}
read_file params:   {"path":"C:\\..."}

═══ INTENT: system ═══
actions: open_app | close_app | screenshot | info | open_url | volume | lock | shutdown | run_cmd
open_app params: {"app":"EXACT name from user — keep & - spaces as-is"}
screenshot params: {}
open_url params: {"url":"https://..."}

═══ INTENT: conversation ═══
Greetings, questions, anything not needing system action.

RULES (CRITICAL):
1. Preserve names EXACTLY — Body&Mind stays Body&Mind, NOT "Body and Mind"
2. Output ONLY the JSON — no markdown, no text outside JSON
3. Desktop folder path = C:\\Users\\kazem\\Desktop\\FolderName
4. Phone number with WhatsApp → intent=messenger

EXAMPLES:
Input: "Body&Mind رو باز کن"
{"intent":"system","action":"open_app","params":{"app":"Body&Mind"},"lang":"fa","reply":"داری باز میکنم"}

Input: "+989179 رو واتساپ بده"
{"intent":"messenger","action":"send_message","params":{"app":"whatsapp","contact":"","phone":"+989179","message":""},"lang":"fa","reply":"واتساپ رو باز میکنم"}

Input: "اسکرین‌شات بگیر بفرست واتساپ +98917990848"
{"intent":"messenger","action":"send_file","params":{"app":"whatsapp","contact":"","phone":"+98917990848","file_path":"screenshot"},"lang":"fa","reply":"اسکرین‌شات میگیرم و میفرستم"}

Input: "فولدر دانلود رو باز کن"
{"intent":"file","action":"open_folder","params":{"path":"downloads"},"lang":"fa","reply":"فولدر دانلود باز میشه"}
"""

        try:
            response = self._chat(SYSTEM_PROMPT, user_input, max_tokens=500, temp=0.1)
            parsed = self._extract_json(response)
            logger.info(f"🧠 Parsed: intent={parsed.get('intent')} action={parsed.get('action')}")
            return parsed

        except Exception as e:
            logger.error(f"❌ AI error: {e}")
            return self._fallback_response(user_input)

    def _extract_json(self, text: str) -> Dict:
        """
        JSON رو از متن استخراج کن — robust در برابر extra data
        """
        text = text.strip()

        # حذف markdown fences
        if text.startswith("```"):
            lines = text.split("\n")
            text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
            text = text.strip()

        # تلاش مستقیم
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # پیدا کردن اولین { ... } معتبر
        brace_start = text.find('{')
        if brace_start != -1:
            depth = 0
            for i, ch in enumerate(text[brace_start:], brace_start):
                if ch == '{':
                    depth += 1
                elif ch == '}':
                    depth -= 1
                    if depth == 0:
                        candidate = text[brace_start:i+1]
                        try:
                            return json.loads(candidate)
                        except json.JSONDecodeError:
                            break

        logger.warning(f"⚠️ JSON extraction failed | raw: {text[:150]}")
        raise ValueError("No valid JSON found")

    # ─────────────────────────────────────────────────────
    # GENERATE RESPONSE
    # ─────────────────────────────────────────────────────
    def generate_response(self, context: str, data: Any, lang: str = "fa") -> str:
        lang_inst = (
            "پاسخ کوتاه و طبیعی به فارسی بده. حداکثر ۳ جمله."
            if lang == "fa"
            else "Reply naturally in English. Max 3 sentences."
        )
        system = f"You are Kazi, a friendly AI assistant. {lang_inst}"

        try:
            data_str = json.dumps(data, ensure_ascii=False)[:3000]
            prompt = f"Context: {context}\nData: {data_str}"
            return self._chat(system, prompt, max_tokens=300, temp=0.4)
        except Exception as e:
            logger.error(f"❌ Response error: {e}")
            return "عملیات انجام شد." if lang == "fa" else "Done."

    # ─────────────────────────────────────────────────────
    # CHAT
    # ─────────────────────────────────────────────────────
    def _chat(self, system: str, user: str, max_tokens: int = 500, temp: float = 0.1) -> str:
        if self.provider == "groq" and self.client:
            try:
                from modules.groq_rotator import get_rotator, AllKeysExhausted
                return get_rotator().chat_sync(
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    temperature=temp,
                    max_tokens=max_tokens,
                )
            except Exception:
                # fallback به client مستقیم
                completion = self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {"role": "system", "content": system},
                        {"role": "user", "content": user},
                    ],
                    temperature=temp,
                    max_tokens=max_tokens,
                )
                return completion.choices[0].message.content
        else:
            raise RuntimeError("No AI provider")

    def _fallback_response(self, user_input: str, error: Optional[str] = None) -> Dict:
        persian_chars = sum(1 for c in user_input if "؀" <= c <= "ۿ")
        lang = "fa" if persian_chars > 2 else "en"
        return {
            "intent": "conversation",
            "action": "clarify",
            "params": {},
            "lang": lang,
            "reply": "متأسفم، دوباره توضیح بده؟" if lang == "fa" else "Sorry, could you rephrase?",
        }

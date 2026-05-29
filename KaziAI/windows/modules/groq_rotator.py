"""
Groq API Key Rotator — چرخش خودکار بین API key ها
وقتی یه key لیمیت خورد، بلافاصله به key بعدی میره و retry میکنه
کاربر اصلاً متوجه نمیشه
"""
import time
import logging
import asyncio
from typing import List, Optional, Dict, Any

logger = logging.getLogger("KaziAI.GroqRotator")


class AllKeysExhausted(Exception):
    """همه key ها لیمیت خوردن"""
    pass


class GroqRotator:
    """
    جایگزین AsyncGroq که بین چند key چرخش میکنه.
    هر بار که 429 (rate limit) بگیره:
      - key فعلی رو موقتاً کنار میذاره
      - به key بعدی میره
      - همون request رو دوباره ارسال میکنه
    اگه همه key ها لیمیت بودن → خطا
    """

    def __init__(self, api_keys: List[str], model: str = "llama-3.3-70b-versatile"):
        if not api_keys:
            raise ValueError("حداقل یک API key لازمه")

        self.keys = [k.strip() for k in api_keys if k.strip()]
        self.model = model
        self._current_idx = 0

        # key → زمانی که reset میشه (Unix timestamp)
        self._limited_until: Dict[str, float] = {}

        # آمار استفاده
        self._usage: Dict[str, int] = {k: 0 for k in self.keys}
        self._switches = 0

        logger.info(f"GroqRotator initialized with {len(self.keys)} keys, model={model}")

    # ── property: key فعلی ────────────────────────────────────────────
    @property
    def current_key(self) -> Optional[str]:
        """اول‌ین key که لیمیت نیست رو برگردون"""
        now = time.time()
        for i in range(len(self.keys)):
            idx = (self._current_idx + i) % len(self.keys)
            key = self.keys[idx]
            limit_time = self._limited_until.get(key, 0)
            if limit_time <= now:
                if i > 0:
                    self._current_idx = idx
                    self._switches += 1
                    logger.info(
                        f"[Rotator] Switched to key #{idx + 1} "
                        f"(gsk_...{key[-6:]})"
                    )
                return key
        return None  # همه لیمیتن

    def _mark_limited(self, key: str, reset_after: float = 60.0):
        """یه key رو موقتاً از چرخش خارج کن"""
        until = time.time() + reset_after
        self._limited_until[key] = until
        logger.warning(
            f"[Rotator] Key #{self.keys.index(key) + 1} "
            f"(gsk_...{key[-6:]}) rate-limited for {reset_after:.0f}s"
        )

    def _next_key(self):
        """به index بعدی برو"""
        self._current_idx = (self._current_idx + 1) % len(self.keys)

    # ── تشخیص rate limit از response ─────────────────────────────────
    @staticmethod
    def _is_rate_limit(exc) -> bool:
        msg = str(exc).lower()
        return (
            "rate_limit" in msg
            or "429" in msg
            or "rate limit" in msg
            or "too many requests" in msg
            or "tokens per minute" in msg
            or "requests per minute" in msg
        )

    @staticmethod
    def _extract_reset_time(exc) -> float:
        """سعی میکنه زمان reset رو از هدر یا پیام خطا بگیره"""
        try:
            # groq library معمولاً headers رو توی exception داره
            headers = getattr(exc, "headers", {}) or {}
            for h in ("retry-after", "x-ratelimit-reset-requests",
                      "x-ratelimit-reset-tokens", "x-ratelimit-reset"):
                val = headers.get(h)
                if val:
                    # ممکنه ثانیه باشه یا timestamp
                    v = float(val)
                    if v < 1000:  # ثانیه
                        return max(v, 5)
                    else:  # timestamp
                        return max(v - time.time(), 5)
        except Exception:
            pass

        # سعی در parse کردن پیام خطا
        msg = str(exc)
        import re
        m = re.search(r'try again in\s+([\d.]+)s', msg, re.IGNORECASE)
        if m:
            return float(m.group(1)) + 2

        return 62.0  # default: 62 ثانیه

    # ── main chat method ──────────────────────────────────────────────
    async def chat(
        self,
        messages: List[Dict],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        **kwargs,
    ) -> str:
        """
        ارسال درخواست به Groq با rotation خودکار
        برمیگردونه: متن پاسخ AI
        """
        from groq import AsyncGroq

        last_exc = None

        for attempt in range(len(self.keys) + 1):
            key = self.current_key

            if key is None:
                # همه key ها لیمیتن — پیام مناسب بده
                soonest = min(self._limited_until.values())
                wait = max(soonest - time.time(), 0)
                raise AllKeysExhausted(
                    f"همه {len(self.keys)} تا API key لیمیت خوردن. "
                    f"تقریباً {wait:.0f} ثانیه دیگه آزاد میشن."
                )

            try:
                client = AsyncGroq(api_key=key)
                response = await client.chat.completions.create(
                    model=self.model,
                    messages=messages,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    **kwargs,
                )
                self._usage[key] = self._usage.get(key, 0) + 1
                return response.choices[0].message.content

            except Exception as exc:
                last_exc = exc

                if self._is_rate_limit(exc):
                    reset_after = self._extract_reset_time(exc)
                    self._mark_limited(key, reset_after)
                    self._next_key()
                    # بلافاصله retry — بدون تاخیر
                    continue

                # خطای غیر rate-limit → re-raise
                raise

        # اگه بعد از همه attempt ها هنوز جواب نگرفتیم
        if last_exc:
            raise last_exc
        raise AllKeysExhausted("همه key ها امتحان شدن")

    # ── chat_sync: نسخه sync برای استفاده از thread ─────────────────
    def chat_sync(
        self,
        messages: List[Dict],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        **kwargs,
    ) -> str:
        """Wrapper همگام برای chat() — از thread بدون event loop صدا زده میشه"""
        import asyncio
        try:
            # اگه loop ای در حال اجرا نیست → مستقیم run کن
            loop = asyncio.new_event_loop()
            try:
                return loop.run_until_complete(
                    self.chat(messages, temperature, max_tokens, **kwargs)
                )
            finally:
                loop.close()
        except Exception as e:
            raise RuntimeError(f"chat_sync failed: {e}") from e

    # ── آمار ──────────────────────────────────────────────────────────
    def status(self) -> Dict:
        now = time.time()
        keys_status = []
        for i, key in enumerate(self.keys):
            limited_until = self._limited_until.get(key, 0)
            is_limited = limited_until > now
            keys_status.append({
                "index": i + 1,
                "suffix": f"gsk_...{key[-6:]}",
                "active": not is_limited,
                "limited_for": f"{limited_until - now:.0f}s" if is_limited else None,
                "usage_count": self._usage.get(key, 0),
            })
        return {
            "total_keys": len(self.keys),
            "active_keys": sum(1 for k in keys_status if k["active"]),
            "total_switches": self._switches,
            "current_key_index": self._current_idx + 1,
            "keys": keys_status,
        }


# ── Singleton: یه نمونه برای کل برنامه ──────────────────────────────
_rotator: Optional[GroqRotator] = None


def init_rotator(api_keys: List[str], model: str = "llama-3.3-70b-versatile"):
    """مقداردهی اولیه — یک بار توی startup فراخوانی میشه"""
    global _rotator
    _rotator = GroqRotator(api_keys=api_keys, model=model)
    logger.info(f"GroqRotator ready: {len(api_keys)} keys")
    return _rotator


def get_rotator() -> GroqRotator:
    """گرفتن instance فعلی"""
    if _rotator is None:
        raise RuntimeError("GroqRotator مقداردهی نشده — اول init_rotator() بزن")
    return _rotator


async def groq_chat(messages: List[Dict], **kwargs) -> str:
    """میانبر برای استفاده مستقیم"""
    return await get_rotator().chat(messages, **kwargs)

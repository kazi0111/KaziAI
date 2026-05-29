"""
KAZI AI — Browser Handler (Playwright)
کنترل کامل مرورگر: navigate / search / click / fill / read / add-to-cart / filter / scroll
Context-aware: تا وقتی مسیر عوض نشه روی همون سایت می‌مونه
"""
import asyncio
import logging
from datetime import datetime
from typing import Dict, Optional, Any

logger = logging.getLogger("KaziAI.Browser")

# ────────────────────────────────────────────────────────────────────
# BROWSER HANDLER CLASS
# ────────────────────────────────────────────────────────────────────

class BrowserHandler:
    def __init__(self):
        self._playwright = None
        self._browser    = None
        self._page       = None
        self._context    = None
        self.current_url: Optional[str] = None
        self._ai         = None

    def set_ai(self, ai):
        self._ai = ai

    # ── BROWSER LIFECYCLE ────────────────────────────────────────────

    async def _ensure_browser(self):
        """مطمئن میشه browser و page آماده‌ست"""
        if self._playwright is None:
            from playwright.async_api import async_playwright
            self._playwright = await async_playwright().start()
            self._browser = await self._playwright.chromium.launch(
                headless=False,
                args=["--start-maximized", "--disable-blink-features=AutomationControlled"],
            )

        if self._page is None or self._page.is_closed():
            self._context = await self._browser.new_context(
                viewport={"width": 1440, "height": 900},
                user_agent=(
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/120.0.0.0 Safari/537.36"
                ),
            )
            self._page = await self._context.new_page()
            # جلوگیری از تشخیص automation
            await self._page.add_init_script(
                "Object.defineProperty(navigator,'webdriver',{get:()=>undefined})"
            )

    async def close(self):
        try:
            if self._page and not self._page.is_closed():
                await self._page.close()
            if self._context:
                await self._context.close()
            if self._browser:
                await self._browser.close()
            if self._playwright:
                await self._playwright.stop()
        except Exception:
            pass
        finally:
            self._page = self._browser = self._playwright = self._context = None
            self.current_url = None

    # ── NAVIGATE ─────────────────────────────────────────────────────

    async def navigate(self, url: str) -> Dict:
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        try:
            await self._ensure_browser()
            await self._page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            await asyncio.sleep(1)
            self.current_url = self._page.url
            title = await self._page.title()
            return {
                "success": True, "url": self.current_url, "title": title,
                "message": f"✅ باز شد: {title}",
                "response": f"صفحه «{title}» باز شد",
                "intent": "browser", "action": "navigate",
                "data_type": "text", "lang": "fa",
            }
        except Exception as e:
            logger.error(f"[Browser] Navigate error: {e}")
            return self._err(f"❌ خطا در باز کردن: {e}", "navigate")

    # ── SEARCH ───────────────────────────────────────────────────────

    async def search(self, query: str) -> Dict:
        try:
            await self._ensure_browser()
            # سلکتورهای search box به ترتیب اولویت
            selectors = [
                'input[type="search"]',
                'input[name="q"]', 'input[name="s"]',
                'input[name="search"]', 'input[name="query"]',
                '#search', '#searchInput', '#searchbox',
                '[class*="search-input"]', '[class*="searchInput"]',
                '[placeholder*="search" i]', '[placeholder*="جستجو"]',
                '[aria-label*="search" i]', '[role="search"] input',
            ]
            box = None
            for sel in selectors:
                try:
                    el = await self._page.query_selector(sel)
                    if el and await el.is_visible():
                        box = el
                        break
                except Exception:
                    continue

            if not box:
                return self._err("❌ کادر جستجو پیدا نشد", "search")

            await box.click()
            await box.fill("")
            await box.type(query, delay=50)
            await self._page.keyboard.press("Enter")
            await self._page.wait_for_load_state("domcontentloaded", timeout=15_000)
            await asyncio.sleep(1)
            self.current_url = self._page.url
            return {
                "success": True, "message": f"✅ جستجو شد: {query}",
                "response": f"نتایج جستجو برای «{query}» آماده‌ست",
                "url": self.current_url,
                "intent": "browser", "action": "search",
                "data_type": "text", "lang": "fa",
            }
        except Exception as e:
            return self._err(f"❌ خطا در جستجو: {e}", "search")

    # ── CLICK ────────────────────────────────────────────────────────

    async def click_element(self, description: str) -> Dict:
        try:
            await self._ensure_browser()
            # روش‌های مختلف پیدا کردن element
            strategies = [
                lambda: self._page.get_by_text(description, exact=False),
                lambda: self._page.get_by_role("button", name=description),
                lambda: self._page.get_by_role("link", name=description),
                lambda: self._page.locator(f"[title*='{description}' i]"),
                lambda: self._page.locator(f"[aria-label*='{description}' i]"),
            ]
            for strat in strategies:
                try:
                    loc = strat()
                    if await loc.count() > 0:
                        await loc.first.click(timeout=5_000)
                        await asyncio.sleep(1)
                        self.current_url = self._page.url
                        return {
                            "success": True,
                            "message": f"✅ کلیک شد: {description}",
                            "response": f"روی «{description}» کلیک کردم",
                            "intent": "browser", "action": "click",
                            "data_type": "text", "lang": "fa",
                        }
                except Exception:
                    continue
            return self._err(f"❌ «{description}» پیدا نشد", "click")
        except Exception as e:
            return self._err(f"❌ {e}", "click")

    # ── ADD TO CART ──────────────────────────────────────────────────

    async def add_to_cart(self) -> Dict:
        cart_selectors = [
            "#add-to-cart-button",             # Amazon
            'input[name="submit.add-to-cart"]',
            'button[id*="add-to-cart" i]',
            'button[class*="add-to-cart" i]',
            '[data-action*="add-to-cart" i]',
            'button:has-text("Add to Cart")',
            'button:has-text("Add to Basket")',
            'button:has-text("افزودن به سبد")',
            'button:has-text("اضافه به سبد")',
            'button:has-text("Add to Bag")',
            '[aria-label*="add to cart" i]',
        ]
        try:
            await self._ensure_browser()
            for sel in cart_selectors:
                try:
                    el = await self._page.query_selector(sel)
                    if el and await el.is_visible():
                        await el.click()
                        await asyncio.sleep(1.5)
                        return {
                            "success": True,
                            "message": "✅ به سبد خرید اضافه شد",
                            "response": "محصول به سبد خریدت اضافه شد",
                            "intent": "browser", "action": "add_to_cart",
                            "data_type": "text", "lang": "fa",
                        }
                except Exception:
                    continue
            return self._err("❌ دکمه افزودن به سبد پیدا نشد", "add_to_cart")
        except Exception as e:
            return self._err(f"❌ {e}", "add_to_cart")

    # ── READ PAGE ────────────────────────────────────────────────────

    async def read_page_content(self) -> Dict:
        try:
            await self._ensure_browser()
            title = await self._page.title()
            content: str = await self._page.evaluate("""
                () => {
                    const removes = ['script','style','nav','footer','header',
                                     'noscript','iframe','aside'];
                    removes.forEach(t => document.querySelectorAll(t)
                        .forEach(e => e.remove()));
                    return (document.body.innerText || '')
                        .replace(/\\s+/g,' ').trim().substring(0, 3000);
                }
            """)
            return {
                "success": True, "title": title, "content": content,
                "message": f"✅ محتوای «{title}» خوانده شد",
                "response": content[:500] + ("..." if len(content) > 500 else ""),
                "intent": "browser", "action": "read",
                "data_type": "text", "lang": "fa",
            }
        except Exception as e:
            return self._err(f"❌ {e}", "read")

    # ── SCROLL ───────────────────────────────────────────────────────

    async def scroll(self, direction: str = "down", amount: int = 700) -> Dict:
        try:
            await self._ensure_browser()
            delta = amount if direction == "down" else -amount
            await self._page.evaluate(f"window.scrollBy(0, {delta})")
            return {
                "success": True, "message": f"✅ اسکرول {direction}",
                "response": "اسکرول کردم" + (" پایین" if direction == "down" else " بالا"),
                "intent": "browser", "action": f"scroll_{direction}",
                "data_type": "text", "lang": "fa",
            }
        except Exception as e:
            return self._err(f"❌ {e}", "scroll")

    # ── FILTER ───────────────────────────────────────────────────────

    async def filter_results(self, filter_desc: str) -> Dict:
        """فیلتر نتایج — قیمت / برند / امتیاز"""
        t = filter_desc.lower()
        try:
            await self._ensure_browser()

            # ارزون‌ترین — تغییر URL (کار روی اکثر سایت‌ها)
            if any(w in t for w in ["ارزون", "کم‌ترین قیمت", "cheap", "low price"]):
                current = self._page.url
                sep = "&" if "?" in current else "?"
                # Amazon
                if "amazon" in current:
                    url = current + sep + "s=price-asc-rank" if "s=" not in current else current
                    await self._page.goto(url, wait_until="domcontentloaded", timeout=20_000)
                else:
                    # سعی روی select sort
                    for sel in ['select[name*="sort" i]', '#sort_by', '.sort-select']:
                        el = await self._page.query_selector(sel)
                        if el:
                            await el.select_option(index=1)
                            break
                self.current_url = self._page.url
                return {
                    "success": True, "message": "✅ فیلتر ارزون‌ترین اعمال شد",
                    "response": "نتایج بر اساس ارزان‌ترین قیمت مرتب شدن",
                    "intent": "browser", "action": "filter",
                    "data_type": "text", "lang": "fa",
                }

            # بهترین امتیاز
            if any(w in t for w in ["بهترین", "best", "top rated", "review"]):
                current = self._page.url
                sep = "&" if "?" in current else "?"
                if "amazon" in current:
                    url = current + sep + "s=review-rank"
                    await self._page.goto(url, wait_until="domcontentloaded", timeout=20_000)
                    self.current_url = self._page.url
                return {
                    "success": True, "message": "✅ فیلتر بهترین امتیاز اعمال شد",
                    "response": "نتایج بر اساس بهترین امتیاز مرتب شدن",
                    "intent": "browser", "action": "filter",
                    "data_type": "text", "lang": "fa",
                }

            return self._err("❌ نوع فیلتر پشتیبانی نمیشه", "filter")
        except Exception as e:
            return self._err(f"❌ {e}", "filter")

    # ── FILL FORM ────────────────────────────────────────────────────

    async def fill_field(self, selector: str, value: str) -> Dict:
        try:
            await self._ensure_browser()
            await self._page.fill(selector, value, timeout=5_000)
            return {
                "success": True, "message": f"✅ پر شد: {value}",
                "response": f"فیلد پر شد با «{value}»",
                "intent": "browser", "action": "fill",
                "data_type": "text", "lang": "fa",
            }
        except Exception as e:
            return self._err(f"❌ {e}", "fill")

    # ── GO BACK ──────────────────────────────────────────────────────

    async def go_back(self) -> Dict:
        try:
            await self._ensure_browser()
            await self._page.go_back(wait_until="domcontentloaded", timeout=10_000)
            self.current_url = self._page.url
            return {
                "success": True, "message": "✅ برگشتیم",
                "response": "به صفحه قبل برگشتم",
                "intent": "browser", "action": "back",
                "data_type": "text", "lang": "fa",
            }
        except Exception as e:
            return self._err(f"❌ {e}", "back")

    # ── PAGE SUMMARY FOR AI ──────────────────────────────────────────

    async def _get_page_summary(self) -> str:
        try:
            title = await self._page.title()
            elements: str = await self._page.evaluate("""
                () => {
                    const els = document.querySelectorAll(
                        'h1,h2,h3,button,input[type=search],[role=search],' +
                        '[id*=cart],[id*=search],[class*=search-box]'
                    );
                    return Array.from(els).slice(0,25)
                        .map(e => (e.textContent || e.getAttribute('placeholder') || '').trim())
                        .filter(Boolean).join(' | ');
                }
            """)
            return f"Title:{title} | URL:{self.current_url} | UI:{elements[:400]}"
        except Exception:
            return f"URL:{self.current_url}"

    # ── EXECUTE ON CURRENT PAGE (Natural Language) ───────────────────

    async def execute_on_current_page(self, text: str, ai=None) -> Optional[Dict]:
        """اجرای دستور زبان طبیعی روی صفحه فعلی"""
        if not self._page or self._page.is_closed():
            return self._err("مرورگر باز نیست", "unknown")

        page_summary = await self._get_page_summary()
        _ai = ai or self._ai

        if _ai and hasattr(_ai, "parse_browser_command"):
            action_cmd = _ai.parse_browser_command(text, self.current_url or "", page_summary)
        else:
            action_cmd = _simple_parse(text)

        return await self._dispatch(action_cmd)

    async def _dispatch(self, cmd: Dict) -> Dict:
        action = cmd.get("action", "")
        resp   = cmd.get("response", "")

        if action == "search":
            r = await self.search(cmd.get("query", cmd.get("text", "")))
        elif action == "click":
            r = await self.click_element(cmd.get("text", ""))
        elif action == "add_to_cart":
            r = await self.add_to_cart()
        elif action == "read":
            r = await self.read_page_content()
        elif action in ("scroll_down", "scroll"):
            r = await self.scroll("down")
        elif action == "scroll_up":
            r = await self.scroll("up")
        elif action == "navigate":
            r = await self.navigate(cmd.get("url", ""))
        elif action == "back":
            r = await self.go_back()
        elif action == "filter":
            r = await self.filter_results(cmd.get("query", cmd.get("text", "")))
        elif action == "fill":
            r = await self.fill_field(cmd.get("selector", ""), cmd.get("value", ""))
        else:
            r = self._err(f"❌ action نامشخص: {action}", action)

        if resp and not r.get("response"):
            r["response"] = resp
        r["timestamp"] = datetime.now().isoformat()
        return r

    @staticmethod
    def _err(msg: str, action: str) -> Dict:
        return {
            "success": False, "error": msg, "response": msg,
            "intent": "browser", "action": action,
            "data_type": "text", "lang": "fa",
            "timestamp": datetime.now().isoformat(),
        }


# ────────────────────────────────────────────────────────────────────
# SIMPLE PARSER (بدون AI — fallback)
# ────────────────────────────────────────────────────────────────────

def _simple_parse(text: str) -> Dict:
    t = text.lower()
    # جستجو
    if any(w in t for w in ["جستجو", "سرچ", "search", "بگرد", "پیدا کن"]):
        q = text
        for kw in ["جستجو کن ", "سرچ کن ", "search for ", "search ", "پیدا کن "]:
            if kw in t:
                idx = t.index(kw) + len(kw)
                q = text[idx:].strip()
                break
        return {"action": "search", "query": q, "response": f"جستجو می‌کنم: {q}"}
    if any(w in t for w in ["سبد", "add to cart", "بخر", "خرید", "افزودن"]):
        return {"action": "add_to_cart", "response": "افزودن به سبد خرید"}
    if any(w in t for w in ["بخون", "بخوان", "read", "توضیح بده", "بگو چی هست"]):
        return {"action": "read", "response": "خواندن محتوای صفحه"}
    if any(w in t for w in ["پایین", "scroll down", "بیشتر نشون"]):
        return {"action": "scroll_down", "response": "اسکرول پایین"}
    if any(w in t for w in ["بالا", "scroll up", "بره بالا"]):
        return {"action": "scroll_up", "response": "اسکرول بالا"}
    if any(w in t for w in ["برگرد", "go back", "back", "قبلی"]):
        return {"action": "back", "response": "برگشت به صفحه قبل"}
    if any(w in t for w in ["ارزون", "cheap", "فیلتر قیمت", "بهترین"]):
        return {"action": "filter", "query": text, "response": "فیلتر نتایج"}
    # پیش‌فرض: کلیک
    return {"action": "click", "text": text, "response": f"کلیک روی «{text}»"}


# ────────────────────────────────────────────────────────────────────
# SINGLETON
# ────────────────────────────────────────────────────────────────────

_handler: Optional[BrowserHandler] = None


def get_browser_handler() -> Optional[BrowserHandler]:
    return _handler


def init_browser_handler(ai=None) -> BrowserHandler:
    global _handler
    if _handler is None:
        _handler = BrowserHandler()
    if ai:
        _handler.set_ai(ai)
    return _handler

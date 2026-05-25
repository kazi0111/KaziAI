#!/usr/bin/env python3
"""
╔═══════════════════════════════════════════════════════════════════╗
║                                                                   ║
║          ██╗  ██╗ █████╗ ███████╗██╗    █████╗ ██╗               ║
║          ██║ ██╔╝██╔══██╗╚══███╔╝██║   ██╔══██╗██║               ║
║          █████╔╝ ███████║  ███╔╝ ██║   ███████║██║               ║
║          ██╔═██╗ ██╔══██║ ███╔╝  ██║   ██╔══██║██║               ║
║          ██║  ██╗██║  ██║███████╗██║   ██║  ██║██║               ║
║          ╚═╝  ╚═╝╚═╝  ╚═╝╚══════╝╚═╝   ╚═╝  ╚═╝╚═╝               ║
║                                                                   ║
║          دستیار هوشمند شخصی — کنترل کامل ویندوز ۱۱              ║
║          n8n + FastAPI + Groq AI                                  ║
║          Version 1.0.0                                           ║
╚═══════════════════════════════════════════════════════════════════╝
"""

import os
import sys
import json
import socket
import logging
import secrets
import asyncio
from pathlib import Path
from typing import Set, Dict, Any, Optional
from datetime import datetime

# ── FastAPI ─────────────────────────────────────────────────────────
try:
    import uvicorn
    from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
    from fastapi.middleware.cors import CORSMiddleware
    from fastapi.responses import HTMLResponse, JSONResponse
except ImportError:
    print("❌  Run: pip install fastapi uvicorn[standard]")
    sys.exit(1)

# ── Local modules ────────────────────────────────────────────────────
sys.path.insert(0, str(Path(__file__).parent))
from modules.ai_brain import AIBrain
from modules.email_handler import EmailHandler
from modules.file_handler import FileHandler
from modules.system_handler import SystemHandler
from modules.universal_context import handle_universal_context, set_context_from_result, remove_context
from modules.groq_rotator import init_rotator, get_rotator, AllKeysExhausted


# ════════════════════════════════════════════════════════════════════
# CONFIG
# ════════════════════════════════════════════════════════════════════

BASE_DIR = Path(__file__).parent
CONFIG_FILE = BASE_DIR / "config.json"
LOG_FILE = BASE_DIR / "kazi.log"

DEFAULT_CONFIG = {
    "server": {
        "host": "0.0.0.0",
        "port": 8765,
        "auth_token": secrets.token_hex(24),
    },
    "ai": {
        "provider": "groq",
        "api_key": "YOUR_GROQ_API_KEY_HERE",
        "model": "llama-3.3-70b-versatile",
        # For Ollama: "provider": "ollama", "model": "llama3.2", "ollama_url": "http://localhost:11434"
    },
    "n8n": {
        "base_url": "http://localhost:5678",
        "webhooks": {
            # ── Gmail ────────────────────────────────────────
            "email_gmail_get_unread": "kazi-gmail-unread",
            "email_gmail_send": "kazi-gmail-send",
            "email_gmail_search": "kazi-gmail-search",
            "email_gmail_delete": "kazi-gmail-delete",
            # ── Outlook ──────────────────────────────────────
            "email_outlook_get_unread": "kazi-outlook-unread",
            "email_outlook_send": "kazi-outlook-send",
            "email_outlook_search": "kazi-outlook-search",
            "email_outlook_delete": "kazi-outlook-delete",
            # ── Yahoo ────────────────────────────────────────
            "email_yahoo_get_unread": "kazi-yahoo-unread",
            "email_yahoo_send": "kazi-yahoo-send",
            "email_yahoo_search": "kazi-yahoo-search",
            # ── Exchange ─────────────────────────────────────
            "email_exchange_get_unread": "kazi-exchange-unread",
            "email_exchange_send": "kazi-exchange-send",
        },
    },
    "system": {
        "allowed_paths": ["C:\\Users", "D:\\", "E:\\"],
        "allow_shutdown": False,
        "allow_shell_commands": True,
    },
}


def load_config() -> Dict:
    if not CONFIG_FILE.exists():
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, indent=2, ensure_ascii=False)
        print(f"\n⚠️  Config created at: {CONFIG_FILE}")
        print("    Please edit it with your API keys before running!\n")

    with open(CONFIG_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


# ════════════════════════════════════════════════════════════════════
# LOGGING
# ════════════════════════════════════════════════════════════════════

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger("KaziAI")


# ════════════════════════════════════════════════════════════════════
# COMMAND EXECUTOR — wires all handlers together
# ════════════════════════════════════════════════════════════════════

class CommandExecutor:
    def __init__(self, config: Dict):
        self.ai = AIBrain(config)
        self.email = EmailHandler(config)
        self.files = FileHandler(config)
        self.system = SystemHandler(config)

    
    async def execute(self, user_input: str) -> Dict:
            logger.info(f"🎙️  Input: {user_input}")

            # 1. Parse with AI
            cmd = await asyncio.get_event_loop().run_in_executor(
                None, self.ai.parse_command, user_input
            )

            intent = cmd.get("intent", "conversation")
            action = cmd.get("action", "chat")
            params = cmd.get("params", {})
            lang = cmd.get("lang", "fa")
            ai_reply = cmd.get("reply", "")

            data = None
            data_type = "text"

            try:
                # ── EMAIL ────────────────────────────────────────────────
                if intent == "email":
                    if action == "get_unread":
                        data = self.email.get_unread(
                            params.get("account"), params.get("limit", 10)
                        )
                        data_type = "email_list"

                    elif action == "send":
                        data = self.email.send_email(
                            params.get("to", ""),
                            params.get("subject", ""),
                            params.get("body", ""),
                            params.get("account"),
                        )

                    elif action == "search":
                        data = self.email.search_emails(
                            params.get("query", ""),
                            params.get("account"),
                            params.get("limit", 10),
                        )
                        data_type = "email_list"

                    elif action == "delete":
                        data = self.email.delete_email(
                            params.get("email_id", ""),
                            params.get("account", "Gmail"),
                        )

                    elif action == "list_accounts":
                        data = self.email.list_accounts()

                # ── FILE ─────────────────────────────────────────────────
                elif intent == "file":
                    if action == "list_dir":
                        data = self.files.list_directory(params.get("path", "C:\\Users"))
                        data_type = "file_list"

                    elif action == "read_file":
                        data = self.files.read_file(params.get("path", ""))
                        data_type = "file_content"

                    elif action == "delete":
                        data = self.files.delete_item(params.get("path", ""))

                    elif action == "copy":
                        data = self.files.copy_item(
                            params.get("source", ""), params.get("destination", "")
                        )

                    elif action == "move":
                        data = self.files.move_item(
                            params.get("source", ""), params.get("destination", "")
                        )

                    elif action == "create_folder":
                        data = self.files.create_folder(params.get("path", ""))

                    elif action == "search":
                        data = self.files.search_files(
                            params.get("directory", "C:\\Users"),
                            params.get("pattern", ""),
                            params.get("limit", 20),
                        )
                        data_type = "file_search"

                    elif action == "write_file":
                        data = self.files.write_file(
                            params.get("path", ""), params.get("content", "")
                        )

                # ── SYSTEM ───────────────────────────────────────────────
                elif intent == "system":
                    if action == "info":
                        data = self.system.get_info()
                        data_type = "system_info"

                    elif action == "processes":
                        data = self.system.get_processes(params.get("limit", 15))
                        data_type = "process_list"

                    elif action == "open_app":
                        data = self.system.open_app(params.get("app", ""))

                    elif action == "close_app":
                        data = self.system.close_app(params.get("app", ""))

                    elif action == "screenshot":
                        data = self.system.take_screenshot()
                        data_type = "screenshot"

                    elif action == "run_cmd":
                        data = self.system.run_command(params.get("command", ""))

                    elif action in ("shutdown", "restart"):
                        data = self.system.shutdown(restart=(action == "restart"))

                    elif action == "volume":
                        data = self.system.set_volume(params.get("level", 50))

                    elif action == "open_url":
                        data = self.system.open_url(params.get("url", ""))

                    elif action == "lock":
                        data = self.system.lock_screen()

                # ── CONVERSATION ─────────────────────────────────────────
                else:
                    data = None

            except Exception as e:
                logger.error(f"❌ Execution error: {e}", exc_info=True)
                data = {"success": False, "error": str(e)}

            # 2. Generate natural response if we have rich data
            final_response = ai_reply
            if data and data_type != "screenshot" and data_type != "text":
                context_labels = {
                    "email_list": "Email list results",
                    "file_list": "Directory listing results",
                    "file_content": "File content",
                    "system_info": "System information",
                    "process_list": "Running processes",
                    "file_search": "File search results",
                }
                context = context_labels.get(data_type, "Operation result")

                if len(json.dumps(data, ensure_ascii=False)) < 4000:
                    try:
                        final_response = await asyncio.get_event_loop().run_in_executor(
                            None,
                            lambda: self.ai.generate_response(context, data, lang),
                        )
                    except Exception as e:
                        logger.warning(f"⚠️ Response generation failed: {e}")

            return {
                "success": data.get("success", True) if isinstance(data, dict) else True,
                "intent": intent,
                "action": action,
                "data": data,
                "data_type": data_type,
                "response": final_response or ("عملیات انجام شد" if lang == "fa" else "Done"),
                "lang": lang,
                "timestamp": datetime.now().isoformat(),
            }


    # ════════════════════════════════════════════════════════════════════
    # FASTAPI APP
    # ════════════════════════════════════════════════════════════════════


async def _groq_call_with_rotation(messages, model=None, temperature=0.7, max_tokens=2048):
    """Groq call با rotation خودکار"""
    try:
        return await get_rotator().chat(
            messages=messages,
            temperature=temperature,
            max_tokens=max_tokens,
        )
    except AllKeysExhausted as e:
        return f"⚠️ {str(e)}"
    except Exception as e:
        raise

config = load_config()
AUTH_TOKEN = config["server"]["auth_token"]

# ── Groq Key Rotator — init با همه API key ها ────────────────────────
_groq_keys = config.get("ai", {}).get("api_keys", [])
if not _groq_keys:
    _single = config.get("ai", {}).get("api_key", "")
    if _single:
        _groq_keys = [_single]
_groq_model = config.get("ai", {}).get("model", "llama-3.3-70b-versatile")
if _groq_keys:
    init_rotator(api_keys=_groq_keys, model=_groq_model)
    print(f"OK! Groq rotator initialized with {len(_groq_keys)} key(s)")
else:
    print("WARNING: No Groq API keys found in config.json")
# ─────────────────────────────────────────────────────────────────────

app = FastAPI(title="Kazi AI Agent", version="1.0.0", docs_url=None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

executor = CommandExecutor(config)
clients: Set[WebSocket] = set()


def get_local_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


# ── Serve mobile app ─────────────────────────────────────────────────
@app.get("/", response_class=HTMLResponse)
async def serve_mobile():
    mobile = BASE_DIR.parent / "mobile" / "kazi_app.html"
    if mobile.exists():
        return HTMLResponse(mobile.read_text(encoding="utf-8"))
    return HTMLResponse("<h2>Kazi AI running! Open /setup for info.</h2>")


# ── Health check ─────────────────────────────────────────────────────
@app.get("/health")
async def health():
    return {"status": "ok", "clients": len(clients), "ts": datetime.now().isoformat()}


# ── Setup info ───────────────────────────────────────────────────────
@app.get("/setup")
async def setup_info():
    ip = get_local_ip()
    port = config["server"]["port"]
    return {
        "mobile_app": f"http://{ip}:{port}/",
        "websocket": f"ws://{ip}:{port}/ws",
        "auth_token": AUTH_TOKEN,
        "n8n_url": config["n8n"]["base_url"],
    }


# ════════════════════════════════════════════════════════════════════
# WEBSOCKET — main communication channel with mobile
# ════════════════════════════════════════════════════════════════════

@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket):
    await websocket.accept()
    clients.add(websocket)
    cid = id(websocket)
    logger.info(f"📱 Connected: client #{cid} | Total: {len(clients)}")

    try:
        # Welcome handshake
        await websocket.send_json({
            "type": "welcome",
            "message": "سلام! من کازی هستم، دستیار هوشمند شما. چطور میتونم کمکت کنم؟",
            "message_en": "Hello! I'm Kazi, your AI assistant. How can I help you?",
            "ts": datetime.now().isoformat(),
        })

        while True:
            raw = await websocket.receive_json()
            msg_type = raw.get("type", "command")

            # ── Auth check ────────────────────────────────────────────
            if raw.get("token") != AUTH_TOKEN:
                await websocket.send_json({
                    "type": "error",
                    "message": "توکن نامعتبر است. تنظیمات رو چک کن.",
                })
                continue

            # ── Ping / keepalive ──────────────────────────────────────
            if msg_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            # ── Voice/text command ────────────────────────────────────
            if msg_type == "command":
                text = raw.get("text", "").strip()
                if not text:
                    continue

                # Typing indicator
                await websocket.send_json({"type": "thinking"})

                # Context handler — اگه context فعال باشه اول اون handle میکنه
                ctx_response = await handle_universal_context(cid, text, websocket, executor)
                if ctx_response is not None:
                    # context handle کرد — result رو از AI نمیخوایم
                    set_context_from_result(cid, ctx_response, text)
                    await websocket.send_json({"type": "response", "result": ctx_response})
                    continue

                # دستور عادی → به AI بده
                result = await executor.execute(text)
                set_context_from_result(cid, result, text)

                await websocket.send_json({
                    "type": "response",
                    "result": result,
                })

    except WebSocketDisconnect:
        logger.info(f"📱 Disconnected: client #{cid}")
        remove_context(id(websocket))
    except Exception as e:
        logger.error(f"❌ WS error #{cid}: {e}", exc_info=True)
    finally:
        clients.discard(websocket)


# ════════════════════════════════════════════════════════════════════
# MAIN ENTRY POINT
# ════════════════════════════════════════════════════════════════════



# ── Wake-on-LAN & Sleep endpoints ────────────────────────────────────

def _send_magic_packet(mac: str):
    """ارسال magic packet برای WOL"""
    import socket
    mac_clean = mac.replace(":", "").replace("-", "").replace(".", "")
    if len(mac_clean) != 12:
        raise ValueError("Invalid MAC address")
    mac_bytes = bytes.fromhex(mac_clean)
    magic = b"\xff" * 6 + mac_bytes * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(magic, ("255.255.255.255", 9))
        sock.sendto(magic, ("255.255.255.255", 7))


@app.get("/wake/{mac}")
async def wake_device(mac: str):
    """ارسال WOL magic packet به دستگاهی با MAC مشخص"""
    try:
        _send_magic_packet(mac)
        return {"success": True, "message": f"Magic packet sent to {mac}"}
    except Exception as e:
        return {"success": False, "error": str(e)}


@app.get("/sleep")
async def sleep_pc():
    """Sleep کردن PC"""
    import subprocess as _sp
    _sp.Popen(
        ["rundll32.exe", "powrprof.dll,SetSuspendState", "0", "1", "0"],
        creationflags=0x08000000
    )
    return {"success": True, "message": "Going to sleep..."}


@app.get("/status")
async def status():
    """وضعیت server"""
    import datetime
    return {
        "status": "online",
        "time": datetime.datetime.now().isoformat(),
        "version": "KaziAI 1.0"
    }

if __name__ == "__main__":
    ip = get_local_ip()
    port = config["server"]["port"]

    banner = f"""
╔═══════════════════════════════════════════════════════╗
║           🤖  KAZI AI — دستیار هوشمند کازی           ║
╠═══════════════════════════════════════════════════════╣
║                                                       ║
║  📡  Server IP  : {ip:<35}║
║  🔌  Port       : {port:<35}║
║  📱  Mobile App : http://{ip}:{port}/ {"":>9}║
║  🔑  Auth Token : {AUTH_TOKEN[:20]}...{"":>11}║
║  🔄  n8n URL    : {config["n8n"]["base_url"]:<35}║
║  🧠  AI Model   : {config["ai"].get("model","llama-3.3-70b-versatile"):<35}║
║                                                       ║
║  ✅  Open Mobile App URL in Android Chrome            ║
║  ✅  Install as PWA (Add to Home Screen)              ║
╚═══════════════════════════════════════════════════════╝
"""
    print(banner)
    logger.info(f"🚀 Kazi AI starting on {ip}:{port}")

    uvicorn.run(
        app,
        host=config["server"]["host"],
        port=port,
        log_level="warning",
        access_log=False,
    )
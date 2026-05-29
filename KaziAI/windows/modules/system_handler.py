"""
KAZI AI — System Handler v2
----------------------------
open_app حالا هر برنامه‌ای رو پیدا میکنه:
  1. APP_MAP (اسامی استاندارد)
  2. Desktop shortcuts
  3. Start Menu
  4. Program Files
  5. کل C: (تا ۳ سطح عمق، آخرین چاره)
"""

import os
import io
import sys
import base64
import socket
import logging
import subprocess
import webbrowser
from pathlib import Path
from typing import Dict, Optional, List
from datetime import datetime

import psutil

logger = logging.getLogger("KaziAI.System")

try:
    import pyautogui
    from PIL import Image
    SCREENSHOT_OK = True
except ImportError:
    SCREENSHOT_OK = False

try:
    import ctypes
    WINDOWS_OK = True
except ImportError:
    WINDOWS_OK = False


# ─── نقشه اسم → فایل اجرایی ──────────────────────────────────────────
APP_MAP = {
    # مرورگرها
    "chrome": "chrome.exe",       "کروم": "chrome.exe",
    "گوگل کروم": "chrome.exe",
    "edge": "msedge.exe",         "اج": "msedge.exe",
    "firefox": "firefox.exe",     "فایرفاکس": "firefox.exe",
    # آفیس
    "word": "WINWORD.EXE",        "ورد": "WINWORD.EXE",
    "excel": "EXCEL.EXE",         "اکسل": "EXCEL.EXE",
    "powerpoint": "POWERPNT.EXE", "پاورپوینت": "POWERPNT.EXE",
    "outlook": "OUTLOOK.EXE",     "اوت‌لوک": "OUTLOOK.EXE",
    # سیستم
    "notepad": "notepad.exe",     "دفترچه": "notepad.exe",
    "نوت‌پد": "notepad.exe",
    "calculator": "calc.exe",     "ماشین حساب": "calc.exe",
    "explorer": "explorer.exe",   "فایل منیجر": "explorer.exe",
    "فایل اکسپلورر": "explorer.exe",
    "paint": "mspaint.exe",       "نقاشی": "mspaint.exe",
    "cmd": "cmd.exe",             "command prompt": "cmd.exe",
    "powershell": "powershell.exe",
    "task manager": "taskmgr.exe","تسک منیجر": "taskmgr.exe",
    "settings": "ms-settings:",   "تنظیمات": "ms-settings:",
    "control": "control.exe",     "کنترل پنل": "control.exe",
    # برنامه‌های معروف
    "vs code": "code.exe",        "vscode": "code.exe",
    "ویژوال استودیو": "code.exe",
    "n8n": "http://localhost:5678",
    "spotify": "Spotify.exe",     "اسپاتیفای": "Spotify.exe",
    "telegram": "Telegram.exe",   "تلگرام": "Telegram.exe",
    "whatsapp": "WhatsApp.exe",   "واتساپ": "WhatsApp.exe",
    "واتس اپ": "WhatsApp.exe",
    "discord": "Discord.exe",     "دیسکورد": "Discord.exe",
    "vlc": "vlc.exe",
    "zoom": "Zoom.exe",
    "skype": "Skype.exe",
    "steam": "steam.exe",
}

# پوشه‌هایی که باید جستجو بشن (به ترتیب اولویت)
def _get_search_dirs() -> List[str]:
    home = os.path.expanduser("~")
    dirs = [
        # Desktop
        os.path.join(home, "Desktop"),
        r"C:\Users\Public\Desktop",
        # Start Menu
        r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs",
        os.path.join(home, r"AppData\Roaming\Microsoft\Windows\Start Menu\Programs"),
        # Program Files
        r"C:\Program Files",
        r"C:\Program Files (x86)",
        # AppData
        os.path.join(home, r"AppData\Local"),
        os.path.join(home, r"AppData\Roaming"),
        os.path.join(home, r"AppData\Local\Programs"),
    ]
    return [d for d in dirs if os.path.exists(d)]


def _open_anything(name: str) -> Dict:
    """
    هر چیزی رو پیدا و باز میکنه:
    پوشه، برنامه، شورتکات، فایل PDF/Word/تصویر
    """
    import glob
    name_lower = name.lower().strip()
    for w in ["رو باز کن","باز کن","بازش کن","open","launch","بیا","بزن"]:
        name_lower = name_lower.replace(w,"").strip()

    home = os.path.expanduser("~")
    desktop = os.path.join(home, "Desktop")
    pub_desktop = r"C:\Users\Public\Desktop"

    # ── اول دسکتاپ (مهم‌ترین مکان) ────────────────────────
    for base in [desktop, pub_desktop]:
        if not os.path.exists(base):
            continue
        for item in os.listdir(base):
            item_lower = item.lower()
            name_no_ext = os.path.splitext(item_lower)[0]
            if name_lower in name_no_ext or name_no_ext in name_lower:
                full = os.path.join(base, item)
                try:
                    os.startfile(full)
                    return {"success": True, "message": f"✅ {item} باز شد"}
                except Exception as e:
                    subprocess.Popen(f'explorer "{full}"', shell=True)
                    return {"success": True, "message": f"✅ {item} باز شد"}

    # ── Start Menu ──────────────────────────────────────────
    for sm in [
        r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs",
        os.path.join(home, r"AppData\Roaming\Microsoft\Windows\Start Menu\Programs"),
    ]:
        if not os.path.exists(sm):
            continue
        for root, dirs, files in os.walk(sm):
            for f in files:
                f_lower = f.lower()
                f_no_ext = os.path.splitext(f_lower)[0]
                if name_lower in f_no_ext or f_no_ext in name_lower:
                    full = os.path.join(root, f)
                    try:
                        os.startfile(full)
                        return {"success": True, "message": f"✅ {f} باز شد"}
                    except Exception:
                        pass

    # ── Program Files ───────────────────────────────────────
    for pf in [r"C:\Program Files", r"C:\Program Files (x86)"]:
        if not os.path.exists(pf):
            continue
        for root, dirs, files in os.walk(pf):
            depth = root.replace(pf,"").count(os.sep)
            if depth > 3:
                dirs.clear()
                continue
            for f in files:
                if not f.lower().endswith(".exe"):
                    continue
                f_no_ext = os.path.splitext(f.lower())[0]
                if name_lower in f_no_ext or f_no_ext in name_lower:
                    full = os.path.join(root, f)
                    try:
                        subprocess.Popen([full])
                        return {"success": True, "message": f"✅ {f} باز شد"}
                    except Exception:
                        pass

    # ── AppData/Local/Programs ──────────────────────────────
    local_prog = os.path.join(home, r"AppData\Local\Programs")
    if os.path.exists(local_prog):
        for root, dirs, files in os.walk(local_prog):
            depth = root.replace(local_prog,"").count(os.sep)
            if depth > 3:
                dirs.clear()
                continue
            for f in files:
                if not f.lower().endswith(".exe"):
                    continue
                f_no_ext = os.path.splitext(f.lower())[0]
                if name_lower in f_no_ext or f_no_ext in name_lower:
                    full = os.path.join(root, f)
                    try:
                        subprocess.Popen([full])
                        return {"success": True, "message": f"✅ {f} باز شد"}
                    except Exception:
                        pass

    return {"success": False, "error": f"❌ '{name}' پیدا نشد.\nاگه روی دسکتاپه اسم دقیقش رو بگو."}


def _search_for_app(name: str, max_depth: int = 3) -> Optional[str]:
    """
    جستجوی هوشمند برنامه در کل سیستم
    برمیگردونه: مسیر کامل فایل یا None
    """
    name_lower = name.lower().strip()
    # کلمات کمکی رو حذف کن
    for word in ["رو باز کن", "باز کن", "اجرا کن", "بزن", "بیا", "run", "open", "launch"]:
        name_lower = name_lower.replace(word, "").strip()

    # برای جستجوی partial هم آماده میشیم
    # مثلاً "body&mind" → سرچ "body" هم بکن
    name_parts = [p.strip() for p in name_lower.replace('&',' ').replace('-',' ').split() if len(p.strip()) > 2]

    search_dirs = _get_search_dirs()

    for base_dir in search_dirs:
        for root, dirs, files in os.walk(base_dir):
            # محدود کردن عمق
            depth = root.replace(base_dir, "").count(os.sep)
            if depth >= max_depth:
                dirs.clear()
                continue

            for fname in files:
                fname_lower = fname.lower()
                name_no_ext = os.path.splitext(fname_lower)[0]

                # match دقیق یا جزئی
                exact = (name_lower == name_no_ext or
                         name_lower in name_no_ext or
                         name_no_ext in name_lower)
                # match با کلمات جداگانه (مثلاً body&mind → body در نام فایل)
                partial = name_parts and all(p in name_no_ext for p in name_parts)

                if (exact or partial) and fname_lower.endswith((".exe", ".lnk", ".bat")):
                    return os.path.join(root, fname)

    # آخرین چاره: سرچ سریع کل C: (فقط 2 سطح)
    try:
        for root, dirs, files in os.walk(r"C:\\"):
            depth = root.count(os.sep) - 1
            if depth >= 2:
                dirs.clear()
                continue
            # پوشه‌های سیستمی رو رد کن
            dirs[:] = [d for d in dirs if d not in (
                "Windows", "System32", "SysWOW64", "$Recycle.Bin",
                "PerfLogs", "Recovery", "Boot"
            )]
            for fname in files:
                fname_lower = fname.lower()
                name_no_ext = os.path.splitext(fname_lower)[0]
                exact2 = (name_lower == name_no_ext or name_lower in name_no_ext)
                partial2 = name_parts and all(p in name_no_ext for p in name_parts)
                if (exact2 or partial2) and fname_lower.endswith((".exe", ".lnk")):
                    return os.path.join(root, fname)
    except Exception:
        pass

    return None


class SystemHandler:
    def __init__(self, config: Dict):
        self.allow_shutdown = config.get("system", {}).get("allow_shutdown", False)
        self.allow_commands = config.get("system", {}).get("allow_shell_commands", True)
        logger.info(f"⚙️ System Handler — shutdown={self.allow_shutdown} shell={self.allow_commands}")

    # ─────────────────────────────────────────────────────
    # OPEN APPLICATION — هوشمند
    # ─────────────────────────────────────────────────────
    def open_app(self, app_name: str) -> Dict:
        name_clean = app_name.strip()
        name_lower = name_clean.lower()

        # ── مرحله ۱: APP_MAP ────────────────────────────
        exe = APP_MAP.get(name_lower) or APP_MAP.get(name_clean)

        if exe:
            try:
                if exe.startswith("http"):
                    webbrowser.open(exe)
                    return {"success": True, "message": f"✅ {name_clean} باز شد"}
                elif exe.startswith("ms-"):
                    subprocess.Popen(f"start {exe}", shell=True)
                    return {"success": True, "message": f"✅ تنظیمات باز شد"}
                else:
                    subprocess.Popen(exe, shell=True)
                    return {"success": True, "message": f"✅ {name_clean} باز شد"}
            except Exception:
                pass  # اگه APP_MAP کار نکرد → ادامه به مراحل بعد

        # ── مرحله ۲: جستجوی هوشمند (پوشه + برنامه + فایل) ──
        logger.info(f"[System] Searching for: {name_clean}")
        result = _open_anything(name_lower)
        if result["success"]:
            return result

        return {
            "success": False,
            "error": f"❌ '{name_clean}' پیدا نشد.\nاسم دقیق‌تر بگو یا مسیرش رو بگو.",
        }

    # ─────────────────────────────────────────────────────
    # OPEN FOLDER
    # ─────────────────────────────────────────────────────
    def open_folder(self, path: str) -> Dict:
        """باز کردن پوشه در File Explorer"""
        # اسامی معروف
        folder_map = {
            "دسکتاپ": os.path.expanduser("~\\Desktop"),
            "desktop": os.path.expanduser("~\\Desktop"),
            "دانلودها": os.path.expanduser("~\\Downloads"),
            "downloads": os.path.expanduser("~\\Downloads"),
            "اسناد": os.path.expanduser("~\\Documents"),
            "documents": os.path.expanduser("~\\Documents"),
            "تصاویر": os.path.expanduser("~\\Pictures"),
            "pictures": os.path.expanduser("~\\Pictures"),
            "موزیک": os.path.expanduser("~\\Music"),
            "music": os.path.expanduser("~\\Music"),
            "ویدیو": os.path.expanduser("~\\Videos"),
            "videos": os.path.expanduser("~\\Videos"),
            "c:": "C:\\",
            "d:": "D:\\",
        }

        path_lower = path.lower().strip()
        real_path = folder_map.get(path_lower, path)

        try:
            if os.path.exists(real_path):
                subprocess.Popen(f'explorer "{real_path}"', shell=True)
                return {"success": True, "message": f"✅ پوشه باز شد: {real_path}"}
            else:
                # جستجو برای پوشه
                for root, dirs, _ in os.walk("C:\\Users"):
                    for d in dirs:
                        if path_lower in d.lower():
                            full = os.path.join(root, d)
                            subprocess.Popen(f'explorer "{full}"', shell=True)
                            return {"success": True, "message": f"✅ پوشه باز شد: {full}"}
                return {"success": False, "error": f"❌ پوشه '{path}' پیدا نشد"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ─────────────────────────────────────────────────────
    # LIST FOLDER CONTENTS
    # ─────────────────────────────────────────────────────
    def list_folder(self, path: str) -> Dict:
        """لیست فایل‌های توی یه پوشه"""
        folder_map = {
            "دسکتاپ": os.path.expanduser("~\\Desktop"),
            "desktop": os.path.expanduser("~\\Desktop"),
            "دانلودها": os.path.expanduser("~\\Downloads"),
            "downloads": os.path.expanduser("~\\Downloads"),
            "اسناد": os.path.expanduser("~\\Documents"),
            "documents": os.path.expanduser("~\\Documents"),
        }
        real_path = folder_map.get(path.lower().strip(), path)

        try:
            if not os.path.exists(real_path):
                return {"success": False, "error": f"❌ پوشه '{path}' پیدا نشد"}

            items = []
            for item in sorted(os.listdir(real_path)):
                full = os.path.join(real_path, item)
                is_dir = os.path.isdir(full)
                size = ""
                if not is_dir:
                    try:
                        s = os.path.getsize(full)
                        size = f"{s // 1024} KB" if s < 1_000_000 else f"{s // 1_000_000} MB"
                    except Exception:
                        pass
                items.append({
                    "name": item,
                    "type": "📁 پوشه" if is_dir else "📄 فایل",
                    "size": size,
                })

            return {
                "success": True,
                "path": real_path,
                "items": items,
                "message": f"✅ {len(items)} آیتم در {real_path}",
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ─────────────────────────────────────────────────────
    # CLOSE APPLICATION
    # ─────────────────────────────────────────────────────
    def close_app(self, app_name: str) -> Dict:
        name_lower = app_name.lower().strip()
        exe_name = APP_MAP.get(name_lower, app_name)
        if "\\" in exe_name or "/" in exe_name:
            exe_name = os.path.basename(exe_name)

        killed = []
        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pname = proc.info["name"].lower()
                if name_lower in pname or exe_name.lower() in pname:
                    proc.terminate()
                    killed.append(proc.info["name"])
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass

        if killed:
            return {"success": True, "message": f"✅ بسته شد: {', '.join(set(killed))}"}
        return {"success": False, "error": f"❌ برنامه‌ای با نام '{app_name}' در حال اجرا نیست"}

    # ─────────────────────────────────────────────────────
    # SYSTEM INFO
    # ─────────────────────────────────────────────────────
    def get_info(self) -> Dict:
        try:
            cpu = psutil.cpu_percent(interval=0.5)
            mem = psutil.virtual_memory()
            disk_c = psutil.disk_usage("C:\\")
            boot = datetime.fromtimestamp(psutil.boot_time())
            uptime = datetime.now() - boot
            h = int(uptime.total_seconds() // 3600)
            m = int((uptime.total_seconds() % 3600) // 60)

            battery_info = None
            try:
                batt = psutil.sensors_battery()
                if batt:
                    battery_info = {"percent": round(batt.percent, 1), "plugged": batt.power_plugged}
            except Exception:
                pass

            return {
                "success": True,
                "hostname": socket.gethostname(),
                "cpu_percent": cpu,
                "memory": {
                    "total_gb": round(mem.total / 1e9, 1),
                    "used_gb": round(mem.used / 1e9, 1),
                    "percent": mem.percent,
                },
                "disk_c": {
                    "total_gb": round(disk_c.total / 1e9, 1),
                    "free_gb": round(disk_c.free / 1e9, 1),
                    "percent": disk_c.percent,
                },
                "uptime": f"{h} ساعت و {m} دقیقه",
                "battery": battery_info,
                "message": (
                    f"✅ CPU: {cpu}% | RAM: {mem.percent}% | "
                    f"دیسک: {disk_c.percent}% | آپتایم: {h}h{m}m"
                ),
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ─────────────────────────────────────────────────────
    # SCREENSHOT
    # ─────────────────────────────────────────────────────
    def take_screenshot(self, quality: int = 65) -> Dict:
        if not SCREENSHOT_OK:
            return {"success": False, "error": "pyautogui نصب نیست"}
        try:
            img = pyautogui.screenshot()
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=quality)
            b64 = base64.b64encode(buf.getvalue()).decode()
            return {"success": True, "screenshot_b64": b64, "width": img.width, "height": img.height,
                    "message": "✅ اسکرین‌شات گرفته شد"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ─────────────────────────────────────────────────────
    # RUN SHELL COMMAND
    # ─────────────────────────────────────────────────────
    def run_command(self, command: str) -> Dict:
        if not self.allow_commands:
            return {"success": False, "error": "اجرای دستور shell غیرفعاله"}
        try:
            result = subprocess.run(
                command, shell=True, capture_output=True,
                text=True, timeout=30, encoding="utf-8", errors="replace",
            )
            output = result.stdout.strip()[:2000]
            return {
                "success": result.returncode == 0,
                "stdout": output,
                "stderr": result.stderr[:500],
                "returncode": result.returncode,
                "message": f"✅ دستور اجرا شد:\n{output}" if result.returncode == 0 else f"❌ خطا:\n{result.stderr[:300]}",
            }
        except subprocess.TimeoutExpired:
            return {"success": False, "error": "دستور تایم‌اوت شد (۳۰ ثانیه)"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ─────────────────────────────────────────────────────
    # OPEN URL
    # ─────────────────────────────────────────────────────
    def open_url(self, url: str) -> Dict:
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        try:
            webbrowser.open(url)
            return {"success": True, "message": f"✅ باز شد: {url}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ─────────────────────────────────────────────────────
    # LOCK / SHUTDOWN
    # ─────────────────────────────────────────────────────
    def lock_screen(self) -> Dict:
        try:
            ctypes.windll.user32.LockWorkStation()
        except Exception:
            subprocess.Popen("rundll32.exe user32.dll,LockWorkStation", shell=True)
        return {"success": True, "message": "✅ صفحه قفل شد"}

    def shutdown(self, restart: bool = False) -> Dict:
        if not self.allow_shutdown:
            return {"success": False, "error": "خاموش کردن در config غیرفعاله"}
        cmd = "shutdown /r /t 10" if restart else "shutdown /s /t 10"
        action = "ریستارت" if restart else "خاموش"
        try:
            subprocess.Popen(cmd, shell=True)
            return {"success": True, "message": f"✅ سیستم تا ۱۰ ثانیه دیگه {action} میشه"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def get_processes(self, limit: int = 15) -> Dict:
        try:
            procs = []
            for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent"]):
                try:
                    procs.append({
                        "pid": p.info["pid"],
                        "name": p.info["name"],
                        "cpu": round(p.info["cpu_percent"] or 0, 1),
                        "mem": round(p.info["memory_percent"] or 0, 1),
                    })
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass
            procs.sort(key=lambda x: x["mem"], reverse=True)
            return {"success": True, "processes": procs[:limit],
                    "message": f"✅ {len(procs[:limit])} پروسس فعال"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    def set_volume(self, level: int) -> Dict:
        level = max(0, min(100, level))
        try:
            # روش ۱: pycaw (بهترین روش)
            try:
                from ctypes import cast, POINTER
                from comtypes import CLSCTX_ALL
                from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
                devices   = AudioUtilities.GetSpeakers()
                interface = devices.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                volume    = cast(interface, POINTER(IAudioEndpointVolume))
                volume.SetMasterVolumeLevelScalar(level / 100.0, None)
                return {"success": True, "message": f"✅ ولوم {level}% تنظیم شد"}
            except ImportError:
                pass

            # روش ۲: PowerShell با WScript
            ps = (
                f"$wsh = New-Object -ComObject WScript.Shell; "
                f"$vol = [Math]::Round({level} / 100 * 65535); "
                f"(New-Object -ComObject WScript.Shell).SendKeys([char]174 * 50); "  # مute off
                f"Add-Type -AssemblyName System.Windows.Forms; "
                f"[System.Windows.Forms.SendKeys]::SendWait('')"
            )
            # روش ساده‌تر با nircmd اگه داشتیم
            for nircmd in ["nircmd.exe", r"C:\Windows\nircmd.exe",
                            os.path.join(os.path.expanduser("~"), "nircmd.exe")]:
                if os.path.exists(nircmd):
                    scalar = int(level * 655.35)
                    subprocess.run([nircmd, "setsysvolume", str(scalar)], timeout=5)
                    return {"success": True, "message": f"✅ ولوم {level}% تنظیم شد"}

            # روش آخر: PowerShell Audio
            subprocess.run([
                "powershell", "-c",
                f"$obj = New-Object -ComObject WScript.Shell; "
                f"1..50 | ForEach-Object {{$obj.SendKeys([char]174)}}; "  # volume down to 0
                f"$steps = [Math]::Round({level} / 2); "
                f"1..$steps | ForEach-Object {{$obj.SendKeys([char]175)}}"  # volume up
            ], capture_output=True, timeout=10)
            return {"success": True, "message": f"✅ ولوم ~{level}% تنظیم شد"}
        except Exception as e:
            return {"success": False, "error": str(e)}

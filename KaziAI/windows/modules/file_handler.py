"""
╔══════════════════════════════════════════════════════╗
║   KAZI AI — File System Handler                     ║
║   مدیریت کامل فایل‌های ویندوز                       ║
╚══════════════════════════════════════════════════════╝
"""

import os
import shutil
import logging
from pathlib import Path
from datetime import datetime
from typing import Dict, List, Optional

logger = logging.getLogger("KaziAI.File")


class FileHandler:
    # مسیرهایی که قابل دسترسی هستن
    ALLOWED_ROOTS = [
        "C:\\Users",
        "D:\\",
        "E:\\",
        "F:\\",
        os.path.expanduser("~"),  # home directory
    ]

    # مسیرهایی که هرگز نباید لمس بشن
    FORBIDDEN = [
        "C:\\Windows\\System32",
        "C:\\Windows\\SysWOW64",
        "C:\\Windows\\Boot",
        "C:\\$Recycle.Bin",
        "C:\\Program Files\\WindowsApps",
    ]

    def __init__(self, config: Dict):
        extra_allowed = config.get("system", {}).get("allowed_paths", [])
        self.ALLOWED_ROOTS.extend(extra_allowed)
        logger.info("📁 File Handler initialized")

    # ─────────────────────────────────────────────────────
    def _is_safe(self, path: Path) -> tuple[bool, str]:
        try:
            resolved = str(path.resolve()).lower()
            for forbidden in self.FORBIDDEN:
                if resolved.startswith(forbidden.lower()):
                    return False, f"مسیر محدود شده: {forbidden}"
            return True, ""
        except Exception as e:
            return False, str(e)

    def _format_size(self, size: int) -> str:
        for unit in ["B", "KB", "MB", "GB"]:
            if size < 1024:
                return f"{size:.1f} {unit}"
            size /= 1024
        return f"{size:.1f} TB"

    # ─────────────────────────────────────────────────────
    # LIST DIRECTORY
    # ─────────────────────────────────────────────────────
    def list_directory(self, path: str) -> Dict:
        # Expand environment variables like %USERNAME%
        path = os.path.expandvars(path)
        p = Path(path)

        if not p.exists():
            return {"success": False, "error": f"مسیر وجود نداره: {path}"}
        if not p.is_dir():
            return {"success": False, "error": f"این یه فایله نه فولدر: {path}"}

        safe, reason = self._is_safe(p)
        if not safe:
            return {"success": False, "error": reason}

        items = []
        errors = []

        try:
            entries = sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower()))
            for entry in entries:
                try:
                    stat = entry.stat()
                    items.append({
                        "name": entry.name,
                        "type": "📁 folder" if entry.is_dir() else "📄 file",
                        "is_dir": entry.is_dir(),
                        "size": self._format_size(stat.st_size) if entry.is_file() else "—",
                        "modified": datetime.fromtimestamp(stat.st_mtime).strftime("%Y/%m/%d %H:%M"),
                        "path": str(entry),
                    })
                except PermissionError:
                    errors.append(entry.name)

        except PermissionError:
            return {"success": False, "error": f"دسترسی ممنوع به: {path}"}

        return {
            "success": True,
            "path": str(p),
            "items": items,
            "folders": sum(1 for i in items if i["is_dir"]),
            "files": sum(1 for i in items if not i["is_dir"]),
            "total": len(items),
            "permission_errors": errors,
        }

    # ─────────────────────────────────────────────────────
    # READ FILE
    # ─────────────────────────────────────────────────────
    def read_file(self, path: str, max_kb: int = 512) -> Dict:
        path = os.path.expandvars(path)
        p = Path(path)

        if not p.exists():
            return {"success": False, "error": f"فایل پیدا نشد: {path}"}
        if not p.is_file():
            return {"success": False, "error": "این یه فولدره، نه فایل"}

        safe, reason = self._is_safe(p)
        if not safe:
            return {"success": False, "error": reason}

        size_kb = p.stat().st_size / 1024
        if size_kb > max_kb:
            return {
                "success": False,
                "error": f"فایل خیلی بزرگه ({size_kb:.0f}KB). حداکثر {max_kb}KB",
            }

        # Try multiple encodings (مهم برای فایل‌های فارسی)
        for enc in ["utf-8", "utf-8-sig", "cp1256", "cp1252", "latin-1"]:
            try:
                content = p.read_text(encoding=enc)
                return {
                    "success": True,
                    "path": str(p),
                    "name": p.name,
                    "content": content,
                    "encoding": enc,
                    "size": self._format_size(p.stat().st_size),
                    "lines": len(content.splitlines()),
                }
            except (UnicodeDecodeError, UnicodeError):
                continue

        return {
            "success": False,
            "error": "فایل باینری یا encoding ناشناخته‌ست — نمیشه به‌صورت متن خوند",
        }

    # ─────────────────────────────────────────────────────
    # DELETE
    # ─────────────────────────────────────────────────────
    def delete_item(self, path: str) -> Dict:
        path = os.path.expandvars(path)
        p = Path(path)

        if not p.exists():
            return {"success": False, "error": f"مسیر وجود نداره: {path}"}

        safe, reason = self._is_safe(p)
        if not safe:
            return {"success": False, "error": reason}

        try:
            name = p.name
            if p.is_file():
                p.unlink()
                return {"success": True, "message": f"فایل حذف شد: {name}"}
            else:
                shutil.rmtree(p)
                return {"success": True, "message": f"فولدر و محتواش حذف شد: {name}"}
        except PermissionError:
            return {"success": False, "error": "دسترسی ممنوع — فایل ممکنه توسط برنامه دیگه‌ای باز باشه"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ─────────────────────────────────────────────────────
    # COPY
    # ─────────────────────────────────────────────────────
    def copy_item(self, source: str, destination: str) -> Dict:
        source = os.path.expandvars(source)
        destination = os.path.expandvars(destination)
        src = Path(source)
        dst = Path(destination)

        if not src.exists():
            return {"success": False, "error": f"مبدأ وجود نداره: {source}"}

        for p, label in [(src, "مبدأ"), (dst, "مقصد")]:
            safe, reason = self._is_safe(p)
            if not safe:
                return {"success": False, "error": f"مشکل در {label}: {reason}"}

        try:
            if src.is_file():
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
            else:
                shutil.copytree(src, dst, dirs_exist_ok=True)
            return {"success": True, "message": f"کپی شد:\n{source}\n↓\n{destination}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ─────────────────────────────────────────────────────
    # MOVE
    # ─────────────────────────────────────────────────────
    def move_item(self, source: str, destination: str) -> Dict:
        source = os.path.expandvars(source)
        destination = os.path.expandvars(destination)
        src = Path(source)
        dst = Path(destination)

        if not src.exists():
            return {"success": False, "error": f"مبدأ وجود نداره: {source}"}

        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src), str(dst))
            return {"success": True, "message": f"انتقال یافت:\n{source}\n↓\n{destination}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ─────────────────────────────────────────────────────
    # CREATE FOLDER
    # ─────────────────────────────────────────────────────
    def create_folder(self, path: str) -> Dict:
        path = os.path.expandvars(path)
        p = Path(path)

        safe, reason = self._is_safe(p)
        if not safe:
            return {"success": False, "error": reason}

        try:
            p.mkdir(parents=True, exist_ok=True)
            return {"success": True, "message": f"فولدر ساخته شد: {path}"}
        except Exception as e:
            return {"success": False, "error": str(e)}

    # ─────────────────────────────────────────────────────
    # SEARCH FILES
    # ─────────────────────────────────────────────────────
    def search_files(self, directory: str, pattern: str, limit: int = 20) -> Dict:
        directory = os.path.expandvars(directory)
        p = Path(directory)

        if not p.exists():
            return {"success": False, "error": f"فولدر وجود نداره: {directory}"}

        results = []
        try:
            for item in p.rglob("*"):
                if len(results) >= limit:
                    break
                if pattern.lower() in item.name.lower():
                    safe, _ = self._is_safe(item)
                    if safe:
                        results.append({
                            "name": item.name,
                            "path": str(item),
                            "type": "folder" if item.is_dir() else "file",
                        })
        except PermissionError:
            pass

        return {
            "success": True,
            "results": results,
            "count": len(results),
            "searched_in": directory,
        }

    # ─────────────────────────────────────────────────────
    # WRITE FILE
    # ─────────────────────────────────────────────────────
    def write_file(self, path: str, content: str) -> Dict:
        path = os.path.expandvars(path)
        p = Path(path)

        safe, reason = self._is_safe(p)
        if not safe:
            return {"success": False, "error": reason}

        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
            return {
                "success": True,
                "message": f"فایل ذخیره شد: {path}",
                "size": self._format_size(p.stat().st_size),
            }
        except Exception as e:
            return {"success": False, "error": str(e)}

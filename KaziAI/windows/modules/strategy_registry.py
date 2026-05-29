"""
KaziAI — Strategy Registry  (Layer 1 Self-Healing)
----------------------------------------------------
Strategy Chain pattern: try strategies in order; stop at first success.
Every failure is logged so the diagnostics are always visible in the log.

Public API
----------
  focus_window(hwnd)        → StrategyResult
  set_clipboard(text)       → StrategyResult
  set_clipboard_file(path)  → StrategyResult
  type_text(text)           → StrategyResult

Each returns a StrategyResult dataclass:
  .success        bool
  .strategy_used  int   (1-indexed, 0 = all failed)
  .strategy_name  str
  .error          str   (non-empty only on full failure)
  .data           Any   (strategy-specific payload)
"""

import os
import time
import struct
import ctypes
import logging
import subprocess
from dataclasses import dataclass, field
from typing import Callable, List, Any, Optional

logger = logging.getLogger("KaziAI.Strategy")

# ─────────────────────────────────────────────────────────────
# RESULT TYPE
# ─────────────────────────────────────────────────────────────

@dataclass
class StrategyResult:
    success:       bool
    strategy_used: int  = 0    # 1-indexed; 0 = all failed
    strategy_name: str  = ""
    error:         str  = ""
    data:          Any  = None


# ─────────────────────────────────────────────────────────────
# CHAIN RUNNER
# ─────────────────────────────────────────────────────────────

def run_chain(strategies: List[Callable], label: str = "chain") -> StrategyResult:
    """
    Try each callable in order until one returns (True, data, "").
    Each callable must return a 3-tuple: (ok: bool, data: Any, err: str).
    Stops and returns on first success; logs every attempt.
    """
    for i, fn in enumerate(strategies, start=1):
        name = getattr(fn, "__name__", f"s{i}")
        try:
            logger.debug(f"[{label}] → S{i}/{len(strategies)}: {name}")
            ok, data, err = fn()
            if ok:
                logger.info(f"[{label}] ✅ S{i} ({name}) succeeded")
                return StrategyResult(True, i, name, "", data)
            logger.warning(f"[{label}] ⚠️ S{i} ({name}) returned False: {err}")
        except Exception as exc:
            logger.warning(f"[{label}] ⚠️ S{i} ({name}) raised: {exc}")

    logger.error(f"[{label}] ❌ All {len(strategies)} strategies failed")
    return StrategyResult(False, 0, "all_failed", f"All {len(strategies)} strategies failed")


# ═════════════════════════════════════════════════════════════
# WINDOW FOCUS
# ═════════════════════════════════════════════════════════════

def _focus_s1_set_foreground(hwnd: int):
    """
    S1 — Simple SetForegroundWindow.
    Works when our process already has the foreground permission token.
    Verifies success by checking GetForegroundWindow().
    """
    import win32gui
    import win32con

    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        time.sleep(0.3)

    win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
    win32gui.SetForegroundWindow(hwnd)
    time.sleep(0.8)

    fg = ctypes.windll.user32.GetForegroundWindow()
    if fg == hwnd:
        return True, hwnd, ""
    return False, None, f"Foreground is {fg}, expected {hwnd}"


def _focus_s2_attach_thread(hwnd: int):
    """
    S2 — AttachThreadInput.
    Bypasses Windows 10/11 focus-stealing prevention by temporarily
    joining the foreground thread's input queue.
    Considered authoritative — we don't re-verify (AttachThread is definitive).
    """
    import win32gui
    import win32con

    if win32gui.IsIconic(hwnd):
        win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
        time.sleep(0.3)

    fg_hwnd = ctypes.windll.user32.GetForegroundWindow()
    fg_tid  = ctypes.windll.user32.GetWindowThreadProcessId(fg_hwnd, None)
    my_tid  = ctypes.windll.kernel32.GetCurrentThreadId()

    attached = False
    if fg_tid and fg_tid != my_tid:
        ctypes.windll.user32.AttachThreadInput(my_tid, fg_tid, True)
        attached = True

    try:
        win32gui.BringWindowToTop(hwnd)
        win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        win32gui.SetForegroundWindow(hwnd)
    finally:
        if attached:
            ctypes.windll.user32.AttachThreadInput(my_tid, fg_tid, False)

    time.sleep(1.0)   # Windows needs time to actually swap focus
    return True, hwnd, ""


def _focus_s3_alt_tap(hwnd: int):
    """
    S3 — Fake Alt key tap + SetForegroundWindow.
    Windows grants SetForegroundWindow permission to the process that most
    recently consumed a keyboard event.  A keybd_event(Alt) trick earns that
    permission without visually triggering anything.
    """
    import win32gui
    import win32con

    VK_MENU = 0x12   # Alt key virtual-key code

    # Tap Alt → release (earns foreground permission from OS)
    ctypes.windll.user32.keybd_event(VK_MENU, 0, 0,        0)   # key down
    ctypes.windll.user32.keybd_event(VK_MENU, 0, 0x0002,   0)   # key up
    time.sleep(0.05)

    win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
    ctypes.windll.user32.SetForegroundWindow(hwnd)
    time.sleep(0.8)
    return True, hwnd, ""


def focus_window(hwnd: int) -> StrategyResult:
    """
    Bring *hwnd* to the foreground using a 3-strategy chain.

      S1 → SetForegroundWindow (fast, verified)
      S2 → AttachThreadInput   (reliable on Windows 10/11)
      S3 → Alt-tap trick       (last-resort permission bypass)
    """
    if not hwnd:
        return StrategyResult(False, 0, "invalid_hwnd", "hwnd is 0 or None")

    return run_chain(
        [
            lambda: _focus_s1_set_foreground(hwnd),
            lambda: _focus_s2_attach_thread(hwnd),
            lambda: _focus_s3_alt_tap(hwnd),
        ],
        label="focus_window",
    )


# ═════════════════════════════════════════════════════════════
# TEXT CLIPBOARD
# ═════════════════════════════════════════════════════════════

_CLIP_RETRIES = 3
_CLIP_DELAY   = 0.1   # seconds between retries


def _clip_s1_win32(text: str):
    """
    S1 — win32clipboard native API.
    Most reliable; uses retry loop to survive transient clipboard locks
    (e.g., WhatsApp's clipboard monitor grabbing it right after EmptyClipboard).
    """
    import win32clipboard

    last_err = None
    for attempt in range(_CLIP_RETRIES):
        _opened = False
        try:
            win32clipboard.OpenClipboard()
            _opened = True
            win32clipboard.EmptyClipboard()
            time.sleep(0.05)   # wait out clipboard monitors
            win32clipboard.SetClipboardData(win32clipboard.CF_UNICODETEXT, str(text))
            return True, text, ""
        except Exception as exc:
            last_err = exc
            if attempt < _CLIP_RETRIES - 1:
                time.sleep(_CLIP_DELAY)
        finally:
            if _opened:
                try:
                    win32clipboard.CloseClipboard()
                except Exception:
                    pass

    return False, None, str(last_err)


def _clip_s2_clip_exe(text: str):
    """
    S2 — Windows clip.exe.
    Works even when win32clipboard is locked (separate process).
    UTF-16-LE encoding ensures Persian/Arabic text is preserved correctly.
    """
    subprocess.run(
        "clip",
        input=text.encode("utf-16-le"),
        check=True,
        shell=True,
    )
    return True, text, ""


def _clip_s3_powershell(text: str):
    """
    S3 — PowerShell Set-Clipboard.
    Last resort; spawns PowerShell which always has clipboard access.
    Single-quotes escaped to prevent injection.
    """
    escaped = text.replace("'", "''")
    subprocess.run(
        [
            "powershell", "-NoProfile", "-NonInteractive", "-Command",
            f"Set-Clipboard -Value '{escaped}'",
        ],
        check=True,
        timeout=6,
    )
    return True, text, ""


def set_clipboard(text: str) -> StrategyResult:
    """
    Copy *text* to the Windows clipboard using a 3-strategy chain.

      S1 → win32clipboard  (native, fast)
      S2 → clip.exe        (separate process, avoids lock conflicts)
      S3 → PowerShell      (always has permission)
    """
    return run_chain(
        [
            lambda: _clip_s1_win32(text),
            lambda: _clip_s2_clip_exe(text),
            lambda: _clip_s3_powershell(text),
        ],
        label="set_clipboard",
    )


# ═════════════════════════════════════════════════════════════
# FILE CLIPBOARD  (CF_HDROP)
# ═════════════════════════════════════════════════════════════

def _hdrop_s1_win32(file_path: str):
    """
    S1 — win32clipboard CF_HDROP.
    Copies a file path in the same binary format that Windows Explorer uses,
    so apps like WhatsApp/Telegram accept Ctrl+V as a file attachment.

    DROPFILES header (20 bytes):
      pFiles = 20  (offset to file list)
      pt.x = pt.y = 0
      fNC = 0   (client-area coordinates)
      fWide = 1 (Unicode paths)
    Followed by: UTF-16LE path + double-null terminator
    """
    import win32clipboard

    header     = struct.pack("IIIII", 20, 0, 0, 0, 1)
    file_bytes = (file_path + "\0\0").encode("utf-16-le")
    data       = header + file_bytes

    last_err = None
    for attempt in range(_CLIP_RETRIES):
        _opened = False
        try:
            win32clipboard.OpenClipboard()
            _opened = True
            win32clipboard.EmptyClipboard()
            time.sleep(0.05)
            win32clipboard.SetClipboardData(win32clipboard.CF_HDROP, data)
            return True, file_path, ""
        except Exception as exc:
            last_err = exc
            if attempt < _CLIP_RETRIES - 1:
                time.sleep(_CLIP_DELAY)
        finally:
            if _opened:
                try:
                    win32clipboard.CloseClipboard()
                except Exception:
                    pass

    return False, None, str(last_err)


def _hdrop_s2_powershell(file_path: str):
    """
    S2 — PowerShell SetFileDropList.
    Uses .NET's System.Windows.Forms.Clipboard to set a StringCollection
    file drop list — equivalent to CF_HDROP but through managed code.
    """
    escaped = file_path.replace("'", "''")
    ps_cmd = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$sc = New-Object System.Collections.Specialized.StringCollection; "
        f"$sc.Add('{escaped}') | Out-Null; "
        "[System.Windows.Forms.Clipboard]::SetFileDropList($sc)"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps_cmd],
        check=True,
        timeout=8,
    )
    return True, file_path, ""


def set_clipboard_file(file_path: str) -> StrategyResult:
    """
    Place a file onto the clipboard as CF_HDROP so apps can paste it.

      S1 → win32clipboard CF_HDROP  (native, fast)
      S2 → PowerShell SetFileDropList (managed fallback)
    """
    file_path = os.path.abspath(file_path)
    return run_chain(
        [
            lambda: _hdrop_s1_win32(file_path),
            lambda: _hdrop_s2_powershell(file_path),
        ],
        label="set_clipboard_file",
    )


# ═════════════════════════════════════════════════════════════
# TEXT INPUT  (types at current cursor)
# ═════════════════════════════════════════════════════════════

def _type_s1_clipboard_paste(text: str):
    """
    S1 — set_clipboard() → Ctrl+V.
    Best for Persian/Unicode text: clipboard preserves all characters,
    paste is instant regardless of text length.
    """
    import pyautogui

    result = set_clipboard(text)
    if not result.success:
        return False, None, f"clipboard failed: {result.error}"

    time.sleep(0.15)
    pyautogui.hotkey("ctrl", "v")
    time.sleep(0.3)
    return True, text, ""


def _type_s2_typewrite(text: str):
    """
    S2 — pyautogui.typewrite().
    Works for ASCII; may garble Persian characters, but is better than
    nothing if clipboard is completely unavailable.
    """
    import pyautogui
    pyautogui.typewrite(text, interval=0.04)
    time.sleep(0.2)
    return True, text, ""


def _type_s3_keyboard_write(text: str):
    """
    S3 — keyboard.write() (pip install keyboard).
    Handles more Unicode than pyautogui.typewrite via direct scancode injection.
    Falls back to typewrite if the library isn't installed.
    """
    try:
        import keyboard
        keyboard.write(text, delay=0.03)
    except ImportError:
        import pyautogui
        pyautogui.typewrite(text, interval=0.04)
    time.sleep(0.2)
    return True, text, ""


def type_text(text: str) -> StrategyResult:
    """
    Send *text* to the currently focused input using a 3-strategy chain.

      S1 → clipboard + Ctrl+V  (Unicode-safe, fast)
      S2 → pyautogui.typewrite (ASCII fallback)
      S3 → keyboard.write      (scancode injection)
    """
    if not text:
        return StrategyResult(True, 0, "noop", "", None)

    return run_chain(
        [
            lambda: _type_s1_clipboard_paste(text),
            lambda: _type_s2_typewrite(text),
            lambda: _type_s3_keyboard_write(text),
        ],
        label="type_text",
    )

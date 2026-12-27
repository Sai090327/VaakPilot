#!/usr/bin/env python3
"""Cross-platform desktop input backend for VaakPilot (Linux Sway + Windows 11).

Zero extra dependencies:
- Windows 11 (`win32`): uses built-in Win32 `user32.dll` (`SendInput`, `SetCursorPos`,
  `EnumWindows`, `SetForegroundWindow`, `KEYEVENTF_UNICODE`, `MOUSEEVENTF_WHEEL`)
  for smooth eased drag-and-drop, real clicks, Unicode typing, and scrolling.
- Linux Sway (`linux`): delegates to `swaymsg` + pure-Python `/dev/uinput` (`VirtualInput`).
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from typing import Any

IS_WINDOWS = sys.platform == "win32"


def _ease_in_out(t: float) -> float:
    return t * t * (3.0 - 2.0 * t)


# ─────────────────────────────────────────────────────────────────────────────
# Windows 11 backend (pure ctypes, zero pip installs)
# ─────────────────────────────────────────────────────────────────────────────
if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    # Enable per-monitor DPI awareness so pixel coordinates match screenshots 1:1
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass

    INPUT_MOUSE = 0
    INPUT_KEYBOARD = 1
    MOUSEEVENTF_MOVE = 0x0001
    MOUSEEVENTF_LEFTDOWN = 0x0002
    MOUSEEVENTF_LEFTUP = 0x0004
    MOUSEEVENTF_RIGHTDOWN = 0x0008
    MOUSEEVENTF_RIGHTUP = 0x0010
    MOUSEEVENTF_WHEEL = 0x0800
    KEYEVENTF_KEYUP = 0x0002
    KEYEVENTF_UNICODE = 0x0004
    WHEEL_DELTA = 120

    VK_MAP: dict[str, int] = {
        "esc": 0x1B, "escape": 0x1B, "enter": 0x0D, "return": 0x0D,
        "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E, "del": 0x2E,
        "ctrl": 0x11, "control": 0x11, "lctrl": 0x11,
        "shift": 0x10, "lshift": 0x10,
        "alt": 0x12, "lalt": 0x12,
        "super": 0x5B, "meta": 0x5B, "win": 0x5B, "cmd": 0x5B, "mod": 0x5B, "mod4": 0x5B,
        "left": 0x25, "arrow_left": 0x25, "up": 0x26, "arrow_up": 0x26,
        "right": 0x27, "arrow_right": 0x27, "down": 0x28, "arrow_down": 0x28,
        "home": 0x24, "end": 0x23, "page_up": 0x21, "pgup": 0x21, "pageup": 0x21,
        "page_down": 0x22, "pgdn": 0x22, "pagedown": 0x22,
        **{chr(c): c - 32 for c in range(ord("a"), ord("z") + 1)},
        **{str(d): 0x30 + d for d in range(10)},
        **{f"f{n}": 0x70 + n - 1 for n in range(1, 13)},
    }

    class _MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class _KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong)),
        ]

    class _HARDWAREINPUT(ctypes.Structure):
        _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("mi", _MOUSEINPUT), ("ki", _KEYBDINPUT), ("hi", _HARDWAREINPUT)]

    class _INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]

    def _send_mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> None:
        inp = _INPUT(type=INPUT_MOUSE)
        inp.union.mi = _MOUSEINPUT(dx, dy, ctypes.c_uint32(data).value, flags, 0, None)
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))

    def _send_vk(vk: int, keyup: bool = False) -> None:
        inp = _INPUT(type=INPUT_KEYBOARD)
        inp.union.ki = _KEYBDINPUT(vk, 0, KEYEVENTF_KEYUP if keyup else 0, 0, None)
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(inp))

    def _send_unicode_char(ch: str) -> None:
        code = ord(ch)
        if code > 0xFFFF:
            # UTF-16 surrogate pair for emoji / astral chars
            encoded = ch.encode("utf-16-le")
            units = [int.from_bytes(encoded[i : i + 2], "little") for i in range(0, len(encoded), 2)]
        else:
            units = [code]
        for u in units:
            dn = _INPUT(type=INPUT_KEYBOARD)
            dn.union.ki = _KEYBDINPUT(0, u, KEYEVENTF_UNICODE, 0, None)
            up = _INPUT(type=INPUT_KEYBOARD)
            up.union.ki = _KEYBDINPUT(0, u, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0, None)
            user32.SendInput(1, ctypes.byref(dn), ctypes.sizeof(dn))
            user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(up))
            time.sleep(0.004)

    def get_screen_size() -> tuple[int, int]:
        return int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1))

    def move_cursor(x: int, y: int) -> None:
        user32.SetCursorPos(int(x), int(y))

    def click(x: int, y: int, button: str = "button1", count: int = 1) -> None:
        move_cursor(x, y)
        time.sleep(0.06)
        down_f, up_f = (
            (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP)
            if button in ("button3", "right")
            else (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP)
        )
        for i in range(count):
            _send_mouse(down_f)
            time.sleep(0.04)
            _send_mouse(up_f)
            if i + 1 < count:
                time.sleep(0.08)

    def drag(x1: int, y1: int, x2: int, y2: int, steps: int = 24, duration_s: float = 0.42) -> None:
        """Real smooth eased Win32 drag-and-drop (works in Explorer, Paint, GIMP, browsers)."""
        move_cursor(x1, y1)
        time.sleep(0.07)
        _send_mouse(MOUSEEVENTF_LEFTDOWN)
        time.sleep(0.06)
        n = max(4, steps)
        dt = max(0.008, duration_s / n)
        try:
            for i in range(1, n + 1):
                t = _ease_in_out(i / n)
                cx = int(round(x1 + (x2 - x1) * t))
                cy = int(round(y1 + (y2 - y1) * t))
                move_cursor(cx, cy)
                _send_mouse(MOUSEEVENTF_MOVE, 0, 0)
                time.sleep(dt)
            time.sleep(0.05)
        finally:
            _send_mouse(MOUSEEVENTF_LEFTUP)

    def scroll(steps: int = -6) -> None:
        direction = 1 if steps > 0 else -1
        for _ in range(abs(steps)):
            _send_mouse(MOUSEEVENTF_WHEEL, data=direction * WHEEL_DELTA)
            time.sleep(0.025)

    def type_text(text: str, press_enter: bool = False) -> None:
        for ch in text:
            if ch == "\n":
                _send_vk(VK_MAP["enter"], False)
                _send_vk(VK_MAP["enter"], True)
            else:
                _send_unicode_char(ch)
        if press_enter:
            time.sleep(0.08)
            _send_vk(VK_MAP["enter"], False)
            _send_vk(VK_MAP["enter"], True)

    def press_hotkey(combo: str) -> None:
        parts = [p.strip().lower() for p in combo.replace("-", "+").split("+") if p.strip()]
        vks = [VK_MAP[p] for p in parts if p in VK_MAP]
        if not vks:
            raise ValueError(f"Unknown hotkey combo: {combo!r}")
        for vk in vks:
            _send_vk(vk, False)
            time.sleep(0.02)
        time.sleep(0.04)
        for vk in reversed(vks):
            _send_vk(vk, True)
            time.sleep(0.02)

    def focus_app(query: str) -> bool:
        q = query.strip().lower()
        target_hwnd: list[int] = []
        EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def cb(hwnd: int, _lp: int) -> bool:
            if user32.IsWindowVisible(hwnd):
                length = user32.GetWindowTextLengthW(hwnd)
                if length > 0:
                    buf = ctypes.create_unicode_buffer(length + 1)
                    user32.GetWindowTextW(hwnd, buf, length + 1)
                    if q in buf.value.lower():
                        target_hwnd.append(hwnd)
                        return False
            return True

        user32.EnumWindows(EnumWindowsProc(cb), 0)
        if not target_hwnd:
            return False
        hwnd = target_hwnd[0]
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        return True

    def launch_app(cmd: str) -> None:
        subprocess.Popen(cmd, shell=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

# ─────────────────────────────────────────────────────────────────────────────
# Linux Sway backend (swaymsg + pure-Python /dev/uinput)
# ─────────────────────────────────────────────────────────────────────────────
else:
    from uinput_kb import VirtualInput

    def get_screen_size() -> tuple[int, int]:
        res = subprocess.run(["swaymsg", "-t", "get_outputs"], capture_output=True, text=True, check=True)
        for out in json.loads(res.stdout):
            if out.get("active"):
                rect = out["rect"]
                return int(rect["width"]), int(rect["height"])
        return 1920, 1080

    def move_cursor(x: int, y: int) -> None:
        res = subprocess.run(["swaymsg", "seat", "seat0", "cursor", "set", str(x), str(y)], capture_output=True, text=True)
        if res.returncode != 0:
            raise RuntimeError(f"swaymsg cursor set failed: {res.stderr.strip() or res.stdout.strip()}")

    def click(x: int, y: int, button: str = "button1", count: int = 1) -> None:
        move_cursor(x, y)
        time.sleep(0.09)
        for i in range(count):
            p = subprocess.run(["swaymsg", "seat", "seat0", "cursor", "press", button], capture_output=True, text=True)
            if p.returncode != 0:
                raise RuntimeError(f"swaymsg press failed: {p.stderr.strip() or p.stdout.strip()}")
            time.sleep(0.05)
            r = subprocess.run(["swaymsg", "seat", "seat0", "cursor", "release", button], capture_output=True, text=True)
            if r.returncode != 0:
                raise RuntimeError(f"swaymsg release failed: {r.stderr.strip() or r.stdout.strip()}")
            if i + 1 < count:
                time.sleep(0.08)

    def drag(x1: int, y1: int, x2: int, y2: int, steps: int = 24, duration_s: float = 0.42) -> None:
        """Real smooth eased drag-and-drop on Sway Wayland."""
        move_cursor(x1, y1)
        time.sleep(0.07)
        p = subprocess.run(["swaymsg", "seat", "seat0", "cursor", "press", "button1"], capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError(f"swaymsg drag press failed: {p.stderr.strip() or p.stdout.strip()}")
        n = max(4, steps)
        dt = max(0.008, duration_s / n)
        try:
            for i in range(1, n + 1):
                t = _ease_in_out(i / n)
                cx = int(round(x1 + (x2 - x1) * t))
                cy = int(round(y1 + (y2 - y1) * t))
                move_cursor(cx, cy)
                time.sleep(dt)
            time.sleep(0.05)
        finally:
            subprocess.run(["swaymsg", "seat", "seat0", "cursor", "release", "button1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def focus_app(query: str) -> bool:
        q = query.strip().lower()
        if not q:
            return False
        res = subprocess.run(["swaymsg", "-t", "get_tree"], capture_output=True, text=True)
        if res.returncode != 0:
            return False
        found_id: int | None = None

        def walk(node: dict[str, Any]) -> None:
            nonlocal found_id
            if found_id is not None:
                return
            if node.get("pid"):
                app_id = str(node.get("app_id") or "").lower()
                cls = str((node.get("window_properties") or {}).get("class") or "").lower()
                name = str(node.get("name") or "").lower()
                if q in app_id or q in cls or q in name:
                    found_id = int(node["id"])
                    return
            for child in node.get("nodes", []) + node.get("floating_nodes", []):
                walk(child)

        walk(json.loads(res.stdout))
        if found_id is None:
            return False
        f = subprocess.run(["swaymsg", f"[con_id={found_id}]", "focus"], capture_output=True, text=True)
        return f.returncode == 0

    def launch_app(cmd: str) -> None:
        if not cmd.strip().startswith(("firefox", "foot", "nautilus", "gtk-launch", "gimp")):
            subprocess.Popen(cmd, shell=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            subprocess.run(["swaymsg", "exec", cmd], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

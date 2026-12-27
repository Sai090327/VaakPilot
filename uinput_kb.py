#!/usr/bin/env python3
"""VaakPilot native /dev/uinput virtual keyboard + hi-res scroll wheel for Sway Wayland.

- Pure ASCII text is typed directly as real hardware key events (works identically in
  browsers, Electron/Discord, GTK apps, and terminals — zero clipboard race condition).
- Unicode text (Telugu, Hindi, Tamil, etc.) falls back cleanly to detached wl-copy + paste.
- Scrolling emits BOTH REL_WHEEL and REL_WHEEL_HI_RES (120 units/notch) for modern libinput.
"""

from __future__ import annotations

import fcntl
import os
import struct
import subprocess
import time

# Linux input event constants
EV_SYN = 0x00
EV_KEY = 0x01
EV_REL = 0x02
SYN_REPORT = 0x00
REL_WHEEL = 0x08
REL_WHEEL_HI_RES = 0x0B

UI_SET_EVBIT = 0x40045564
UI_SET_KEYBIT = 0x40045565
UI_SET_RELBIT = 0x40045566
UI_DEV_SETUP = 0x405C5503
UI_DEV_CREATE = 0x5501
UI_DEV_DESTROY = 0x5502

KEYCODES: dict[str, int] = {
    "esc": 1, "escape": 1,
    "1": 2, "2": 3, "3": 4, "4": 5, "5": 6, "6": 7, "7": 8, "8": 9, "9": 10, "0": 11,
    "-": 12, "minus": 12, "=": 13, "equal": 13, "backspace": 14, "tab": 15,
    "q": 16, "w": 17, "e": 18, "r": 19, "t": 20, "y": 21, "u": 22, "i": 23, "o": 24, "p": 25,
    "[": 26, "]": 27, "enter": 28, "return": 28,
    "ctrl": 29, "control": 29, "lctrl": 29,
    "a": 30, "s": 31, "d": 32, "f": 33, "g": 34, "h": 35, "j": 36, "k": 37, "l": 38,
    ";": 39, "'": 40, "`": 41, "shift": 42, "lshift": 42, "\\": 43,
    "z": 44, "x": 45, "c": 46, "v": 47, "b": 48, "n": 49, "m": 50,
    ",": 51, ".": 52, "/": 53,
    "alt": 56, "lalt": 56, "space": 57,
    "f1": 59, "f2": 60, "f3": 61, "f4": 62, "f5": 63, "f6": 64,
    "f7": 65, "f8": 66, "f9": 67, "f10": 68, "f11": 87, "f12": 88,
    "home": 102, "up": 103, "arrow_up": 103, "page_up": 104, "pgup": 104, "pageup": 104,
    "left": 105, "arrow_left": 105, "right": 106, "arrow_right": 106,
    "end": 107, "down": 108, "arrow_down": 108, "page_down": 109, "pgdn": 109, "pagedown": 109,
    "delete": 111, "del": 111,
    "super": 125, "meta": 125, "win": 125, "mod": 125, "mod4": 125, "cmd": 125,
}

# US keyboard ASCII -> (keycode_name, needs_shift)
SHIFTED_ASCII: dict[str, str] = {
    "!": "1", "@": "2", "#": "3", "$": "4", "%": "5", "^": "6", "&": "7", "*": "8", "(": "9", ")": "0",
    "_": "-", "+": "=", "{": "[", "}": "]", "|": "\\", ":": ";", '"': "'", "~": "`", "<": ",", ">": ".", "?": "/",
}

EVENT_FMT = "<qqHHi"


class VirtualInput:
    """Persistent lightweight virtual keyboard + hi-res scroll wheel backed by /dev/uinput."""

    def __init__(self, name: bytes = b"vaakpilot-input") -> None:
        self._fd: int | None = None
        self._name = name

    def open(self) -> None:
        if self._fd is not None:
            return
        fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        fcntl.ioctl(fd, UI_SET_EVBIT, EV_KEY)
        fcntl.ioctl(fd, UI_SET_EVBIT, EV_REL)
        fcntl.ioctl(fd, UI_SET_RELBIT, REL_WHEEL)
        fcntl.ioctl(fd, UI_SET_RELBIT, REL_WHEEL_HI_RES)
        for code in sorted(set(KEYCODES.values())):
            fcntl.ioctl(fd, UI_SET_KEYBIT, code)
        # Also advertise BTN_LEFT so libinput cleanly registers the pointer capability
        fcntl.ioctl(fd, UI_SET_KEYBIT, 0x110)  # BTN_LEFT
        setup = struct.pack("<HHHH80sI", 0x03, 0x1D6B, 0x0104, 1, self._name[:79], 0)
        fcntl.ioctl(fd, UI_DEV_SETUP, setup)
        fcntl.ioctl(fd, UI_DEV_CREATE)
        self._fd = fd
        time.sleep(0.35)

    def close(self) -> None:
        if self._fd is not None:
            try:
                fcntl.ioctl(self._fd, UI_DEV_DESTROY)
            except OSError:
                pass
            os.close(self._fd)
            self._fd = None

    def _emit(self, ev_type: int, code: int, value: int) -> None:
        assert self._fd is not None
        now = time.time()
        sec = int(now)
        usec = int((now - sec) * 1_000_000)
        os.write(self._fd, struct.pack(EVENT_FMT, sec, usec, ev_type, code, value))

    def _syn(self) -> None:
        self._emit(EV_SYN, SYN_REPORT, 0)

    def _tap_key(self, code: int, shift: bool = False) -> None:
        shift_code = KEYCODES["shift"]
        if shift:
            self._emit(EV_KEY, shift_code, 1)
            self._syn()
            time.sleep(0.008)
        self._emit(EV_KEY, code, 1)
        self._syn()
        time.sleep(0.012)
        self._emit(EV_KEY, code, 0)
        self._syn()
        if shift:
            time.sleep(0.006)
            self._emit(EV_KEY, shift_code, 0)
            self._syn()
        time.sleep(0.012)

    def press_hotkey(self, combo: str) -> None:
        """Press a hotkey combo like 'ctrl+l', 'ctrl+shift+v', or 'enter'."""
        self.open()
        parts = [p.strip().lower() for p in combo.replace("-", "+").split("+") if p.strip()]
        codes = []
        for part in parts:
            if part not in KEYCODES:
                raise ValueError(f"Unknown key name: {part!r}")
            codes.append(KEYCODES[part])

        for code in codes:
            self._emit(EV_KEY, code, 1)
            self._syn()
            time.sleep(0.025)
        time.sleep(0.045)
        for code in reversed(codes):
            self._emit(EV_KEY, code, 0)
            self._syn()
            time.sleep(0.02)

    def _type_ascii_direct(self, text: str) -> None:
        for ch in text:
            if ch == "\n":
                self._tap_key(KEYCODES["enter"])
            elif ch == "\t":
                self._tap_key(KEYCODES["tab"])
            elif ch == " ":
                self._tap_key(KEYCODES["space"])
            elif "a" <= ch <= "z":
                self._tap_key(KEYCODES[ch], shift=False)
            elif "A" <= ch <= "Z":
                self._tap_key(KEYCODES[ch.lower()], shift=True)
            elif ch in KEYCODES:
                self._tap_key(KEYCODES[ch], shift=False)
            elif ch in SHIFTED_ASCII:
                self._tap_key(KEYCODES[SHIFTED_ASCII[ch]], shift=True)

    def type_text(self, text: str, press_enter: bool = False, terminal_paste: bool = False) -> None:
        """Type ASCII directly as real keystrokes; paste Unicode via detached wl-copy."""
        self.open()
        is_pure_ascii = all(ord(c) < 128 for c in text)
        if is_pure_ascii and len(text) <= 180:
            self._type_ascii_direct(text)
        else:
            subprocess.Popen(
                ["wl-copy", "--", text],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            time.sleep(0.28)
            self.press_hotkey("ctrl+shift+v" if terminal_paste else "ctrl+v")
        if press_enter:
            time.sleep(0.1)
            self.press_hotkey("enter")

    def scroll(self, steps: int = -6) -> None:
        """Scroll mouse wheel smoothly (negative = down, positive = up) with hi-res support."""
        self.open()
        direction = 1 if steps > 0 else -1
        for _ in range(abs(steps)):
            self._emit(EV_REL, REL_WHEEL, direction)
            self._emit(EV_REL, REL_WHEEL_HI_RES, direction * 120)
            self._syn()
            time.sleep(0.035)

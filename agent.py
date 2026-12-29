#!/usr/bin/env python3
"""VaakPilot — High-fidelity native multi-step Sway computer-use agent engine.

Integrates 5 live Sarvam AI models in one native Linux (Wayland/Sway) loop:
1. `saaras:v4`       — live mic STT (`codemix`, auto-stop VAD, keyterm boosting)
2. `embeddinggemma-2`— semantic workflow memory recall & persistence
3. `glm5.3-flash`    — precision vision + multi-step action planner (`gemma4` optional)
4. `clef`            — calibrated destructive-risk probability gate (Decisions API)
5. `bulbul:v4-flash` — natural spoken feedback across Telugu, Hindi, Tamil & English
"""

from __future__ import annotations

import argparse
import array
import base64
import io
import json
import math
import os
import shlex
import subprocess
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Any, Callable

from PIL import Image
from sarvamai import SarvamAI

import platform_input
from mcp_client import MCPManager
from memory import SemanticMemory
from providers import plan_with_provider, score_risk
from settings import (
    get_active_sarvam_key,
    get_enabled_agents,
    get_enabled_mcp_servers,
    load_dotenv_into_env,
    load_settings,
)
if not platform_input.IS_WINDOWS:
    from uinput_kb import VirtualInput
else:
    class VirtualInput:  # type: ignore[no-redef]
        def open(self) -> None: ...
        def close(self) -> None: ...
        def type_text(self, text: str, press_enter: bool = False, terminal_paste: bool = False) -> None:
            platform_input.type_text(text, press_enter=press_enter)
        def press_hotkey(self, combo: str) -> None:
            platform_input.press_hotkey(combo)
        def scroll(self, steps: int = -6) -> None:
            platform_input.scroll(steps)

PROJECT_DIR = Path(__file__).resolve().parent
HISTORY_LOG_PATH = PROJECT_DIR / "output" / "history.jsonl"

DEFAULT_KEYTERMS = [
    "Sarvam AI",
    "VaakPilot",
    "YouTube",
    "Firefox",
    "GitHub",
    "skip ad",
    "new tab",
    "close tab",
    "terminal",
    "pause",
    "play",
]

SYSTEM_PROMPT = """You are VaakPilot, an autonomous multi-step desktop computer-use agent running on Linux Sway (Wayland).
You understand commands in English, Telugu, Tenglish, Hindi, Hinglish, Tamil, Tanglish, and other Indian languages.

Your job is to COMPLETE the user's ENTIRE goal step by step — NOT just click one tab and stop.
Each turn you see the CURRENT screenshot and the history of actions already taken. Return ONLY ONE JSON object for the single NEXT action.

Coordinate system:
- Return pixel coordinates (x, y) strictly inside the EXACT attached image size ("Image size: WxH").
- x=0 is the left edge, x=W is the right edge. y=0 is the top edge, y=H is the bottom edge.
- NEVER assume 1920x1080 — measure proportions directly on the attached WxH image!
- Aim at the EXACT center of the button, link, tab, input field, or icon.

Available actions:
- "click"        : click at (x, y)
- "double_click" : double-click at (x, y)
- "right_click"  : right-click at (x, y)
- "drag"         : press left mouse at (x, y), smoothly drag to (to_x, to_y), and release (for drawing strokes, sliders, selecting text, drag-and-drop)
- "type"         : paste Unicode text into the currently focused field (set "text", and optionally "press_enter": true)
- "hotkey"       : press a key combo in "text" (e.g. "ctrl+t", "ctrl+l", "enter", "escape", "ctrl+w", "alt+tab", "super+Return")
- "focus"        : focus an already-open window by app name in "text" (e.g. "firefox", "gimp", "foot") — faster and more reliable than clicking
- "launch"       : launch an app command in "text" (e.g. "firefox", "foot", "gimp")
- "scroll"       : scroll page; set "text" to "down" or "up"
- "wait"         : wait 1.5s for a page/app to finish loading
- "delegate"     : hand a heavy coding/repo/research task to an enabled external CLI agent (set "target" to agent id, "text" to the prompt)
- "mcp_tool"     : call an enabled MCP tool (set "target" to "server:tool_name", "text" to JSON arguments object)
- "done"         : ONLY when the user's FULL goal is visibly completed on the current screen!
- "ask_user"     : only if genuinely blocked, unclear, or the task needs a specialized tool (e.g. photorealistic AI painting instead of manual mouse strokes)

Required JSON schema:
{
  "action": "click" | "double_click" | "right_click" | "drag" | "type" | "hotkey" | "focus" | "launch" | "scroll" | "wait" | "delegate" | "mcp_tool" | "done" | "ask_user",
  "target": "short label of element/step",
  "x": integer pixel x in [0, W] or null,
  "y": integer pixel y in [0, H] or null,
  "to_x": integer drag end x in [0, W] or null (for "drag" only),
  "to_y": integer drag end y in [0, H] or null (for "drag" only),
  "text": string or null,
  "press_enter": true or false,
  "terminal_paste": true if typing into a terminal app (uses Ctrl+Shift+V), else false,
  "reason": "one short natural sentence explaining this step"
}

Tips for completing multi-step browser tasks FAST:
- Installed browser on this machine: `firefox`.
- For opening a specific website or search (e.g. YouTube/Google search), prefer `"action": "launch"` with a direct URL, e.g. `"text": "firefox 'https://www.youtube.com/results?search_query=sarvam+ai'"` — it opens straight to the results in 1 step!
- To switch between already-open apps (e.g. Firefox ↔ GIMP ↔ terminal), use `"action": "focus"` with `"text": "firefox"` or `"gimp"` or `"foot"`.
- Respect the user's language strictly: if they ask in Telugu (or for Telugu news), search specifically for Telugu content (e.g. `telugu latest news today`), NEVER Hindi.
- When the user asks to SUMMARIZE or EXPLAIN news/results/content, as soon as headlines or text are clearly visible on screen, return `"action": "done"` immediately with a concise 3–5 point summary inside `"reason"` (keep it under 60 words). Do NOT loop endlessly clicking random videos.
- STRICT COMPLETION CHECK: NEVER return `"done"` if the user asked to draw/paint/write/edit/send something and only a blank canvas or single dot is visible! Be honest: for detailed artwork, use `"ask_user"` to explain that manual mouse strokes can only sketch simple shapes and offer to use an image generator or script instead.
- Never repeat the exact same action if the screen didn't change — try a hotkey, focus, launch, scroll, or different coordinates."""

LANG_SPEAKERS = {
    "Auto": ("unknown", "en-IN", "roopa_en_conversational", "Match the user's language style naturally (Tenglish for Tenglish, Hinglish for Hinglish, English for English)."),
    "TE": ("te-IN", "te-IN", "kavitha_te_conversation", "Write reason in natural Tenglish (Telugu written in English letters)."),
    "HI": ("hi-IN", "hi-IN", "sanchita_hi_assistant", "Write reason in natural Hinglish (Hindi written in English letters)."),
    "TA": ("ta-IN", "ta-IN", "vijay_ta_narration", "Write reason in natural Tanglish (Tamil written in English letters)."),
    "EN": ("en-IN", "en-IN", "roopa_en_conversational", "Write reason in concise, friendly English."),
}


def estimate_step_budget(goal: str) -> int:
    """Dynamically pick an initial step budget from prompt complexity (0ms, provider-agnostic)."""
    g = goal.lower().strip()
    words = g.split()
    score = 0
    # Multi-clause / sequential cues (English + Tenglish/Hinglish hints)
    for kw in (" and ", " then ", " after ", " also ", " finally ", ",", ";", " tarvata ", " phir ", " aur ", " mariyu "):
        score += g.count(kw) * 2
    # Heavy workflow verbs
    for kw in ("compare", "research", "fill", "form", "login", "sign in", "upload", "download", "write", "create", "build", "debug", "install", "send", "message", "email", "book", "buy", "order", "playlist", "settings", "multiple", "all"):
        if kw in g:
            score += 2
    # Quick single-action commands stay tight
    if len(words) <= 4 and score == 0:
        return 6
    if score <= 2 and len(words) <= 10:
        return 12
    if score <= 5:
        return 22
    return 35


def load_env(env_path: Path | None = None) -> None:
    load_dotenv_into_env(env_path)


def parse_json_object(content: str) -> dict:
    text = (content or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start != -1 and end > start:
            return json.loads(text[start : end + 1])
        raise


def get_sway_output_size() -> tuple[int, int]:
    return platform_input.get_screen_size()


def capture_screen_jpeg(scale: float = 0.75, quality: int = 80) -> tuple[str, int, int, int, int]:
    """Capture live screen (Windows 11 ImageGrab or Sway grim) directly to resized JPEG in memory."""
    orig_w, orig_h = platform_input.get_screen_size()
    if platform_input.IS_WINDOWS:
        from PIL import ImageGrab
        img = ImageGrab.grab(all_screens=False).convert("RGB")
        orig_w, orig_h = img.size
        target_w, target_h = max(1, int(orig_w * scale)), max(1, int(orig_h * scale))
        if scale != 1.0:
            img = img.resize((target_w, target_h), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=quality)
        return base64.b64encode(buf.getvalue()).decode("ascii"), img.width, img.height, orig_w, orig_h
    res = subprocess.run(
        ["grim", "-t", "jpeg", "-q", str(quality), "-s", str(scale), "-"],
        capture_output=True,
    )
    if res.returncode != 0:
        raise RuntimeError(f"grim failed: {res.stderr.decode('utf-8', 'ignore').strip()}")
    jpg = res.stdout
    img_w, img_h = Image.open(io.BytesIO(jpg)).size
    return base64.b64encode(jpg).decode("ascii"), img_w, img_h, orig_w, orig_h


def sway_move_cursor(x: int, y: int) -> None:
    platform_input.move_cursor(x, y)


def sway_click(x: int, y: int, button: str = "button1", count: int = 1) -> None:
    platform_input.click(x, y, button=button, count=count)


def sway_drag(x1: int, y1: int, x2: int, y2: int, steps: int = 24) -> None:
    platform_input.drag(x1, y1, x2, y2, steps=steps)


def sway_focus_app(app_query: str) -> bool:
    return platform_input.focus_app(app_query)


def append_history_log(entry: dict[str, Any]) -> None:
    try:
        HISTORY_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with HISTORY_LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def load_recent_history(limit: int = 6) -> list[dict[str, Any]]:
    if not HISTORY_LOG_PATH.exists():
        return []
    try:
        lines = HISTORY_LOG_PATH.read_text(encoding="utf-8").splitlines()
        out = []
        for raw in lines[-limit:]:
            try:
                out.append(json.loads(raw))
            except Exception:
                pass
        return list(reversed(out))
    except Exception:
        return []


LANG_CODE_MAP = {
    "te-IN": "TE",
    "hi-IN": "HI",
    "ta-IN": "TA",
    "en-IN": "EN",
}

_TTS_LOCK = threading.Lock()
_ACTIVE_FFPLAY: subprocess.Popen | None = None


def detect_script_lang(text: str, fallback: str = "Auto") -> str:
    """Detect Indian script inside text so Bulbul always picks the matching native voice."""
    for ch in text:
        cp = ord(ch)
        if 0x0C00 <= cp <= 0x0C7F:
            return "TE"
        if 0x0900 <= cp <= 0x097F:
            return "HI"
        if 0x0B80 <= cp <= 0x0BFF:
            return "TA"
    return fallback


def stop_speaking() -> None:
    global _ACTIVE_FFPLAY
    with _TTS_LOCK:
        if _ACTIVE_FFPLAY is not None:
            try:
                _ACTIVE_FFPLAY.terminate()
            except Exception:
                pass
            _ACTIVE_FFPLAY = None


def speak_async(
    text: str,
    lang: str = "Auto",
    on_start: Callable[[], None] | None = None,
    on_end: Callable[[], None] | None = None,
) -> None:
    """Speak short status text via Sarvam bulbul:v4-flash + ffplay (stops prior reply first)."""
    if not text.strip():
        return
    api_key = os.environ.get("SARVAM_API_KEY")
    if not api_key:
        return
    resolved_lang = detect_script_lang(text, lang)
    _, tts_code, speaker, _ = LANG_SPEAKERS.get(resolved_lang, LANG_SPEAKERS["Auto"])

    clean_text = text.strip()
    if len(clean_text) > 450:
        cut = clean_text.rfind(".", 0, 450)
        clean_text = clean_text[: cut + 1] if cut > 120 else clean_text[:450]

    stop_speaking()

    def _run() -> None:
        global _ACTIVE_FFPLAY
        tmp_path = None
        if on_start:
            on_start()
        try:
            client = SarvamAI(api_subscription_key=api_key)
            resp = client.text_to_speech.convert(
                text=clean_text,
                language_code=tts_code,
                speaker=speaker,
                model="bulbul:v4-flash",
                output_audio_codec="mp3",
            )
            audios = getattr(resp, "audios", None) or []
            if not audios:
                return
            audio_bytes = base64.b64decode(audios[0])
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tf:
                tmp_path = Path(tf.name)
                tf.write(audio_bytes)
            proc = subprocess.Popen(
                ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(tmp_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            with _TTS_LOCK:
                _ACTIVE_FFPLAY = proc
            proc.wait(timeout=35)
        except Exception:
            pass
        finally:
            with _TTS_LOCK:
                if _ACTIVE_FFPLAY is not None and _ACTIVE_FFPLAY.poll() is not None:
                    _ACTIVE_FFPLAY = None
            if tmp_path is not None:
                tmp_path.unlink(missing_ok=True)
            if on_end:
                on_end()

    threading.Thread(target=_run, daemon=True).start()


class NativeVoiceRecorder:
    """Stream raw 16kHz S16_LE mic PCM via arecord with VAD auto-stop & saaras:v4 keyterms."""

    SAMPLE_RATE = 16000
    CHUNK_FRAMES = 800  # 50ms per chunk
    CHUNK_BYTES = CHUNK_FRAMES * 2

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._stop_event = threading.Event()
        self._pcm_buf = bytearray()
        self.last_detected_lang: str = ""

    @staticmethod
    def _rms(chunk: bytes) -> float:
        samples = array.array("h")
        samples.frombytes(chunk[: len(chunk) - (len(chunk) % 2)])
        if not samples:
            return 0.0
        return math.sqrt(sum(s * s for s in samples) / len(samples))

    @staticmethod
    def _wrap_wav(pcm: bytes, sample_rate: int = 16000) -> bytes:
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm)
        return buf.getvalue()

    def stop(self) -> None:
        self._stop_event.set()

    def listen_until_silence(
        self,
        lang: str = "Auto",
        *,
        speech_threshold: float = 420.0,
        silence_seconds: float = 2.6,
        max_seconds: float = 30.0,
        idle_seconds: float = 20.0,
        on_state: Callable[[str], None] | None = None,
        on_level: Callable[[float], None] | None = None,
    ) -> tuple[str, int]:
        """Stream live raw S16_LE mic audio, auto-stop on silence, transcribe via saaras:v4."""
        self._stop_event.clear()
        self._pcm_buf = bytearray()
        proc = subprocess.Popen(
            ["arecord", "-q", "-t", "raw", "-f", "S16_LE", "-r", str(self.SAMPLE_RATE), "-c", "1"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self._proc = proc
        heard_speech = False
        loud_streak = 0
        silence_chunks = 0
        max_silence_chunks = max(1, int(silence_seconds / 0.05))
        max_idle_chunks = max(1, int(idle_seconds / 0.05))
        max_total_chunks = max(1, int(max_seconds / 0.05))
        speech_chunks = 0
        noise_samples: list[float] = []
        dyn_threshold = speech_threshold

        try:
            assert proc.stdout is not None
            for i in range(max_idle_chunks + max_total_chunks):
                if self._stop_event.is_set():
                    break
                chunk = proc.stdout.read(self.CHUNK_BYTES)
                if not chunk:
                    break
                level = self._rms(chunk)
                if on_level:
                    on_level(min(1.0, level / 4500.0))

                if i < 6:
                    self._pcm_buf.extend(chunk)
                    noise_samples.append(level)
                    if i == 5:
                        floor = sum(noise_samples) / len(noise_samples)
                        # Cap threshold so loud laptop fan/mic hiss doesn't block speech detection
                        dyn_threshold = min(2200.0, max(speech_threshold, floor * 1.45 + 200.0))
                        print(f"[VaakPilot MIC] floor={floor:.0f} thresh={dyn_threshold:.0f}", flush=True)
                    continue

                if level >= dyn_threshold:
                    loud_streak += 1
                    if loud_streak >= 2:
                        if not heard_speech and on_state:
                            on_state(f"Hearing you... ({silence_seconds:.1f}s pause sends, or click orb)")
                        heard_speech = True
                        silence_chunks = 0
                else:
                    loud_streak = 0
                    if heard_speech:
                        silence_chunks += 1
                        if silence_chunks >= max_silence_chunks:
                            break

                if heard_speech:
                    self._pcm_buf.extend(chunk)
                    speech_chunks += 1
                    if speech_chunks >= max_total_chunks:
                        break
                elif i >= max_idle_chunks:
                    break
                else:
                    # Keep tiny rolling pre-roll so first syllable isn't clipped
                    self._pcm_buf.extend(chunk)
                    if len(self._pcm_buf) > self.CHUNK_BYTES * 12:
                        del self._pcm_buf[: len(self._pcm_buf) - self.CHUNK_BYTES * 12]
        finally:
            self._proc = None
            if on_level:
                on_level(0.0)
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                proc.kill()

        peak_info = f"bytes={len(self._pcm_buf)} heard={heard_speech}"
        print(f"[VaakPilot MIC] stopped ({peak_info})", flush=True)
        if len(self._pcm_buf) < 3200:
            raise RuntimeError("Recording too short — speak for 1–2s.")
        if not heard_speech:
            return "", 0

        if on_state:
            on_state("Transcribing with saaras:v4...")

        wav_bytes = self._wrap_wav(bytes(self._pcm_buf), self.SAMPLE_RATE)
        stt_code, _, _, _ = LANG_SPEAKERS.get(lang, LANG_SPEAKERS["Auto"])
        load_env()
        client = SarvamAI(api_subscription_key=os.environ["SARVAM_API_KEY"])
        t0 = time.perf_counter()
        resp = client.speech_to_text.transcribe(
            file=("command.wav", wav_bytes, "audio/wav"),
            model="saaras:v4",
            mode="codemix",
            language_code=stt_code,
            input_audio_codec="wav",
            keyterms=DEFAULT_KEYTERMS,
        )
        ms = round((time.perf_counter() - t0) * 1000)
        detected = getattr(resp, "language_code", None)
        self.last_detected_lang = LANG_CODE_MAP.get(str(detected), "")
        return (getattr(resp, "transcript", "") or "").strip(), ms


class VaakAgent:
    """High-fidelity multi-step native Sway desktop agent powered by 5 Sarvam AI models."""

    def __init__(
        self,
        model: str | None = None,
        lang: str | None = None,
        speak: bool | None = None,
        use_memory: bool | None = None,
        cfg: dict[str, Any] | None = None,
        vinput: VirtualInput | None = None,
    ) -> None:
        self.cfg = dict(cfg) if cfg is not None else load_settings()
        if model is not None:
            self.cfg["model"] = model
        if lang is not None:
            self.cfg["lang"] = lang
        if speak is not None:
            self.cfg["speak"] = speak
        if use_memory is not None:
            self.cfg["use_memory"] = use_memory

        self.provider = str(self.cfg.get("provider", "sarvam"))
        self.model = str(self.cfg.get("model") or "glm5.3-flash")
        self.lang = str(self.cfg.get("lang") or "Auto")
        self.speak = bool(self.cfg.get("speak", True))
        self.use_memory = bool(self.cfg.get("use_memory", True))
        self.sarvam_key = get_active_sarvam_key(self.cfg)
        if self.sarvam_key:
            os.environ["SARVAM_API_KEY"] = self.sarvam_key
        self.memory = SemanticMemory(api_key=self.sarvam_key) if (self.use_memory and self.sarvam_key) else None
        self.enabled_agents = get_enabled_agents(self.cfg)
        self.mcp = MCPManager(get_enabled_mcp_servers(self.cfg))
        self._owns_vinput = vinput is None
        self.vinput = vinput if vinput is not None else VirtualInput()
        self.cancel_event = threading.Event()

    def stop(self) -> None:
        self.cancel_event.set()

    def close(self) -> None:
        if self._owns_vinput:
            self.vinput.close()

    @staticmethod
    def _action_fingerprint(plan: dict) -> tuple:
        act = str(plan.get("action", "")).lower()
        rx = round(float(plan["x"]) / 24) if isinstance(plan.get("x"), (int, float)) else None
        ry = round(float(plan["y"]) / 24) if isinstance(plan.get("y"), (int, float)) else None
        txt = str(plan.get("text") or "").strip().lower()[:40]
        return (act, rx, ry, txt)

    def plan_step(
        self,
        goal: str,
        history: list[str],
        memory_hint: str,
        mcp_tools_summary: list[str],
        b64: str,
        img_w: int,
        img_h: int,
    ) -> tuple[dict, float, int]:
        _, _, _, lang_hint = LANG_SPEAKERS.get(self.lang, LANG_SPEAKERS["Auto"])
        hist_text = "\n".join(history) if history else "(none yet — this is step 1)"
        hint_block = f"\nRelevant past workflow (from memory):\n{memory_hint}\n" if memory_hint else ""
        agents_block = ""
        if self.enabled_agents:
            agents_block = "\nEnabled external CLI agents (use action='delegate'):\n" + "\n".join(
                f"- {a['id']}: {a.get('name', a['id'])}" for a in self.enabled_agents
            ) + "\n"
        mcp_block = ""
        if mcp_tools_summary:
            mcp_block = "\nConnected MCP tools (use action='mcp_tool'):\n" + "\n".join(mcp_tools_summary[:25]) + "\n"
        user_text = (
            f"User goal: {goal}\n"
            f"Image size: {img_w}x{img_h}\n"
            f"{hint_block}{agents_block}{mcp_block}"
            f"Actions already taken:\n{hist_text}\n"
            "Return the single NEXT action JSON to advance toward the goal."
        )
        t0 = time.perf_counter()
        plan = plan_with_provider(
            self.cfg,
            SYSTEM_PROMPT + f"\nReply language rule: {lang_hint}",
            user_text,
            b64,
            max_tokens=1600,
            temperature=0.0,
        )
        risk_p = score_risk(
            self.cfg,
            {
                "goal": goal,
                "action": plan.get("action"),
                "target": plan.get("target"),
                "text": plan.get("text"),
            },
        )
        total_ms = round((time.perf_counter() - t0) * 1000)
        return plan, risk_p, total_ms

    def execute_action(self, plan: dict, img_w: int, img_h: int, orig_w: int, orig_h: int) -> str:
        action = str(plan.get("action", "")).lower()
        text = plan.get("text")
        rx, ry = plan.get("x"), plan.get("y")
        px = int(max(0, min(img_w, rx)) / img_w * orig_w) if isinstance(rx, (int, float)) else None
        py = int(max(0, min(img_h, ry)) / img_h * orig_h) if isinstance(ry, (int, float)) else None

        if action == "click" and px is not None and py is not None:
            sway_click(px, py, "button1", 1)
            return f"clicked '{plan.get('target')}' at ({px}, {py})"
        if action == "double_click" and px is not None and py is not None:
            sway_click(px, py, "button1", 2)
            return f"double-clicked '{plan.get('target')}' at ({px}, {py})"
        if action == "right_click" and px is not None and py is not None:
            sway_click(px, py, "button3", 1)
            return f"right-clicked '{plan.get('target')}' at ({px}, {py})"
        if action == "drag" and px is not None and py is not None:
            tx_raw, ty_raw = plan.get("to_x"), plan.get("to_y")
            if isinstance(tx_raw, (int, float)) and isinstance(ty_raw, (int, float)):
                tx = int(max(0, min(img_w, tx_raw)) / img_w * orig_w)
                ty = int(max(0, min(img_h, ty_raw)) / img_h * orig_h)
                sway_drag(px, py, tx, ty)
                return f"dragged from ({px}, {py}) to ({tx}, {ty})"
        if action == "focus" and text:
            ok = sway_focus_app(str(text))
            time.sleep(0.25)
            return f"focused {str(text)!r}" if ok else f"no open window matched {str(text)!r}"
        if action == "type" and text:
            self.vinput.type_text(
                str(text),
                press_enter=bool(plan.get("press_enter", False)),
                terminal_paste=bool(plan.get("terminal_paste", False)),
            )
            return f"typed {str(text)!r}" + (" + Enter" if plan.get("press_enter") else "")
        if action == "hotkey" and text:
            self.vinput.press_hotkey(str(text))
            return f"pressed hotkey {str(text)!r}"
        if action == "launch" and text:
            cmd = str(text)
            platform_input.launch_app(cmd)
            time.sleep(1.3)
            return f"launched {cmd!r}"
        if action == "scroll":
            # Move cursor near center of target area (if given) so the right window receives scroll
            if px is not None and py is not None:
                sway_move_cursor(px, py)
                time.sleep(0.06)
            direction = str(text or "down").lower()
            self.vinput.scroll(6 if direction == "up" else -6)
            return f"scrolled {direction}"
        if action == "wait":
            time.sleep(1.4)
            return "waited 1.4s"
        if action == "delegate" and text:
            agent_id = str(plan.get("target") or "").strip().lower()
            chosen = next((a for a in self.enabled_agents if a.get("id", "").lower() == agent_id), None)
            if chosen is None and self.enabled_agents:
                chosen = self.enabled_agents[0]
            if chosen is None:
                return "no external CLI agents enabled in Setup Wizard"
            cmd_str = str(chosen["cmd_template"]).replace("{prompt}", shlex.quote(str(text)))
            # Launch external coding/task agent inside a visible terminal so the user sees live progress
            subprocess.Popen(
                ["foot", "-e", "bash", "-lc", f"{cmd_str}; echo ''; read -rp 'Press Enter to close...'"],
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            time.sleep(1.0)
            return f"delegated to {chosen.get('name', chosen['id'])}: {str(text)[:80]}"
        if action == "mcp_tool":
            tname = str(plan.get("target") or "").strip()
            args: dict[str, Any] = {}
            if text:
                try:
                    parsed = json.loads(str(text)) if isinstance(text, str) else text
                    if isinstance(parsed, dict):
                        args = parsed
                except Exception:
                    args = {}
            out = self.mcp.call(tname, args)
            return f"mcp {tname} -> {out[:160]}"
        return f"no-op ({action})"

    def run_task(
        self,
        goal: str,
        *,
        live: bool = True,
        max_steps: int = 0,
        on_status: Callable[[str], None] = print,
        on_step_meta: Callable[[dict[str, Any]], None] | None = None,
        on_target: Callable[[int, int, str, float], None] | None = None,
        on_speaking: Callable[[bool], None] | None = None,
        before_capture: Callable[[], None] | None = None,
        after_capture: Callable[[], None] | None = None,
        before_action: Callable[[], None] | None = None,
        after_action: Callable[[], None] | None = None,
        confirm_risk: Callable[[dict, float], bool] | None = None,
    ) -> None:
        self.cancel_event.clear()
        history: list[str] = []
        recent_fps: list[tuple] = []
        t_task = time.perf_counter()
        final_status = "incomplete"

        def emit(msg: str) -> None:
            print(f"[VaakPilot] {msg}", flush=True)
            on_status(msg)

        def speak_cb(msg: str) -> None:
            if self.speak:
                speak_async(
                    msg,
                    self.lang,
                    on_start=(lambda: on_speaking(True)) if on_speaking else None,
                    on_end=(lambda: on_speaking(False)) if on_speaking else None,
                )

        # Optional EmbeddingGemma 2 semantic memory recall (strict threshold prevents unrelated-task loops)
        memory_hint = ""
        if self.use_memory and self.memory is not None and self.memory.items:
            hits = self.memory.recall(goal, top_k=1, min_score=0.84)
            if hits:
                h = hits[0]
                memory_hint = f"Previously solved '{h['goal']}' (sim {h['score']}): " + " -> ".join(h["steps"][:4])
                emit(f"Memory recalled similar workflow (sim {h['score']:.2f})")

        mcp_tools_summary = self.mcp.start_all()
        if mcp_tools_summary:
            emit(f"Connected {len(mcp_tools_summary)} MCP tool(s)")

        auto_budget = max_steps <= 0
        budget = estimate_step_budget(goal) if auto_budget else max_steps
        hard_cap = 45 if auto_budget else max_steps
        label_prefix = "Auto" if auto_budget else str(max_steps)
        if auto_budget:
            emit(f"Step budget: auto ({budget} steps for this prompt, expands if still progressing)")

        step = 0
        try:
            while step < budget:
                step += 1
                label_max = f"{budget}" + ("*" if auto_budget else "")
                if self.cancel_event.is_set():
                    final_status = "stopped"
                    emit("Stopped.")
                    return

                emit(f"Step {step}/{label_max}: observing screen...")
                if before_capture:
                    before_capture()
                    time.sleep(0.06)
                b64, img_w, img_h, orig_w, orig_h = capture_screen_jpeg()
                if after_capture:
                    after_capture()

                if self.cancel_event.is_set():
                    final_status = "stopped"
                    emit("Stopped.")
                    return

                emit(f"Step {step}/{label_max}: thinking ({self.provider}:{self.model})...")
                plan, risk_p, ms = self.plan_step(goal, history, memory_hint, mcp_tools_summary, b64, img_w, img_h)
                action = str(plan.get("action", "")).lower()
                reason = str(plan.get("reason") or plan.get("target") or action)

                rx, ry = plan.get("x"), plan.get("y")
                px = int(max(0, min(img_w, rx)) / img_w * orig_w) if isinstance(rx, (int, float)) else None
                py = int(max(0, min(img_h, ry)) / img_h * orig_h) if isinstance(ry, (int, float)) else None

                if on_step_meta:
                    on_step_meta(
                        {
                            "step": step,
                            "max_steps": max_steps,
                            "action": action,
                            "target": plan.get("target"),
                            "risk_p": risk_p,
                            "ms": ms,
                            "px": px,
                            "py": py,
                            "reason": reason,
                        }
                    )

                if action == "done":
                    final_status = "done"
                    emit(f"Done ({ms}ms): {reason}")
                    speak_cb(reason)
                    if self.use_memory and self.memory is not None and history:
                        threading.Thread(
                            target=self.memory.remember,
                            args=(goal, history),
                            daemon=True,
                        ).start()
                    return

                if action == "ask_user":
                    final_status = "ask_user"
                    emit(f"Need you: {reason}")
                    speak_cb(reason)
                    return

                # Flash click-through targeting reticle directly on the real desktop
                if on_target and px is not None and py is not None and action in ("click", "double_click", "right_click"):
                    on_target(px, py, f"{action.upper()} · {str(plan.get('target') or '')}", risk_p)
                    time.sleep(0.32 if not live else 0.22)

                if not live:
                    final_status = "dry_run"
                    if px is not None and py is not None:
                        sway_move_cursor(px, py)
                    emit(f"DRY RUN ({ms}ms, clef {risk_p:.2f}): {action.upper()} {plan.get('target')} — {reason}")
                    speak_cb(reason)
                    return

                if risk_p >= 0.5:
                    emit(f"Risky action (clef {risk_p:.2f}): {plan.get('target')} — {reason}")
                    speak_cb(f"Careful. {reason}")
                    if confirm_risk is not None and not confirm_risk(plan, risk_p):
                        final_status = "cancelled"
                        emit("Cancelled risky action.")
                        return

                if self.cancel_event.is_set():
                    final_status = "stopped"
                    emit("Stopped.")
                    return

                # Loop / stall detection
                fp = self._action_fingerprint(plan)
                repeated = fp in recent_fps[-2:]
                recent_fps.append(fp)

                emit(f"Step {step}/{label_max} ({ms}ms, clef {risk_p:.2f}): {reason}")
                if before_action:
                    before_action()
                    time.sleep(0.18)
                summary = self.execute_action(plan, img_w, img_h, orig_w, orig_h)
                if after_action:
                    after_action()

                if repeated:
                    history.append(
                        f"Step {step}: REPEATED {summary} — WARNING: screen may not have changed; try a different target, hotkey, or scroll!"
                    )
                else:
                    history.append(f"Step {step}: {summary} ({reason})")

                time.sleep(0.55 if action in ("launch", "click", "double_click") else 0.25)

                # If running in Auto mode and still making non-repeated progress at budget edge, extend!
                if auto_budget and step >= budget and budget < hard_cap and not repeated:
                    budget = min(hard_cap, budget + 8)
                    emit(f"Still progressing — auto-extended step budget to {budget}.")

            final_status = "max_steps"
            emit(f"Reached step limit ({label_prefix} → {budget}).")
        finally:
            self.mcp.close_all()
            total_s = round(time.perf_counter() - t_task, 2)
            append_history_log(
                {
                    "goal": goal,
                    "status": final_status,
                    "steps": len(history),
                    "provider": self.provider,
                    "model": self.model,
                    "lang": self.lang,
                    "live": live,
                    "duration_s": total_s,
                    "ts": int(time.time()),
                }
            )
            self.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="VaakPilot high-fidelity native Sway agent")
    parser.add_argument("goal", help="Full task in English, Telugu, Tenglish, Hindi, Tamil, etc.")
    parser.add_argument("--dry", action="store_true", help="Dry-run preview without clicking or typing")
    parser.add_argument("--steps", type=int, default=0, help="Max steps (0 = auto-adjust from prompt)")
    parser.add_argument("--model", default=None, help="Override configured model ID")
    parser.add_argument("--lang", default=None, choices=list(LANG_SPEAKERS.keys()))
    parser.add_argument("--no-speak", action="store_true", help="Disable spoken replies")
    parser.add_argument("--no-memory", action="store_true", help="Disable EmbeddingGemma 2 memory recall")
    args = parser.parse_args()

    agent = VaakAgent(
        model=args.model,
        lang=args.lang,
        speak=False if args.no_speak else None,
        use_memory=False if args.no_memory else None,
    )

    def confirm_cli(plan: dict, risk_p: float) -> bool:
        ans = input(f"[CLEF p={risk_p:.2f}] Allow {plan.get('action')} -> {plan.get('target')}? [y/N]: ")
        return ans.strip().lower() in ("y", "yes")

    agent.run_task(args.goal, live=not args.dry, max_steps=args.steps, confirm_risk=confirm_cli)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

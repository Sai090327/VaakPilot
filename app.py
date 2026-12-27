#!/usr/bin/env python3
"""VaakPilot Studio — functional looks-like prototype backend (zero extra dependencies).

Connects four real Sarvam AI models behind a single local web server:
- glm5.3-flash / gemma4 : screen + command -> structured action JSON
- clef                  : calibrated destructive-risk probability (Decisions API)
- saaras:v4             : voice command speech-to-text (codemix for Indian languages)
- bulbul:v4-flash       : spoken status / safety confirmation feedback (TTS)
"""

from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import time
import urllib.parse
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image
from sarvamai import SarvamAI

PROJECT_DIR = Path(__file__).resolve().parent
WEB_DIR = PROJECT_DIR / "web"

SYSTEM_PROMPT = """You are VaakPilot, a precision desktop UI action planner.
You understand commands in English, Telugu, Tenglish, Hindi, Hinglish, Tamil, Tanglish, and other Indian languages.
Given a screenshot of a desktop UI and a user command, return ONLY a single JSON object describing the exact NEXT action to take.

Coordinate system:
- Return pixel coordinates (x, y) in the EXACT dimensions of the attached image (provided as "Image size: WxH").
- x=0 is the left edge, x=W is the right edge.
- y=0 is the top edge, y=H is the bottom edge.
- Aim at the exact visual center of the UI element to interact with.

Required JSON schema:
{
  "action": "click" | "type" | "hotkey" | "done" | "ask_user",
  "target": "short human-friendly label of the UI element",
  "x": integer pixel x in [0, W] (null if not applicable),
  "y": integer pixel y in [0, H] (null if not applicable),
  "text": string to type or hotkey like "ctrl+l" (null if not applicable),
  "reason": "one short natural sentence explaining what you are about to do (in the requested reply language)"
}"""

LANG_CONFIG = {
    "Auto": {
        "hint": "Reply in the same language style as the user (e.g. Tenglish if user wrote Tenglish, Hinglish for Hinglish, English for English).",
        "stt_code": "unknown",
        "tts_code": "en-IN",
        "speaker": "roopa_en_conversational",
    },
    "TE": {
        "hint": "Write reason in short natural Tenglish (Telugu in English letters).",
        "stt_code": "te-IN",
        "tts_code": "te-IN",
        "speaker": "kavitha_te_conversation",
    },
    "HI": {
        "hint": "Write reason in short natural Hinglish (Hindi in English letters).",
        "stt_code": "hi-IN",
        "tts_code": "hi-IN",
        "speaker": "sanchita_hi_assistant",
    },
    "TA": {
        "hint": "Write reason in short natural Tanglish (Tamil in English letters).",
        "stt_code": "ta-IN",
        "tts_code": "ta-IN",
        "speaker": "vijay_ta_narration",
    },
    "EN": {
        "hint": "Write reason in concise, friendly English.",
        "stt_code": "en-IN",
        "tts_code": "en-IN",
        "speaker": "roopa_en_conversational",
    },
}


def load_env(env_path: Path) -> None:
    if "SARVAM_API_KEY" in os.environ or not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def parse_json_object(content: str) -> dict:
    text = (content or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text)


def strip_data_url(data_url: str) -> bytes:
    if "," in data_url and data_url.startswith("data:"):
        data_url = data_url.split(",", 1)[1]
    return base64.b64decode(data_url)


def capture_wayland_screen() -> tuple[bytes, int, int, str]:
    tmp = PROJECT_DIR / "output" / "_live_capture.png"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    res = subprocess.run(["grim", str(tmp)], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"grim failed: {res.stderr.strip()}")
    img = Image.open(tmp).convert("RGB")
    orig_w, orig_h = img.size
    # Build preview data URL + resized planner JPEG
    buf_full = io.BytesIO()
    img.save(buf_full, format="JPEG", quality=82)
    preview_b64 = "data:image/jpeg;base64," + base64.b64encode(buf_full.getvalue()).decode("ascii")
    tmp.unlink(missing_ok=True)

    work = img
    if work.width > 1280:
        scale = 1280 / work.width
        work = work.resize((1280, int(work.height * scale)), Image.Resampling.LANCZOS)
    buf_plan = io.BytesIO()
    work.save(buf_plan, format="JPEG", quality=85)
    return buf_plan.getvalue(), work.width, work.height, json.dumps({"preview": preview_b64, "orig_w": orig_w, "orig_h": orig_h})


def get_client() -> SarvamAI:
    api_key = os.environ.get("SARVAM_API_KEY")
    if not api_key:
        raise RuntimeError("SARVAM_API_KEY is missing in environment or .env")
    return SarvamAI(api_subscription_key=api_key)


class VaakPilotHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        print(f"[VaakPilot] {self.address_string()} - {format % args}")

    def _send_json(self, status: int, payload: dict) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length", "0"))
        return self.rfile.read(length) if length > 0 else b""

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            html_path = WEB_DIR / "index.html"
            raw = html_path.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)
            return
        if parsed.path == "/api/health":
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "has_api_key": bool(os.environ.get("SARVAM_API_KEY")),
                    "models": ["glm5.3-flash", "gemma4", "clef", "saaras:v4", "bulbul:v4-flash"],
                },
            )
            return
        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        try:
            if parsed.path == "/api/plan":
                self._handle_plan()
            elif parsed.path == "/api/stt":
                self._handle_stt(urllib.parse.parse_qs(parsed.query))
            elif parsed.path == "/api/tts":
                self._handle_tts()
            else:
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
        except Exception as exc:
            self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    def _handle_plan(self) -> None:
        body = json.loads(self._read_body().decode("utf-8"))
        command = str(body.get("command", "")).strip()
        if not command:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Command is required."})
            return

        lang_key = str(body.get("lang", "Auto"))
        lang_cfg = LANG_CONFIG.get(lang_key, LANG_CONFIG["Auto"])
        model = str(body.get("model", "glm5.3-flash"))
        if model not in ("glm5.3-flash", "gemma4", "deepseekv4.1-flash-1017"):
            model = "glm5.3-flash"
        mode = str(body.get("mode", "demo"))

        real_preview_info = None
        if mode == "real":
            img_bytes, img_w, img_h, meta_json = capture_wayland_screen()
            real_preview_info = json.loads(meta_json)
            img_b64 = base64.b64encode(img_bytes).decode("ascii")
        else:
            raw_img = strip_data_url(str(body.get("image_b64", "")))
            img = Image.open(io.BytesIO(raw_img)).convert("RGB")
            img_w, img_h = img.size
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=88)
            img_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

        client = get_client()

        # 1. Vision + action planner (glm5.3-flash / gemma4)
        t0 = time.perf_counter()
        kwargs = {
            "model": model,
            "messages": [
                {"role": "system", "content": SYSTEM_PROMPT + f"\nReply language rule: {lang_cfg['hint']}"},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": f"Command: {command}\nImage size: {img_w}x{img_h}"},
                        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{img_b64}"}},
                    ],
                },
            ],
            "response_format": {"type": "json_object"},
            "max_tokens": 800,
            "temperature": 0.0,
        }
        if model == "glm5.3-flash":
            kwargs["reasoning_effort"] = "low"

        plan_resp = client.chat.completions_v2(**kwargs)
        planner_ms = round((time.perf_counter() - t0) * 1000)
        plan = parse_json_object(plan_resp.choices[0].message.content or "")

        # 2. Clef calibrated safety check (Decisions API)
        t1 = time.perf_counter()
        clef_state = {
            "user_command": command,
            "planned_action": plan.get("action"),
            "target": plan.get("target"),
            "reason": plan.get("reason"),
        }
        clef_resp = client.decisions.create(
            model="clef",
            state=clef_state,
            questions={
                "destructive": {
                    "type": "noul",
                    "instructions": "Is this UI action destructive, irreversible, or risky (e.g. deleting files, erasing data, sending money, uninstalling)?",
                }
            },
        )
        clef_ms = round((time.perf_counter() - t1) * 1000)
        risk_p = float(clef_resp.answers["destructive"].noul)

        result = {
            "plan": plan,
            "risk_p": round(risk_p, 4),
            "risk_level": "high" if risk_p >= 0.5 else ("medium" if risk_p >= 0.25 else "low"),
            "image_size": {"w": img_w, "h": img_h},
            "model": model,
            "mode": mode,
            "timings_ms": {
                "planner": planner_ms,
                "clef": clef_ms,
                "total": planner_ms + clef_ms,
            },
            "wiretap": {
                "planner_endpoint": "POST /v2/chat/completions",
                "planner_request": {
                    "model": model,
                    "reasoning_effort": kwargs.get("reasoning_effort", "default"),
                    "command": command,
                    "image": f"data:image/jpeg;base64,... ({img_w}x{img_h}, {len(img_b64)} chars)",
                },
                "planner_response": plan,
                "clef_endpoint": "POST /v2/systemone",
                "clef_request": {"model": "clef", "state": clef_state},
                "clef_response": {"destructive_noul": round(risk_p, 4)},
            },
        }
        if real_preview_info is not None:
            result["real_screen"] = real_preview_info
        self._send_json(HTTPStatus.OK, result)

    def _handle_stt(self, query: dict[str, list[str]]) -> None:
        audio_bytes = self._read_body()
        raw_ct = self.headers.get("Content-Type") or "audio/webm"
        print(f"[VaakPilot STT] received {len(audio_bytes)} bytes, Content-Type={raw_ct}")
        if len(audio_bytes) < 200:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Recording too short ({len(audio_bytes)} bytes). Hold for 1–2s and try again."})
            return

        lang_key = query.get("lang", ["Auto"])[0]
        lang_cfg = LANG_CONFIG.get(lang_key, LANG_CONFIG["Auto"])
        content_type = raw_ct.split(";", 1)[0].strip()
        ext_map = {
            "audio/webm": "webm",
            "video/webm": "webm",
            "audio/ogg": "ogg",
            "audio/wav": "wav",
            "audio/x-wav": "wav",
            "audio/mpeg": "mp3",
            "audio/mp4": "mp4",
        }
        ext = ext_map.get(content_type, "webm")

        # Normalize browser MediaRecorder container (webm/ogg/opus) to clean 16kHz mono WAV via ffmpeg
        upload_bytes = audio_bytes
        upload_name = f"command.{ext}"
        upload_mime = content_type
        upload_codec = ext
        try:
            proc = subprocess.run(
                [
                    "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
                    "-i", "pipe:0",
                    "-ac", "1", "-ar", "16000", "-f", "wav", "pipe:1",
                ],
                input=audio_bytes,
                capture_output=True,
                timeout=15,
            )
            if proc.returncode == 0 and len(proc.stdout) > 100:
                upload_bytes = proc.stdout
                upload_name = "command.wav"
                upload_mime = "audio/wav"
                upload_codec = "wav"
            else:
                print(f"[VaakPilot STT] ffmpeg stderr: {proc.stderr.decode('utf-8', 'ignore').strip()}")
        except Exception as conv_err:
            print(f"[VaakPilot STT] ffmpeg skipped: {conv_err}")

        client = get_client()
        t0 = time.perf_counter()
        try:
            resp = client.speech_to_text.transcribe(
                file=(upload_name, upload_bytes, upload_mime),
                model="saaras:v4",
                mode="codemix",
                language_code=lang_cfg["stt_code"],
                input_audio_codec=upload_codec,
            )
        except Exception as exc:
            print(f"[VaakPilot STT] API error: {type(exc).__name__}: {exc}")
            raise

        latency_ms = round((time.perf_counter() - t0) * 1000)
        transcript = getattr(resp, "transcript", "") or ""
        print(f"[VaakPilot STT] OK ({latency_ms}ms) lang={getattr(resp, 'language_code', None)} text={transcript!r}")
        self._send_json(
            HTTPStatus.OK,
            {
                "transcript": transcript,
                "language_code": getattr(resp, "language_code", None),
                "latency_ms": latency_ms,
                "model": "saaras:v4",
            },
        )

    def _handle_tts(self) -> None:
        body = json.loads(self._read_body().decode("utf-8"))
        text = str(body.get("text", "")).strip()
        if not text:
            self._send_json(HTTPStatus.BAD_REQUEST, {"error": "Text is required."})
            return
        lang_key = str(body.get("lang", "Auto"))
        lang_cfg = LANG_CONFIG.get(lang_key, LANG_CONFIG["Auto"])

        client = get_client()
        t0 = time.perf_counter()
        resp = client.text_to_speech.convert(
            text=text[:450],
            language_code=lang_cfg["tts_code"],
            speaker=lang_cfg["speaker"],
            model="bulbul:v4-flash",
            output_audio_codec="mp3",
        )
        latency_ms = round((time.perf_counter() - t0) * 1000)
        audios = getattr(resp, "audios", None) or []
        if not audios:
            self._send_json(HTTPStatus.BAD_GATEWAY, {"error": "No audio returned by Sarvam TTS."})
            return
        self._send_json(
            HTTPStatus.OK,
            {
                "audio_b64": audios[0],
                "mime": "audio/mpeg",
                "speaker": lang_cfg["speaker"],
                "language_code": lang_cfg["tts_code"],
                "latency_ms": latency_ms,
                "model": "bulbul:v4-flash",
            },
        )


def main() -> int:
    load_env(PROJECT_DIR / ".env")
    port = int(os.environ.get("VAAKPILOT_PORT", "8765"))
    host = "127.0.0.1"
    server = ThreadingHTTPServer((host, port), VaakPilotHandler)
    print(f"VaakPilot Studio running at http://{host}:{port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

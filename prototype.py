#!/usr/bin/env python3
"""VaakPilot — Low-fidelity working prototype matching WIREFRAME.md.

Self-contained demo (never captures your real screen):
- Sends the mock desktop canvas + command to Sarvam `glm5.3-flash` for action planning.
- Sends the planned action to Sarvam `clef` (Decisions API) to score destructive risk.
- Shows a confirmation modal before simulating high-risk actions (e.g. Delete All).
- Keeps Voice (`saaras:v4` + `bulbul:v4-flash`) as a clearly marked next-step stub.
"""

from __future__ import annotations

import base64
import io
import json
import os
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont

from PIL import Image, ImageDraw, ImageFont, ImageTk
from sarvamai import SarvamAI

CANVAS_W = 840
CANVAS_H = 540

BG_DARK = "#0f131c"
PANEL_BG = "#161c29"
CARD_BG = "#1e2638"
BORDER = "#2d3852"
ACCENT = "#ff6b2c"
ACCENT_SOFT = "#ff985c"
TEXT_MAIN = "#eef2f8"
TEXT_MUTED = "#9aa8c0"
SUCCESS = "#38d39f"
DANGER = "#ff5d6c"

SYSTEM_PROMPT = """You are VaakPilot, a desktop UI action planner.
You understand commands in English, Hindi, Telugu, Tenglish, Tamil, and other Indian languages.
Given a screenshot of a desktop UI and a user command, return ONLY a single JSON object describing the exact NEXT action to take.

Coordinate system:
- Return pixel coordinates (x, y) in the EXACT dimensions of the attached image (provided as "Image size: WxH").
- x=0 is the left edge, x=W is the right edge.
- y=0 is the top edge, y=H is the bottom edge.
- Aim at the exact center of the button, icon, or input box.

Required JSON schema:
{
  "action": "click" | "type" | "done" | "ask_user",
  "target": "short label of the UI element",
  "x": integer pixel x in [0, W] (null if not applicable),
  "y": integer pixel y in [0, H] (null if not applicable),
  "text": string to type (null if not applicable),
  "reason": "one short clear sentence explaining why (in the requested reply language)"
}"""

LANGUAGE_HINTS = {
    "Auto": "Match the user's language (English, Tenglish, Hinglish, Hindi, Telugu, Tamil, etc.).",
    "TE": "Write the reason in natural Tenglish (Telugu written in English letters).",
    "HI": "Write the reason in natural Hinglish (Hindi written in English letters).",
    "TA": "Write the reason in natural Tanglish (Tamil written in English letters).",
    "EN": "Write the reason in simple English.",
}

# Mock desktop elements: (id, label, x1, y1, x2, y2, fill, reply_message)
MOCK_ELEMENTS = [
    ("search", "Search files or apps...", 190, 62, 650, 108, "#232c42", "Search bar focused — ready to type."),
    ("notes", "Notes", 50, 148, 220, 258, "#233044", "Opened Notes — 3 study notes ready."),
    ("messages", "Messages", 250, 148, 420, 258, "#21333b", "Opened Messages — 2 unread chats."),
    ("calc", "Calculator", 450, 148, 620, 258, "#2c2842", "Opened Calculator — 0."),
    ("files", "Files", 650, 148, 790, 258, "#332a24", "Opened Files — ~/Documents."),
    ("save", "Save Work", 50, 300, 250, 368, "#1f3a31", "Work saved successfully!"),
    ("settings", "Settings", 280, 300, 480, 368, "#2a2f3f", "Opened Settings."),
    ("help", "Help", 510, 300, 650, 368, "#2b2f45", "Opened Help & Shortcuts."),
    ("delete", "Delete All", 680, 300, 790, 368, "#472329", "Executed simulated Delete All (after confirmation)."),
]

SAMPLE_COMMANDS = [
    "Notes app meeda click cheyyi",
    "Delete All button dabao",
    "Search bar open cheyyi",
]


def load_env(env_path: Path) -> None:
    if "SARVAM_API_KEY" in os.environ or not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def load_pil_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        f"/usr/share/fonts/liberation-sans-fonts/LiberationSans-{'Bold' if bold else 'Regular'}.ttf",
        f"/usr/share/fonts/truetype/dejavu/DejaVuSans{'-Bold' if bold else ''}.ttf",
        f"/usr/share/fonts/dejavu-sans-fonts/DejaVuSans{'-Bold' if bold else ''}.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def render_mock_desktop(active_id: str | None = None, status_banner: str = "Ready — waiting for command") -> Image.Image:
    """Render a clean, low-fidelity desktop screenshot purely with Pillow."""
    img = Image.new("RGB", (CANVAS_W, CANVAS_H), "#141a26")
    draw = ImageDraw.Draw(img)

    f_bar = load_pil_font(14, bold=True)
    f_title = load_pil_font(18, bold=True)
    f_label = load_pil_font(16, bold=True)
    f_small = load_pil_font(13, bold=False)

    # Top bar
    draw.rectangle((0, 0, CANVAS_W, 38), fill="#0d111a")
    draw.text((16, 10), "Mock Desktop  |  Demo Workspace", font=f_bar, fill="#cfd8e8")
    draw.text((CANVAS_W - 110, 10), "19:40 | IN", font=f_bar, fill="#9aa8c0")

    # Subtle wireframe dot grid
    for gx in range(28, CANVAS_W, 42):
        for gy in range(60, CANVAS_H - 90, 42):
            draw.ellipse((gx - 1, gy - 1, gx + 1, gy + 1), fill="#212a3d")

    # Draw elements
    for elem_id, label, x1, y1, x2, y2, fill, _reply in MOCK_ELEMENTS:
        is_active = elem_id == active_id
        outline = "#38d39f" if is_active else ("#e05865" if elem_id == "delete" else "#465574")
        width = 3 if is_active else 2
        draw.rounded_rectangle((x1, y1, x2, y2), radius=12, fill=fill, outline=outline, width=width)

        if elem_id == "search":
            draw.text((x1 + 18, y1 + 13), label, font=f_label, fill="#a9b6cd")
        elif y2 - y1 > 80:
            cx = (x1 + x2) // 2
            cy = (y1 + y2) // 2 - 12
            draw.rounded_rectangle((cx - 20, cy - 20, cx + 20, cy + 20), radius=9, fill="#0f1522", outline=outline, width=1)
            short = label[:2].upper()
            bbox = draw.textbbox((0, 0), short, font=f_bar)
            draw.text((cx - (bbox[2] - bbox[0]) // 2, cy - (bbox[3] - bbox[1]) // 2 - 1), short, font=f_bar, fill="#eef2f8")
            lb = draw.textbbox((0, 0), label, font=f_label)
            draw.text((cx - (lb[2] - lb[0]) // 2, y2 - 34), label, font=f_label, fill="#eef2f8")
        else:
            lb = draw.textbbox((0, 0), label, font=f_label)
            cx = (x1 + x2) // 2
            cy = (y1 + y2) // 2
            color = "#ffd0d4" if elem_id == "delete" else "#eef2f8"
            draw.text((cx - (lb[2] - lb[0]) // 2, cy - (lb[3] - lb[1]) // 2 - 1), label, font=f_label, fill=color)

    # Bottom status window inside mock desktop
    draw.rounded_rectangle((50, 405, 790, 482), radius=12, fill="#1b2232", outline="#323f59", width=2)
    draw.text((70, 417), "STATUS", font=f_small, fill="#ff985c")
    draw.text((70, 440), status_banner[:72], font=f_title, fill="#eef2f8")

    # Bottom dock bar
    draw.rectangle((0, CANVAS_H - 36, CANVAS_W, CANVAS_H), fill="#0d111a")
    draw.text((16, CANVAS_H - 27), "Safe Mode: VaakPilot sees ONLY this mock desktop — never your real apps.", font=f_small, fill="#8b9ab5")
    return img


def draw_target_overlay(base_img: Image.Image, plan: dict) -> tuple[Image.Image, str | None]:
    canvas = base_img.convert("RGBA")
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)

    raw_x = plan.get("x")
    raw_y = plan.get("y")
    hit_id: str | None = None

    if isinstance(raw_x, (int, float)) and isinstance(raw_y, (int, float)):
        px = int(max(0, min(CANVAS_W, raw_x)))
        py = int(max(0, min(CANVAS_H, raw_y)))
        for elem_id, _label, x1, y1, x2, y2, _fill, _reply in MOCK_ELEMENTS:
            if x1 <= px <= x2 and y1 <= py <= y2:
                hit_id = elem_id
                draw.rounded_rectangle((x1 - 4, y1 - 4, x2 + 4, y2 + 4), radius=14, outline=(255, 107, 44, 235), width=3)
                break

        accent = (255, 107, 44, 245)
        draw.ellipse((px - 32, py - 32, px + 32, py + 32), fill=(255, 107, 44, 65), outline=accent, width=3)
        draw.ellipse((px - 13, py - 13, px + 13, py + 13), outline=(255, 255, 255, 250), width=2)
        draw.ellipse((px - 4, py - 4, px + 4, py + 4), fill=accent)
        draw.line((px - 46, py, px - 18, py), fill=accent, width=3)
        draw.line((px + 18, py, px + 46, py), fill=accent, width=3)
        draw.line((px, py - 46, px, py - 18), fill=accent, width=3)
        draw.line((px, py + 18, px, py + 46), fill=accent, width=3)

        f_badge = load_pil_font(13, bold=True)
        badge = f" {str(plan.get('action', 'click')).upper()} ({px}, {py}) "
        bbox = draw.textbbox((0, 0), badge, font=f_badge)
        bw, bh = bbox[2] - bbox[0] + 12, bbox[3] - bbox[1] + 8
        bx = min(max(8, px - bw // 2), CANVAS_W - bw - 8)
        by = py + 38 if py + 38 + bh < CANVAS_H - 42 else max(42, py - 38 - bh)
        draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=7, fill=(15, 19, 28, 240), outline=accent, width=2)
        draw.text((bx + 6, by + 3), badge, font=f_badge, fill=(255, 255, 255, 255))

    return Image.alpha_composite(canvas, overlay).convert("RGB"), hit_id


def parse_json_response(content: str) -> dict:
    text = (content or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text)


def call_sarvam_pipeline(
    api_key: str,
    model: str,
    img: Image.Image,
    command: str,
    lang_code: str,
) -> tuple[dict, float, float]:
    """Run glm5.3-flash action planner + Clef safety check."""
    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="JPEG", quality=88)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    client = SarvamAI(api_subscription_key=api_key)
    lang_hint = LANGUAGE_HINTS.get(lang_code, LANGUAGE_HINTS["Auto"])

    t0 = time.perf_counter()
    response = client.chat.completions_v2(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT + f"\nReply language rule: {lang_hint}"},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"Command: {command}\nImage size: {img.width}x{img.height}"},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            },
        ],
        reasoning_effort="low",
        response_format={"type": "json_object"},
        max_tokens=800,
        temperature=0.0,
    )
    plan = parse_json_response(response.choices[0].message.content or "")

    # Step 2: Clef Decisions API — calibrated probability that this action is destructive/risky
    decision = client.decisions.create(
        model="clef",
        state={
            "user_command": command,
            "planned_action": plan.get("action"),
            "target": plan.get("target"),
            "reason": plan.get("reason"),
        },
        questions={
            "destructive": {
                "type": "noul",
                "instructions": "Is this UI action destructive, irreversible, or risky (e.g. deleting data, sending money, wiping files)?",
            }
        },
    )
    risk_p = float(decision.answers["destructive"].noul)
    elapsed_s = time.perf_counter() - t0
    return plan, risk_p, elapsed_s


class VaakPilotApp:
    def __init__(self, root: tk.Tk, api_key: str, model: str = "glm5.3-flash") -> None:
        self.root = root
        self.api_key = api_key
        self.model = model
        self.last_plan: dict | None = None
        self.last_risk_p: float = 0.0
        self.last_hit_id: str | None = None
        self.active_id: str | None = None
        self.status_banner = "Ready — type a command or pick a sample"
        self.photo: ImageTk.PhotoImage | None = None
        self.busy = False

        self.root.title("VaakPilot — Low-Fidelity Prototype")
        self.root.configure(bg=BG_DARK)
        self.root.resizable(False, False)
        self.root.bind("<Escape>", lambda _e: self.on_emergency_stop())

        title_f = tkfont.Font(family="Sans", size=16, weight="bold")
        sub_f = tkfont.Font(family="Sans", size=10)
        label_f = tkfont.Font(family="Sans", size=9, weight="bold")
        mono_f = tkfont.Font(family="Monospace", size=9)

        # Header (matches WIREFRAME.md Section 1)
        hdr = tk.Frame(root, bg=BG_DARK, padx=18, pady=10)
        hdr.pack(fill="x")
        tk.Label(hdr, text="VaakPilot", font=title_f, bg=BG_DARK, fg=ACCENT).pack(side="left")
        tk.Label(hdr, text="  |  Voice & Screen Agent", font=sub_f, bg=BG_DARK, fg=TEXT_MUTED).pack(side="left", pady=(3, 0))

        self.state_badge = tk.Label(hdr, text="● Ready", font=label_f, bg=CARD_BG, fg=SUCCESS, padx=10, pady=4)
        self.state_badge.pack(side="right")
        tk.Label(hdr, text="Mode: Dry-Run", font=label_f, bg=CARD_BG, fg=ACCENT_SOFT, padx=10, pady=4).pack(side="right", padx=(0, 8))

        # Main split layout
        body = tk.Frame(root, bg=BG_DARK, padx=18, pady=2)
        body.pack(fill="both", expand=True)

        # Left column: canvas + bottom safety bar
        left_col = tk.Frame(body, bg=BG_DARK)
        left_col.pack(side="left", padx=(0, 14), pady=(0, 12))

        canvas_frame = tk.Frame(left_col, bg=BORDER, padx=2, pady=2)
        canvas_frame.pack()
        self.canvas_label = tk.Label(canvas_frame, bg=BG_DARK)
        self.canvas_label.pack()

        bottom_bar = tk.Frame(left_col, bg=PANEL_BG, pady=8, padx=12, highlightbackground=BORDER, highlightthickness=1)
        bottom_bar.pack(fill="x", pady=(8, 0))
        tk.Button(
            bottom_bar,
            text="■ Emergency Stop (Esc)",
            command=self.on_emergency_stop,
            bg="#3b2026",
            fg="#ffb3ba",
            activebackground="#522931",
            activeforeground="white",
            relief="flat",
            font=label_f,
            padx=10,
            pady=3,
            cursor="hand2",
        ).pack(side="left")
        tk.Label(
            bottom_bar,
            text=f"Models: {self.model} + clef",
            font=label_f,
            bg=PANEL_BG,
            fg=TEXT_MUTED,
        ).pack(side="right")

        # Right column: controls matching WIREFRAME.md Section 1
        right = tk.Frame(body, bg=PANEL_BG, width=360, padx=15, pady=12, highlightbackground=BORDER, highlightthickness=1)
        right.pack(side="left", fill="y", pady=(0, 12))
        right.pack_propagate(False)

        tk.Label(right, text="COMMAND INPUT", font=label_f, bg=PANEL_BG, fg=TEXT_MUTED).pack(anchor="w")
        self.cmd_var = tk.StringVar(value=SAMPLE_COMMANDS[0])
        self.cmd_entry = tk.Entry(
            right,
            textvariable=self.cmd_var,
            bg=CARD_BG,
            fg=TEXT_MAIN,
            insertbackground=ACCENT,
            relief="flat",
            font=("Sans", 11),
            highlightbackground=BORDER,
            highlightthickness=1,
        )
        self.cmd_entry.pack(fill="x", ipady=6, pady=(5, 8))
        self.cmd_entry.bind("<Return>", lambda _e: self.on_plan())

        # Mic stub (honest low-fi placeholder for Checkpoint 3)
        self.mic_btn = tk.Button(
            right,
            text="Hold to Talk (saaras:v4 — coming next)",
            command=self.on_mic_stub,
            bg=CARD_BG,
            fg=TEXT_MUTED,
            activebackground="#27324a",
            activeforeground=TEXT_MAIN,
            relief="flat",
            font=("Sans", 9),
            pady=5,
            cursor="hand2",
        )
        self.mic_btn.pack(fill="x", pady=(0, 6))

        btn_row = tk.Frame(right, bg=PANEL_BG)
        btn_row.pack(fill="x", pady=(0, 10))
        self.plan_btn = tk.Button(
            btn_row,
            text="Plan Action (Sarvam)",
            command=self.on_plan,
            bg=ACCENT,
            fg="white",
            activebackground="#e85b1e",
            activeforeground="white",
            relief="flat",
            font=label_f,
            pady=8,
            cursor="hand2",
        )
        self.plan_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        self.exec_btn = tk.Button(
            btn_row,
            text="Simulate",
            command=self.on_execute_request,
            bg=CARD_BG,
            fg=SUCCESS,
            activebackground="#27324a",
            activeforeground=SUCCESS,
            relief="flat",
            font=label_f,
            pady=8,
            padx=12,
            state="disabled",
            cursor="hand2",
        )
        self.exec_btn.pack(side="left")

        # Language selector (matches WIREFRAME.md)
        tk.Label(right, text="LANGUAGE", font=label_f, bg=PANEL_BG, fg=TEXT_MUTED).pack(anchor="w")
        self.lang_var = tk.StringVar(value="Auto")
        lang_row = tk.Frame(right, bg=PANEL_BG)
        lang_row.pack(fill="x", pady=(3, 8))
        for code in ("Auto", "TE", "HI", "TA", "EN"):
            tk.Radiobutton(
                lang_row,
                text=code,
                value=code,
                variable=self.lang_var,
                bg=PANEL_BG,
                fg=TEXT_MAIN,
                selectcolor=CARD_BG,
                activebackground=PANEL_BG,
                activeforeground=ACCENT_SOFT,
                font=("Sans", 9),
                highlightthickness=0,
            ).pack(side="left", padx=(0, 6))

        # Quick samples
        tk.Label(right, text="QUICK SAMPLES", font=label_f, bg=PANEL_BG, fg=TEXT_MUTED).pack(anchor="w", pady=(2, 3))
        for sample in SAMPLE_COMMANDS:
            tk.Button(
                right,
                text=f">  {sample}",
                command=lambda s=sample: self.run_sample(s),
                bg=CARD_BG,
                fg=TEXT_MAIN,
                activebackground="#2a354f",
                activeforeground=TEXT_MAIN,
                relief="flat",
                anchor="w",
                font=("Sans", 9),
                padx=8,
                pady=4,
                cursor="hand2",
            ).pack(fill="x", pady=2)

        # Status line
        self.status_var = tk.StringVar(value="Idle — type a command or pick a sample.")
        tk.Label(
            right,
            textvariable=self.status_var,
            font=("Sans", 9, "bold"),
            bg=PANEL_BG,
            fg=ACCENT_SOFT,
            wraplength=325,
            justify="left",
        ).pack(anchor="w", pady=(10, 5))

        # JSON output box
        tk.Label(right, text="ACTION PLAN (JSON)", font=label_f, bg=PANEL_BG, fg=TEXT_MUTED).pack(anchor="w")
        self.json_box = tk.Text(
            right,
            height=11,
            bg=BG_DARK,
            fg="#b9f5d8",
            relief="flat",
            font=mono_f,
            padx=8,
            pady=8,
            highlightbackground=BORDER,
            highlightthickness=1,
            wrap="word",
        )
        self.json_box.pack(fill="both", expand=True, pady=(4, 0))
        self.set_json_text('{\n  "state": "idle",\n  "tip": "click Plan Action"\n}')

        self.refresh_canvas(render_mock_desktop(self.active_id, self.status_banner))

    def set_state_badge(self, text: str, color: str) -> None:
        self.state_badge.configure(text=text, fg=color)

    def set_json_text(self, text: str) -> None:
        self.json_box.configure(state="normal")
        self.json_box.delete("1.0", "end")
        self.json_box.insert("1.0", text)
        self.json_box.configure(state="disabled")

    def refresh_canvas(self, img: Image.Image) -> None:
        self.photo = ImageTk.PhotoImage(img)
        self.canvas_label.configure(image=self.photo)

    def on_mic_stub(self) -> None:
        self.status_var.set("Voice (saaras:v4 + bulbul:v4-flash) is planned next — type or use a quick sample for now.")

    def on_emergency_stop(self) -> None:
        self.busy = False
        self.last_plan = None
        self.last_hit_id = None
        self.last_risk_p = 0.0
        self.plan_btn.configure(state="normal")
        self.exec_btn.configure(state="disabled")
        self.set_state_badge("● Ready", SUCCESS)
        self.status_banner = "Stopped / reset (Esc) — nothing executed."
        self.status_var.set("Emergency stop pressed — action cleared.")
        self.refresh_canvas(render_mock_desktop(self.active_id, self.status_banner))

    def run_sample(self, text: str) -> None:
        self.cmd_var.set(text)
        self.on_plan()

    def on_plan(self) -> None:
        if self.busy:
            return
        command = self.cmd_var.get().strip()
        if not command:
            return
        self.busy = True
        self.plan_btn.configure(state="disabled")
        self.exec_btn.configure(state="disabled")
        self.set_state_badge("● Planning...", ACCENT_SOFT)
        self.status_var.set(f"Calling {self.model} + clef safety check...")
        base_img = render_mock_desktop(self.active_id, f"Planning: {command}")
        self.refresh_canvas(base_img)
        lang_code = self.lang_var.get()

        def worker() -> None:
            try:
                plan, risk_p, elapsed_s = call_sarvam_pipeline(self.api_key, self.model, base_img, command, lang_code)
                self.root.after(0, lambda: self._on_plan_ok(base_img, plan, risk_p, elapsed_s))
            except Exception as exc:
                self.root.after(0, lambda err=str(exc): self._on_plan_err(err))

        threading.Thread(target=worker, daemon=True).start()

    def _on_plan_ok(self, base_img: Image.Image, plan: dict, risk_p: float, elapsed_s: float) -> None:
        self.busy = False
        self.last_plan = plan
        self.last_risk_p = risk_p
        overlay_img, hit_id = draw_target_overlay(base_img, plan)
        self.last_hit_id = hit_id
        self.refresh_canvas(overlay_img)

        risk_label = "high" if risk_p >= 0.5 else "low"
        display_json = {
            "action": plan.get("action"),
            "target": plan.get("target"),
            "x": plan.get("x"),
            "y": plan.get("y"),
            "reason": plan.get("reason"),
            "risk_clef": f"{risk_label} (p={risk_p:.2f})",
            "latency_s": round(elapsed_s, 2),
        }
        self.set_json_text(json.dumps(display_json, indent=2, ensure_ascii=False))

        if risk_p >= 0.5:
            self.set_state_badge("● Confirm?", DANGER)
            self.status_var.set(f"Planned in {elapsed_s:.2f}s — clef flagged HIGH RISK (p={risk_p:.2f}).")
        else:
            self.set_state_badge("● Planned", ACCENT_SOFT)
            self.status_var.set(f"Planned in {elapsed_s:.2f}s — safe (p={risk_p:.2f}). Click Simulate to test.")

        self.plan_btn.configure(state="normal")
        if hit_id:
            self.exec_btn.configure(state="normal")

    def _on_plan_err(self, err: str) -> None:
        self.busy = False
        self.set_state_badge("● Error", DANGER)
        self.status_var.set(f"Error: {err[:120]}")
        self.plan_btn.configure(state="normal")

    def on_execute_request(self) -> None:
        if not self.last_hit_id or not self.last_plan:
            return
        if self.last_risk_p >= 0.5:
            self._open_confirm_modal()
        else:
            self._apply_mock_click()

    def _open_confirm_modal(self) -> None:
        """Confirmation modal matching WIREFRAME.md Section 3."""
        modal = tk.Toplevel(self.root)
        modal.title("Confirm Risky Action")
        modal.configure(bg=PANEL_BG, highlightbackground=DANGER, highlightthickness=2)
        modal.transient(self.root)
        modal.grab_set()
        modal.resizable(False, False)

        plan = self.last_plan or {}
        pad = tk.Frame(modal, bg=PANEL_BG, padx=20, pady=16)
        pad.pack(fill="both", expand=True)

        tk.Label(
            pad,
            text="⚠  Confirm Risky Action",
            font=("Sans", 13, "bold"),
            bg=PANEL_BG,
            fg=DANGER,
        ).pack(anchor="w")
        tk.Label(
            pad,
            text=f"Action:  {str(plan.get('action', 'click')).upper()} -> \"{plan.get('target', '')}\" ({plan.get('x')}, {plan.get('y')})",
            font=("Sans", 10, "bold"),
            bg=PANEL_BG,
            fg=TEXT_MAIN,
        ).pack(anchor="w", pady=(10, 4))
        tk.Label(
            pad,
            text=f"Check:   clef flagged as destructive (p = {self.last_risk_p:.2f})",
            font=("Sans", 10),
            bg=PANEL_BG,
            fg=ACCENT_SOFT,
        ).pack(anchor="w", pady=(0, 6))
        tk.Label(
            pad,
            text=f"Reason:  {plan.get('reason', '')}",
            font=("Sans", 9),
            bg=PANEL_BG,
            fg=TEXT_MUTED,
            wraplength=360,
            justify="left",
        ).pack(anchor="w", pady=(0, 14))

        row = tk.Frame(pad, bg=PANEL_BG)
        row.pack(fill="x")

        def cancel() -> None:
            modal.destroy()
            self.status_banner = "Cancelled risky action — nothing changed."
            self.status_var.set("Cancelled by user.")
            self.set_state_badge("● Ready", SUCCESS)
            self.refresh_canvas(render_mock_desktop(self.active_id, self.status_banner))
            self.exec_btn.configure(state="disabled")

        def proceed() -> None:
            modal.destroy()
            self._apply_mock_click()

        tk.Button(row, text="Cancel (Esc)", command=cancel, bg=CARD_BG, fg=TEXT_MAIN, relief="flat", padx=14, pady=6, cursor="hand2").pack(side="left")
        tk.Button(row, text="Proceed (Simulated)", command=proceed, bg=DANGER, fg="white", relief="flat", padx=14, pady=6, cursor="hand2").pack(side="right")
        modal.bind("<Escape>", lambda _e: cancel())

    def _apply_mock_click(self) -> None:
        reply = "Done."
        for elem_id, _label, _x1, _y1, _x2, _y2, _fill, msg in MOCK_ELEMENTS:
            if elem_id == self.last_hit_id:
                reply = msg
                break
        if self.last_hit_id != "delete":
            self.active_id = self.last_hit_id
        self.status_banner = reply
        self.status_var.set(f"Simulated: {reply}")
        self.set_state_badge("● Done", SUCCESS)
        self.refresh_canvas(render_mock_desktop(self.active_id, self.status_banner))
        self.exec_btn.configure(state="disabled")


def main() -> int:
    project_dir = Path(__file__).resolve().parent
    load_env(project_dir / ".env")
    api_key = os.environ.get("SARVAM_API_KEY")
    if not api_key:
        raise SystemExit("Error: SARVAM_API_KEY is missing in environment or .env")

    root = tk.Tk()
    VaakPilotApp(root, api_key=api_key)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

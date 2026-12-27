#!/usr/bin/env python3
"""VaakPilot — Checkpoint 2 dry-run prototype powered by Sarvam glm5.3-flash."""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from sarvamai import SarvamAI

SYSTEM_PROMPT = """You are VaakPilot, a desktop UI action planner.
You understand commands in English, Hindi, Telugu, Tenglish, Tamil, and other Indian languages.
Given a screenshot and a user command, return ONLY a single JSON object describing the exact NEXT desktop action to take.

Coordinate system:
- Return pixel coordinates (x, y) in the EXACT dimensions of the attached image (provided as "Image size: WxH").
- x=0 is the left edge, x=W is the right edge.
- y=0 is the top edge, y=H is the bottom edge.
- Aim at the exact center of the UI element to interact with.

Required JSON schema:
{
  "action": "click" | "double_click" | "type" | "hotkey" | "scroll" | "done" | "ask_user",
  "target": "short label of the UI element",
  "x": integer pixel x in [0, W] (null if not applicable),
  "y": integer pixel y in [0, H] (null if not applicable),
  "text": string to type or hotkey like "ctrl+l" (null if not applicable),
  "reason": "one short clear sentence explaining why (in the user's language or English)"
}"""


def load_env(env_path: Path) -> None:
    if "SARVAM_API_KEY" in os.environ:
        return
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip())


def capture_screen(out_path: Path) -> Path:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(["grim", str(out_path)], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"grim failed: {result.stderr.strip()}")
    return out_path


def encode_image_jpeg_b64(img: Image.Image, max_width: int = 1280) -> tuple[str, int, int]:
    work = img.convert("RGB")
    if work.width > max_width:
        scale = max_width / work.width
        work = work.resize((max_width, int(work.height * scale)), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    work.save(buf, format="JPEG", quality=82)
    return base64.b64encode(buf.getvalue()).decode("ascii"), work.width, work.height


def parse_action_json(content: str) -> dict:
    text = (content or "").strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return json.loads(text)


def load_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/liberation-sans-fonts/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu-sans-fonts/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/noto/NotoSans-Bold.ttf",
    ]
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def draw_overlay(
    screenshot: Image.Image,
    command: str,
    plan: dict,
    model: str,
    elapsed_s: float,
    img_w: int,
    img_h: int,
    out_path: Path,
) -> tuple[Path, int | None, int | None]:
    canvas = screenshot.convert("RGBA")
    overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    w, h = canvas.size

    px_x: int | None = None
    px_y: int | None = None
    raw_x = plan.get("x")
    raw_y = plan.get("y")
    if isinstance(raw_x, (int, float)) and isinstance(raw_y, (int, float)):
        px_x = int(max(0, min(img_w, raw_x)) / img_w * w)
        px_y = int(max(0, min(img_h, raw_y)) / img_h * h)

        # Glowing target rings + crosshair
        accent = (255, 107, 44, 240)
        glow = (255, 107, 44, 70)
        draw.ellipse((px_x - 42, px_y - 42, px_x + 42, px_y + 42), fill=glow, outline=accent, width=4)
        draw.ellipse((px_x - 18, px_y - 18, px_x + 18, px_y + 18), outline=(255, 255, 255, 250), width=3)
        draw.ellipse((px_x - 5, px_y - 5, px_x + 5, px_y + 5), fill=accent)
        draw.line((px_x - 62, px_y, px_x - 24, px_y), fill=accent, width=3)
        draw.line((px_x + 24, px_y, px_x + 62, px_y), fill=accent, width=3)
        draw.line((px_x, px_y - 62, px_x, px_y - 24), fill=accent, width=3)
        draw.line((px_x, px_y + 24, px_x, px_y + 62), fill=accent, width=3)

        badge_font = load_font(18)
        badge_text = f" {plan.get('action', '?').upper()} ({px_x}, {px_y}) "
        bbox = draw.textbbox((0, 0), badge_text, font=badge_font)
        bw, bh = bbox[2] - bbox[0] + 16, bbox[3] - bbox[1] + 10
        bx = min(max(12, px_x - bw // 2), w - bw - 12)
        by = px_y + 50 if px_y + 50 + bh < h - 12 else max(12, px_y - 50 - bh)
        draw.rounded_rectangle((bx, by, bx + bw, by + bh), radius=8, fill=(18, 22, 30, 235), outline=accent, width=2)
        draw.text((bx + 8, by + 4), badge_text, font=badge_font, fill=(255, 255, 255, 255))

    # Bottom HUD banner
    title_font = load_font(22)
    body_font = load_font(18)
    hud_h = 112
    hud_y = h - hud_h - 18
    draw.rounded_rectangle(
        (20, hud_y, w - 20, h - 18),
        radius=14,
        fill=(15, 19, 28, 230),
        outline=(255, 107, 44, 220),
        width=2,
    )
    header = f"VaakPilot  |  DRY RUN  |  {model}  |  {elapsed_s:.2f}s"
    line1 = f"Command: {command}"
    line2 = f"Plan: {str(plan.get('action', '?')).upper()} -> {plan.get('target', '')}  |  {plan.get('reason', '')}"
    draw.text((40, hud_y + 14), header, font=title_font, fill=(255, 152, 92, 255))
    draw.text((40, hud_y + 48), line1[:130], font=body_font, fill=(235, 240, 248, 255))
    draw.text((40, hud_y + 76), line2[:145], font=body_font, fill=(195, 210, 228, 255))

    combined = Image.alpha_composite(canvas, overlay).convert("RGB")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    combined.save(out_path)
    return out_path, px_x, px_y


def show_preview(image_path: Path) -> None:
    import tkinter as tk
    from PIL import ImageTk

    root = tk.Tk()
    root.title("VaakPilot — Dry-Run Action Preview (press Esc or Q to close)")
    img = Image.open(image_path)
    max_w = int(root.winfo_screenwidth() * 0.92)
    max_h = int(root.winfo_screenheight() * 0.88)
    img.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
    photo = ImageTk.PhotoImage(img)
    label = tk.Label(root, image=photo, bg="#0f131c")
    label.pack()
    root.bind("<Escape>", lambda _e: root.destroy())
    root.bind("q", lambda _e: root.destroy())
    root.mainloop()


def plan_action(
    client: SarvamAI, model: str, img: Image.Image, command: str
) -> tuple[dict, float, int, int]:
    b64, img_w, img_h = encode_image_jpeg_b64(img)
    t0 = time.perf_counter()
    response = client.chat.completions_v2(
        model=model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": f"Command: {command}\nImage size: {img_w}x{img_h}"},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
                ],
            },
        ],
        reasoning_effort="low",
        response_format={"type": "json_object"},
        max_tokens=1000,
        temperature=0.0,
    )
    elapsed_s = time.perf_counter() - t0
    raw = response.choices[0].message.content or ""
    plan = parse_action_json(raw)
    return plan, elapsed_s, img_w, img_h


def main() -> int:
    parser = argparse.ArgumentParser(description="VaakPilot dry-run desktop action planner")
    parser.add_argument("command", help="Voice/text command in English or any Indian language")
    parser.add_argument("--model", default="glm5.3-flash", help="Sarvam Token Factory vision model")
    parser.add_argument("--image", type=Path, help="Use an existing screenshot instead of capturing live")
    parser.add_argument("--no-window", action="store_true", help="Do not open the preview popup window")
    args = parser.parse_args()

    project_dir = Path(__file__).resolve().parent
    load_env(project_dir / ".env")
    api_key = os.environ.get("SARVAM_API_KEY")
    if not api_key:
        print("Error: SARVAM_API_KEY is missing. Set it in environment or .env.", file=sys.stderr)
        return 1

    output_dir = project_dir / "output"
    output_dir.mkdir(parents=True, exist_ok=True)

    if args.image:
        shot_path = args.image
        print(f"[1/3] Loading screenshot: {shot_path}")
    else:
        shot_path = output_dir / "last_screen.png"
        print("[1/3] Capturing screen (grim)...")
        capture_screen(shot_path)

    img = Image.open(shot_path)
    print(f"[2/3] Sending {img.width}x{img.height} screen + command to Sarvam ({args.model})...")
    client = SarvamAI(api_subscription_key=api_key)
    plan, elapsed_s, img_w, img_h = plan_action(client, args.model, img, args.command)

    overlay_path, px_x, px_y = draw_overlay(
        img,
        args.command,
        plan,
        args.model,
        elapsed_s,
        img_w,
        img_h,
        output_dir / "last_plan.png",
    )

    result = dict(plan)
    result["pixel_x"] = px_x
    result["pixel_y"] = px_y
    result["latency_s"] = round(elapsed_s, 2)
    result["overlay"] = str(overlay_path)

    print(f"[3/3] Planned action (DRY RUN — nothing clicked):")
    print(json.dumps(result, indent=2, ensure_ascii=False))

    if not args.no_window:
        show_preview(overlay_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

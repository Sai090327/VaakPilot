# VaakPilot

**Talk, it clicks.** A native Indian-language voice-and-screen desktop agent for Linux (**Wayland / Sway**), built for the **Sarvam AI Year-End Hackathon 2026** (*Open Initiative* track).

Inspired by [Freefall](https://github.com/walidboulanouar/freefall) — fresh native implementation from scratch.

> **New here?** Start with the step-by-step **[User Guide (GUIDE.md)](GUIDE.md)** for Linux (Sway) & Windows 11.

## 5-Model Sarvam AI Architecture

| Stage | Sarvam Model | Role |
| --- | --- | --- |
| 1. Voice In | `saaras:v4` | Live mic STT (`codemix`, auto-stop VAD via `arecord`, keyterm boosting for `"Sarvam AI"`, `"VaakPilot"`, etc.) |
| 2. Workflow Memory | `embeddinggemma-2` | Semantic recall & persistence of completed multi-step tasks (`POST /v2/embeddings`) |
| 3. Vision + Planner | `glm5.3-flash` *(or `gemma4`)* | Sees live Sway screen (`grim`) + step history → structured next action JSON with loop recovery |
| 4. Safety Gate | `clef` | Calibrated destructive-risk probability (`POST /v2/systemone`); pauses for inline confirmation when `p >= 0.5` |
| 5. Voice Out | `bulbul:v4-flash` | Natural spoken feedback in English, Telugu, Hindi, and Tamil (`ffplay`) |

## Project Files

- `setup_wizard.py` — Native **first-boot setup wizard** (auto-opens on first run for any user, or via `--setup` / `≡ → Setup Wizard`): configure API provider, local models, CLI agents (`agy`, `codex`, `hermes`, `claude`, `openclaw`, `aider`, `gemini`, custom), MCP servers, and voice/safety preferences.
- `providers.py` — Unified vision/planner/safety adapter supporting **Sarvam AI**, **OpenAI**, **OpenRouter**, **Anthropic**, **Google Gemini**, **Local models** (Ollama / LM Studio / llama.cpp), and **Custom OpenAI-compatible** APIs.
- `mcp_client.py` — Zero-dependency pure-Python **stdio JSON-RPC 2.0 MCP client** (discovers and calls tools from configured MCP servers).
- `settings.py` — Portable config at `~/.config/vaakpilot/config.json` (saved with mode `0600` — never hardcoded or committed) + auto-detection of installed CLI agents.
- `overlay.py` — High-fidelity native **GTK3 + `GtkLayerShell` + Cairo** floating companion (living voice orb, language selector, `LIVE/DRY` toggle, inline `clef` confirmation bar, collapsible `≡` settings & run-history drawer).
- `reticle.py` — Click-through fullscreen targeting reticle drawn directly over the real desktop before clicking.
- `agent.py` — Multi-step autonomous loop (`observe → recall → plan → guard → act/delegate/mcp_tool → verify`), run history logging, VAD mic recorder, and TTS playback.
- `memory.py` — Local semantic vector memory powered by Sarvam `embeddinggemma-2` (`~/.local/share/vaakpilot/memory.json`).
- `platform_input.py` — Cross-platform input backend with **smooth eased drag-and-drop**, real clicks, Unicode typing, hi-res scroll, and window focusing for **both Windows 11** (`ctypes` `user32.dll` `SendInput`, DPI-aware, zero extra installs) and **Linux Sway** (`swaymsg` + `/dev/uinput`).
- `uinput_kb.py` — Pure-Python `/dev/uinput` virtual keyboard + hi-res scroll wheel + non-blocking `wl-copy` Unicode paste (Linux Sway).

## Testing on Windows 11 vs Linux Sway

- **Linux (Sway / Wayland):** `python3 overlay.py` (native GTK3 + `GtkLayerShell` floating pill + click-through reticle).
- **Windows 11 (CLI mode):** `pip install sarvamai pillow httpx` → `python agent.py "drag the file from Desktop to Documents"` (uses native Win32 `SendInput` for smooth eased drag-and-drop, `KEYEVENTF_UNICODE` typing, `MOUSEEVENTF_WHEEL` scrolling, `EnumWindows` focusing, and `PIL.ImageGrab` screenshots — zero extra OS input packages needed).

*(Earlier milestones kept for reference: `vaakpilot.py`, `prototype.py`, `app.py`, `WIREFRAME.md`.)*

## Run

**Native high-fidelity floating companion (recommended):**

```bash
cd ~/Projects/VaakPilot
python3 overlay.py
```

- Click the **glowing orb** once and speak in English, Telugu, Tenglish, Hindi, or Tamil — it auto-stops on silence and starts acting.
- Click **`≡`** to switch between `glm5.3-flash` (accurate) and `gemma4` (fastest), toggle voice replies / reticle / memory, or review recent runs.
- Press **`Esc`** or **`Stop`** anytime to abort immediately.

**CLI mode (no overlay):**

```bash
python3 agent.py "open YouTube and search for Sarvam AI"
python3 agent.py --dry --model gemma4 "skip the ad"
```

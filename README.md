<p align="left">
  <img src="assets/logo-mark.svg" width="52" height="52" alt="VaakPilot logo" />
</p>

# VaakPilot

**Talk, it clicks.** A native Indian-language **voice-and-screen desktop agent** — built for the Sarvam Year-End Hackathon 2026 (**Open Initiative** track).

Speak naturally in **English, Telugu, Tenglish, Hindi, Hinglish, Tamil, or Tanglish**. VaakPilot sees your live screen, plans multi-step actions, checks every action for risk before executing, and replies aloud in your language — with a native **Linux (Sway/Wayland)** floating companion, **Windows 11** `SendInput` backend, and **Android companion APK**.

> **New here?** Read the step-by-step **[User Guide (GUIDE.md)](GUIDE.md)**.
>
> **Safety Disclosure:** VaakPilot performs real mouse/keyboard actions when in **`LIVE`** mode. Keep **`DRY`** mode enabled when testing untrusted prompts, and press **`Esc`** or **`Stop`** anytime to abort immediately.

---

## Features

- **Native Floating Companion (`overlay.py`):** Minimal frosted-glass **GTK3 + `GtkLayerShell` + Cairo** pill pinned to your Sway desktop — zero browser tab required. Features a **living voice orb** that reacts live to microphone amplitude (orange idle → crimson listening → amber thinking → emerald speaking → red risk).
- **Hands-Free Voice Input (`saaras:v4`):** Raw 16 kHz `S16_LE` PCM streaming via `arecord` with automatic room-noise calibration, silence-based auto-stop, `codemix` mode, and keyterm boosting (`"Sarvam AI"`, `"VaakPilot"`, `"YouTube"`, `"skip ad"`, etc.).
- **Multi-Step Autonomous Loop (`agent.py`):** Dynamic prompt-based step budgeting (`Steps = 0` auto-scales from 6 steps for quick actions up to 35–45 when still making forward progress), loop/stall recovery, strict completion checks, and native window focusing (`focus` action).
- **Cross-Platform Smooth Drag-and-Drop (`platform_input.py`):**
  - **Linux (Sway/Wayland):** `swaymsg` clicks & smooth eased drags + pure-Python `/dev/uinput` direct ASCII typing, `REL_WHEEL_HI_RES` scrolling, and detached `wl-copy` Unicode paste.
  - **Windows 11:** Zero-dependency `ctypes` Win32 `user32.dll` (`SendInput`, per-monitor DPI awareness) with smooth eased drag-and-drop, `KEYEVENTF_UNICODE` typing, `MOUSEEVENTF_WHEEL` scrolling, `EnumWindows` focusing, and `PIL.ImageGrab` screenshots.
- **Click-Through Visual Reticle (`reticle.py`):** Fullscreen transparent Cairo overlay with an empty input region that flashes a pulsing crosshair & label over your real desktop right before clicking.
- **Safety Gate (`clef`):** Calibrated destructive-risk probability (`POST /v2/systemone`) checked before every action; pauses with an inline **`Cancel (Esc)` / `Proceed`** bar whenever `p >= 0.5` (with a smart local heuristic fallback when no Sarvam key is set).
- **Semantic Workflow Memory (`memory.py`):** Local JSON vector store backed by Sarvam **`embeddinggemma-2`** (`POST /v2/embeddings`) that recalls matching past workflows (`min_score = 0.84`) and remembers newly completed multi-step goals.
- **First-Boot Setup Wizard (`setup_wizard.py`):** Runs automatically on first launch for any user — configures **Sarvam AI**, **OpenAI**, **OpenRouter**, **Anthropic**, **Google Gemini**, **Local Models** (`Ollama`, `LM Studio`, `llama.cpp`, `vLLM` with live port scanner & install/pull helpers), auto-detected **CLI Agents** (`Antigravity`, `Codex`, `Hermes`, `Claude Code`, `OpenClaw`, `Aider`, `Gemini CLI`, custom), and stdio **MCP Servers** (`mcp_client.py`). Saved privately at `~/.config/vaakpilot/config.json` (`chmod 600`).
- **Android Companion App (`android/`):** Pure zero-dependency `android.app.Activity` voice & chat APK (`com.vaakpilot.app`) supporting **Sarvam AI**, **ChatGPT (OpenAI)**, **Google Gemini**, and custom OpenAI-compatible endpoints (built locally via `android/Sdk` or via [GitHub Actions](.github/workflows/build-apk.yml)).

## Sarvam Products Used

- **Saaras v4 (`saaras:v4`)** — Live `codemix` speech-to-text with auto-stop VAD and keyterm boosting
- **GLM-5.3 Flash (`glm5.3-flash`)** — Default precision vision & multi-step action planner (`reasoning_effort="low"`, `1600` max tokens + retry/salvage)
- **Gemma 4 31B (`gemma4`)** — Optional ultra-fast vision planner switchable inside `Menu`
- **Clef (`clef`)** — Decisions API calibrated destructive-risk safety gate (`POST /v2/systemone`)
- **Bulbul v4 Flash (`bulbul:v4-flash`)** — Natural native-script spoken feedback (`te-IN`, `hi-IN`, `ta-IN`, `en-IN`)
- **EmbeddingGemma 2 (`embeddinggemma-2`)** — Semantic workflow memory (`POST /v2/embeddings`)

## Local Setup

### Linux (Sway / Wayland)

1. Install the official SDK:
   ```bash
   git clone https://github.com/Sai090327/VaakPilot.git
   cd VaakPilot
   pip install sarvamai
   ```
   *(Uses pre-installed `grim`, `swaymsg`, `wl-copy`, `arecord`, `ffplay`, `Pillow`, `GTK3`, and `GtkLayerShell`.)*
2. Launch (opens the **First-Boot Setup Wizard** automatically — or copy `.env.example` to `.env` and set `SARVAM_API_KEY`):
   ```bash
   python3 overlay.py
   ```
3. Useful flags:
   - `python3 overlay.py --setup` — re-open the Setup Wizard anytime
   - `python3 agent.py "open YouTube and search for Sarvam AI"` — headless CLI mode
   - `python3 agent.py --dry --model gemma4 "skip the ad"` — dry-run preview

### Windows 11

```powershell
git clone https://github.com/Sai090327/VaakPilot.git
cd VaakPilot
pip install sarvamai pillow httpx
setx SARVAM_API_KEY "your_sarvam_api_key"
python agent.py "open notepad and type hello from VaakPilot"
```

### Android APK (`android/`)

- **Direct download:** **[VaakPilot.apk (21 KB, signed debug APK)](releases/VaakPilot.apk?raw=1)** (`com.vaakpilot.app`, `minSdk 26`, `targetSdk 36`).
- Pure zero-dep Android SDK build (`aapt2` + `javac` + `d8` + `zipalign` + `apksigner`). Cloud workflow also included at [`.github/workflows/build-apk.yml`](.github/workflows/build-apk.yml).
- Install via USB:
  ```bash
  ~/Android/Sdk/platform-tools/adb install -r releases/VaakPilot.apk
  ```

## Verified Benchmarks (Observed Local Runs)

- **Click grounding (`1920×1080` captured at `1440×810`):** `glm5.3-flash` landed at **`(960, 14)`** (**`0 px` X error**, **`2 px` Y error**) in **`1.06–1.56s`** *(vs `+900 px` drift at `960×540`)*.
- **YouTube `Skip ▶|` target test:** `glm5.3-flash` hit dead center **`(1192, 456)`** in **`856 ms`**, whereas `gemma4` missed `70 px` right (`1262, 490`).
- **Safety Gate (`clef`):** `0.0036` (LOW) on `Notes` in **`164 ms`** · **`0.9923` (HIGH → blocked)** on `Delete All` in **`111 ms`**.
- **Spoken feedback (`bulbul:v4-flash`, `te-IN` `kavitha_te_conversation`):** MP3 returned in **`797 ms`**.
- **Voice input (`saaras:v4`, `codemix`):** **`257–430 ms`** roundtrip after auto-stop silence.
- **Semantic memory (`embeddinggemma-2`):** Recalled `"open youtube and search Sarvam AI"` from `"play a Sarvam AI video on youtube"` at **`0.843` cosine similarity**.
- **Android APK (`com.vaakpilot.app`):** **`21 KB`** signed debug APK compiled with local SDK 36 (`aapt2` + `javac` + `d8` + `zipalign` + `apksigner`).

## Project Layout

| File | Purpose |
| --- | --- |
| `overlay.py` | Native GTK3 + `GtkLayerShell` + Cairo floating companion UI |
| `agent.py` | Multi-step autonomous loop, dynamic step budgeting, VAD recorder, TTS |
| `platform_input.py` | Cross-platform smooth drag-and-drop, clicks, typing, scroll, focus (Windows 11 + Sway) |
| `uinput_kb.py` | Linux `/dev/uinput` direct ASCII keyboard + `REL_WHEEL_HI_RES` scroll |
| `reticle.py` | Fullscreen click-through Cairo targeting reticle |
| `providers.py` | Unified adapter (Sarvam, OpenAI, OpenRouter, Anthropic, Gemini, Local, Custom) + `clef` |
| `setup_wizard.py` | First-boot 4-tab Setup Wizard (with Local AI scanner & CLI agent detection) |
| `mcp_client.py` | Pure-Python stdio JSON-RPC 2.0 MCP client |
| `memory.py` | Semantic workflow memory powered by `embeddinggemma-2` |
| `settings.py` | Private config loader (`~/.config/vaakpilot/config.json`, mode `0600`) |
| `android/` | Zero-dependency native Android voice & chat companion app |
| `GUIDE.md` | Step-by-step user guide for testers |

*(Earlier hackathon milestones kept for reference: `vaakpilot.py`, `prototype.py`, `app.py`, `WIREFRAME.md`, `web/`.)*

## Languages Supported

English (`en-IN`), Telugu (`te-IN` / Tenglish), Hindi (`hi-IN` / Hinglish), and Tamil (`ta-IN` / Tanglish) across voice input, planning, and spoken replies — plus `Auto` script detection.

## About

**VaakPilot** was built during the **Sarvam AI Year-End Hackathon 2026** (*Open Initiative* track) to make computer-use AI genuinely usable in Indian languages — not just English. Inspired by [Freefall](https://github.com/walidboulanouar/freefall) and built from scratch with a safety-first design, VaakPilot combines Sarvam's speech, vision, decision, and embedding models with native OS control so anyone can talk naturally in Telugu, Tenglish, Hindi, Hinglish, Tamil, Tanglish, or English and watch their computer complete real multi-step work safely.

- **Author:** Singara Thejonanda Sai (`@Sai090327`)
- **Inspiration:** [Freefall](https://github.com/walidboulanouar/freefall)
- **Docs:** [User Guide (GUIDE.md)](GUIDE.md) · [Wireframe (WIREFRAME.md)](WIREFRAME.md)

## License

Built for the Sarvam Year-End Hackathon (25–29 Dec 2026). All rights retained by the author.

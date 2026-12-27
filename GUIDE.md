# VaakPilot — User-Friendly Guide

**Talk, it clicks.** Control your computer with voice or text in **English, Telugu, Tenglish, Hindi, Hinglish, Tamil, or Tanglish** — with built-in safety checks before risky actions.

---

## 1. Quick Start (Linux — Sway / Wayland)

```bash
git clone https://github.com/Sai090327/VaakPilot.git
cd VaakPilot
pip install sarvamai
python3 overlay.py
```

**First launch opens the Setup Wizard automatically:**
1. **Provider & API** — pick **Sarvam AI** (recommended), OpenAI, OpenRouter, Anthropic, Gemini, **Local Model** (`Ollama` / `LM Studio` / `llama.cpp` / `vLLM`), or Custom. Paste your API key (saved privately to `~/.config/vaakpilot/config.json`, never shared). Click **`Test Connection`**.
2. **CLI Agents** *(optional)* — enable detected coding agents (`Antigravity`, `Codex`, `Hermes`, `Claude Code`, `OpenClaw`, `Aider`, `Gemini CLI`) to delegate heavy coding tasks.
3. **MCP Servers** *(optional)* — add stdio MCP servers (e.g. `Sarvam API MCP` or `Filesystem MCP`).
4. **Voice & Safety** — pick default language, keep `Steps = 0` (**Auto** adapts to your prompt!), and click **`Save & Launch VaakPilot`**.

---

## 2. Quick Start (Windows 11)

```powershell
git clone https://github.com/Sai090327/VaakPilot.git
cd VaakPilot
pip install sarvamai pillow httpx
python agent.py "open notepad and type hello from VaakPilot"
```

Set your API key once in PowerShell (or put `SARVAM_API_KEY=...` in `.env`):

```powershell
setx SARVAM_API_KEY "your_sarvam_api_key"
```

Windows 11 uses built-in Win32 `SendInput` for **real clicks, smooth eased drag-and-drop, Unicode typing (Telugu/Hindi/Tamil), scrolling, and window focusing** — no extra input tools needed.

---

## 3. Using the Floating Companion (`overlay.py`)

| Control | What it does |
| --- | --- |
| **Orange Orb (left)** | Click **once** and speak. It glows red while listening, auto-sends when you pause, turns amber while thinking, and emerald while speaking back. Click while busy to interrupt immediately. |
| **Text box** | Type any command and press **`Enter`**. |
| **`Auto / TE / HI / TA / EN`** | Reply & voice language (`Auto` matches the language you spoke!). |
| **`LIVE` / `DRY`** | **`LIVE`** performs real clicks/typing/drags. **`DRY`** only moves the cursor and shows the orange target reticle safely. |
| **`Go` / `Stop`** | Run your typed command, or stop the active loop anytime. |
| **`Menu`** | Switch models (`glm5.3-flash` accurate / `gemma4` fastest), adjust **`Steps` (`0 = Auto`)**, toggle voice replies / reticle / memory, clear memory, view recent runs, or re-open **`Setup Wizard`**. |
| **`Esc` key** | Emergency stop — cancels the current task or risky action immediately. |

---

## 4. Try These Commands

- **Quick actions:** `"skip the ad"`, `"pause the video"`, `"close this tab"`
- **Search & browse:** `"open YouTube and search for Sarvam AI"`
- **Indian languages:**
  - Telugu / Tenglish: `"YouTube open chesi Sarvam AI search cheyyi"`
  - Hindi / Hinglish: `"Google kholo aur latest tech news dhundho"`
  - Tamil / Tanglish: `"Notes open pannu"`
- **Smooth drag-and-drop:** `"drag the slider to the right"`, `"draw a diagonal line on the canvas"`
- **Summaries:** `"summarize the headlines on screen in Telugu"`

---

## 5. Safety Features

- **Destructive-action guard (`clef`):** Before clicking anything risky (like *Delete*, *Remove*, or *Pay*), VaakPilot pauses and shows an inline **`Cancel (Esc)` / `Proceed`** bar.
- **No blind completion:** Won't claim a drawing/write task is `"done"` if the canvas is still blank.
- **Private config:** API keys stay in `~/.config/vaakpilot/config.json` (mode `0600`) or your local `.env` (gitignored).

---

## 6. Troubleshooting

- **Can't hear me / mic silent:** Check your system mic isn't muted, speak for 1–2 seconds, then pause. On Linux, check terminal lines starting with `[VaakPilot MIC]`.
- **Clicks slightly off:** Use `glm5.3-flash` (default) in **`Menu`** — it is much more accurate than `gemma4` on small buttons.
- **Local AI not connecting:** Open **`Menu → Setup Wizard`**, select **`Local Model`**, click **`Scan Servers & Models`**, and make sure Ollama / LM Studio / llama.cpp is running.
- **Reset everything:** Run `python3 overlay.py --setup` or delete `~/.config/vaakpilot/config.json`.

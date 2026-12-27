# VaakPilot — Interface Wireframe (Low-Fidelity)

Low-fidelity blueprint of the **VaakPilot** interface before visual polish.
Designed around three principles: **Voice-first (Indic + English)**, **See before acting (Dry-run crosshair)**, and **Safety confirmation for risky clicks**.

---

## 1. Main Window Layout (Desktop Mode)

```text
+------------------------------------------------------------------------------+
|  VaakPilot  |  Voice & Screen Agent            [Mode: Dry-Run v] [● Ready]   |
+------------------------------------------------+-----------------------------+
|                                                |  COMMAND INPUT              |
|  +------------------------------------------+  |  +-----------------------+  |
|  | [Top Bar]                    19:40 | IN  |  |  | Type or speak...      |  |
|  +------------------------------------------+  |  +-----------------------+  |
|  |                                          |  |  [ 🎤 Hold to Talk ]      |
|  |        [ Search files or apps... ]       |  |  [ Plan Action (Sarvam) ] |
|  |                                          |  |  [ Simulate / Execute ]   |
|  |   +-------+  +-------+  +-------+  +--+  |  |                             |
|  |   | Notes |  | Msgs  |  | Calc  |  |Fi|  |  |  LANGUAGE                   |
|  |   |  (◎)  |  |       |  |       |  |  |  |  |  (o) Auto  ( ) TE  ( ) HI   |
|  |   +-------+  +-------+  +-------+  +--+  |  |                             |
|  |      ^                                   |  |  QUICK SAMPLES              |
|  |      +-- [CLICK (135, 205)]              |  |  > Notes app click cheyyi   |
|  |                                          |  |  > Delete All button dabao  |
|  |   [ Save ]  [ Settings ]  [ Help ]  [X]  |  |  > Open Search bar          |
|  |                                          |  |                             |
|  |  +------------------------------------+  |  |  ACTION PLAN (JSON)         |
|  |  | STATUS: Planned in 1.2s (Dry Run)  |  |  |  +-----------------------+  |
|  |  +------------------------------------+  |  |  | action: click         |  |
|  +------------------------------------------+  |  | target: Notes         |  |
|                                                |  | x: 135, y: 205        |  |
|  [■ Emergency Stop: Esc]   [Model: glm5.3-fl]  |  | risk: low (clef)      |  |
+------------------------------------------------+-----------------------------+
```

---

## 2. State Flow (End-to-End Interaction)

```text
  [1. IDLE]                [2. LISTENING]             [3. PLANNING]
  Wait for voice/text      saaras:v4 STT              glm5.3-flash (image + text)
  Show clean screen   -->  Live transcript       -->  Capture canvas/screen
  [Hold to Talk]           "Notes click cheyyi"       Spinner: "Thinking..."
                                                             |
                                                             v
  [6. DONE / SPEAK]        [5. SAFETY CHECK]          [4. DRY-RUN PREVIEW]
  bulbul:v4-flash TTS <--  clef (Decisions API)  <--  Orange crosshair + badge
  "Notes opened."          Low risk -> Execute        Shows JSON + reason
                           High risk -> Confirm!      [Confirm] [Cancel]
```

---

## 3. Confirmation Modal (High-Risk Action, e.g. `Delete All`)

```text
         +---------------------------------------------------+
         |  ⚠  Confirm Risky Action                          |
         |---------------------------------------------------|
         |  Action:  CLICK  ->  "Delete All"  (735, 336)     |
         |  Check:   clef flagged as destructive (p = 0.92)  |
         |  Voice:   "Idi anni files delete chesthundi.      |
         |            Continue cheyyala?"                    |
         |                                                   |
         |            [ Cancel (Esc) ]   [ Proceed ]         |
         +---------------------------------------------------+
```

---

## 4. Component-to-Model Map

| UI Region | User Action | Backend / Model | Status |
| --- | --- | --- | --- |
| Mic button *(next)* | Speak TE / HI / TA / EN | Sarvam `saaras:v4` (STT) | Planned |
| Screen canvas | Snapshot current UI | Mock canvas (`prototype.py`) / `grim` (`vaakpilot.py`) | **Done** |
| Action Planner + Crosshair | Locate target + JSON | Sarvam `glm5.3-flash` (`completions_v2`) | **Done** |
| Safety Gate | Score destructive risk | Sarvam `clef` (Decisions API) | **Done** |
| Spoken Feedback *(next)* | Confirm aloud | Sarvam `bulbul:v4-flash` (TTS) | Planned |
| Local Recall *(optional)* | Fast shortcut matching | Local `embeddinggemma-2` | Planned |

---

## 5. Planned Wireframe Files & Next Iteration

- Current working low-fi prototype matching Sections 1 & 4: `prototype.py`
- Full Wayland dry-run CLI matching real desktop capture: `vaakpilot.py`
- Next UI addition: add the **Safety Check modal** (Section 3) + **Hold to Talk** mic bar (Section 1).

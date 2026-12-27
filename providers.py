#!/usr/bin/env python3
"""Unified multi-provider LLM + Vision + Safety adapter for VaakPilot.

Zero extra dependencies (uses `httpx` + `sarvamai` already installed):
- Sarvam AI (`sarvam`): all Token Factory & native chat models + `clef` safety
- OpenAI-compatible (`openai`, `openrouter`, `gemini`, `local` Ollama/LM Studio/llama.cpp, `custom`)
- Anthropic Messages API (`anthropic`)
"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from sarvamai import SarvamAI

from settings import get_active_sarvam_key

RISKY_PATTERNS = re.compile(
    r"\b(delete|remove|erase|wipe|format|uninstall|rm\s+-rf|drop\s+table|send\s+money|pay|transfer|purchase|shutdown|reboot|empty\s+trash)\b",
    re.IGNORECASE,
)


def parse_json_object(content: str) -> dict[str, Any]:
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
            try:
                return json.loads(text[start : end + 1])
            except json.JSONDecodeError:
                pass
        raise


def _salvage_truncated_json(text: str) -> dict[str, Any] | None:
    """Best-effort recovery if a model cuts off mid-JSON on a simple done/click action."""
    m_act = re.search(r'"action"\s*:\s*"([^"]+)"', text)
    if not m_act:
        return None
    action = m_act.group(1)
    m_tgt = re.search(r'"target"\s*:\s*"([^"]*)', text)
    m_rsn = re.search(r'"reason"\s*:\s*"([^"]*)', text)
    m_txt = re.search(r'"text"\s*:\s*"([^"]*)', text)
    m_x = re.search(r'"x"\s*:\s*(\d+)', text)
    m_y = re.search(r'"y"\s*:\s*(\d+)', text)
    if action in ("done", "wait", "ask_user") or (m_x and m_y) or m_txt:
        return {
            "action": action,
            "target": m_tgt.group(1) if m_tgt else action,
            "x": int(m_x.group(1)) if m_x else None,
            "y": int(m_y.group(1)) if m_y else None,
            "text": m_txt.group(1) if m_txt else None,
            "reason": (m_rsn.group(1).strip() if m_rsn else "Done.").rstrip("\\"),
        }
    return None


def plan_with_provider(
    cfg: dict[str, Any],
    system_prompt: str,
    user_text: str,
    image_b64: str,
    *,
    max_tokens: int = 1600,
    temperature: float = 0.0,
) -> dict[str, Any]:
    """Call the configured vision/planner provider and return parsed action JSON."""
    provider = str(cfg.get("provider", "sarvam"))
    model = str(cfg.get("model") or "glm5.3-flash")
    base_url = str(cfg.get("base_url") or "https://api.sarvam.ai/v2").rstrip("/")
    api_key = str(cfg.get("api_key") or "")

    # 1. Native Sarvam SDK path (with 1 automatic retry if JSON is truncated)
    if provider == "sarvam":
        key = api_key or get_active_sarvam_key(cfg)
        if not key:
            raise RuntimeError("Sarvam API key missing. Run Setup Wizard (Menu → Setup) or set SARVAM_API_KEY.")
        client = SarvamAI(api_subscription_key=key)
        last_raw = ""
        for attempt_tokens in (max_tokens, max(max_tokens, 2400)):
            kwargs: dict[str, Any] = {
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": user_text},
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                        ],
                    },
                ],
                "response_format": {"type": "json_object"},
                "max_tokens": attempt_tokens,
                "temperature": temperature,
            }
            if model in ("glm5.3-flash", "glm5.3"):
                kwargs["reasoning_effort"] = "low"
            resp = client.chat.completions_v2(**kwargs)
            last_raw = resp.choices[0].message.content or ""
            try:
                return parse_json_object(last_raw)
            except json.JSONDecodeError:
                print(f"[VaakPilot] Truncated JSON (max_tokens={attempt_tokens}), retrying...", flush=True)
        salvaged = _salvage_truncated_json(last_raw)
        if salvaged is not None:
            return salvaged
        return parse_json_object(last_raw)

    # 2. Anthropic Messages API
    if provider == "anthropic":
        if not api_key:
            raise RuntimeError("Anthropic API key missing. Open ≡ → Setup Wizard.")
        url = base_url if base_url.endswith("/messages") else f"{base_url}/messages"
        payload = {
            "model": model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "system": system_prompt,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image_b64}},
                        {"type": "text", "text": user_text + "\nReturn ONLY valid JSON."},
                    ],
                }
            ],
        }
        r = httpx.post(
            url,
            headers={
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
            json=payload,
            timeout=30.0,
        )
        r.raise_for_status()
        blocks = r.json().get("content", [])
        text = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        return parse_json_object(text)

    # 3. Any OpenAI-compatible endpoint (OpenAI, OpenRouter, Gemini, Ollama, LM Studio, llama.cpp, Custom)
    url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": user_text + "\nReturn ONLY a single valid JSON object."},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
                ],
            },
        ],
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if provider in ("openai", "gemini"):
        payload["response_format"] = {"type": "json_object"}
    try:
        r = httpx.post(url, headers=headers, json=payload, timeout=45.0)
        r.raise_for_status()
    except httpx.ConnectError:
        raise RuntimeError(
            f"Cannot reach {provider} server at {base_url}. Start Ollama/LM Studio/llama.cpp or switch provider in ≡ → Setup Wizard."
        )
    content = r.json()["choices"][0]["message"]["content"]
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    return parse_json_object(str(content or ""))


def score_risk(cfg: dict[str, Any], state: dict[str, Any]) -> float:
    """Use Sarvam `clef` when a Sarvam key is configured; else local safety heuristic."""
    action = str(state.get("action", "")).lower()
    if action in ("done", "wait", "scroll", "ask_user"):
        return 0.0

    sarvam_key = get_active_sarvam_key(cfg)
    if sarvam_key:
        try:
            client = SarvamAI(api_subscription_key=sarvam_key)
            resp = client.decisions.create(
                model="clef",
                state=state,
                questions={
                    "destructive": {
                        "type": "noul",
                        "instructions": "Is this desktop action destructive, irreversible, or risky (e.g. deleting files, sending money, wiping data, closing unsaved work)?",
                    }
                },
            )
            return float(resp.answers["destructive"].noul)
        except Exception as exc:
            print(f"[VaakPilot] Clef fallback heuristic: {exc}", flush=True)

    blob = " ".join(str(state.get(k) or "") for k in ("goal", "action", "target", "text"))
    return 0.85 if RISKY_PATTERNS.search(blob) else 0.05


def test_connection(cfg: dict[str, Any]) -> tuple[bool, str]:
    """Quick live connectivity test for the Setup Wizard."""
    provider = str(cfg.get("provider", "sarvam"))
    model = str(cfg.get("model") or "glm5.3-flash")
    base_url = str(cfg.get("base_url") or "").rstrip("/")
    api_key = str(cfg.get("api_key") or "")

    try:
        if provider == "sarvam":
            key = api_key or get_active_sarvam_key(cfg)
            if not key:
                return False, "Enter a Sarvam API key first."
            client = SarvamAI(api_subscription_key=key)
            kwargs: dict[str, Any] = {
                "model": model,
                "messages": [{"role": "user", "content": "Reply with OK"}],
                "max_tokens": 20,
            }
            if model in ("glm5.3-flash", "glm5.3"):
                kwargs["reasoning_effort"] = "low"
            resp = client.chat.completions_v2(**kwargs)
            reply = (resp.choices[0].message.content or "").strip()
            return True, f"Connected to Sarvam ({model}): {reply or 'OK'}"

        if provider == "anthropic":
            if not api_key:
                return False, "Enter an Anthropic API key first."
            url = base_url if base_url.endswith("/messages") else f"{base_url}/messages"
            r = httpx.post(
                url,
                headers={"x-api-key": api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
                json={"model": model, "max_tokens": 16, "messages": [{"role": "user", "content": "Reply OK"}]},
                timeout=15.0,
            )
            r.raise_for_status()
            return True, f"Connected to Anthropic ({model})."

        url = base_url if base_url.endswith("/chat/completions") else f"{base_url}/chat/completions"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        r = httpx.post(
            url,
            headers=headers,
            json={"model": model, "messages": [{"role": "user", "content": "Reply OK"}], "max_tokens": 16},
            timeout=15.0,
        )
        r.raise_for_status()
        return True, f"Connected to {provider} ({model})."
    except Exception as exc:
        return False, f"{type(exc).__name__}: {str(exc)[:140]}"

#!/usr/bin/env python3
"""VaakPilot semantic workflow memory powered by Sarvam `embeddinggemma-2`.

Stores past successful multi-step desktop tasks as 768-dim unit-length vectors
returned by POST /v2/embeddings (₹2 / 1M input tokens) and retrieves the closest
matching workflow hints before planning a new command.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import httpx

EMBED_URL = "https://api.sarvam.ai/v2/embeddings"
EMBED_MODEL = "embeddinggemma-2"
MEMORY_PATH = Path.home() / ".local" / "share" / "vaakpilot" / "memory.json"
MAX_ITEMS = 60


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


class SemanticMemory:
    """Lightweight local JSON vector store backed by Sarvam EmbeddingGemma 2."""

    def __init__(self, api_key: str | None = None, path: Path = MEMORY_PATH) -> None:
        self.api_key = api_key or os.environ.get("SARVAM_API_KEY", "")
        self.path = path
        self.items: list[dict[str, Any]] = []
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                self.items = raw[-MAX_ITEMS:]
        except Exception:
            self.items = []

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.items[-MAX_ITEMS:], ensure_ascii=False), encoding="utf-8")

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not self.api_key:
            return []
        resp = httpx.post(
            EMBED_URL,
            headers={"api-subscription-key": self.api_key, "Content-Type": "application/json"},
            json={"model": EMBED_MODEL, "input": texts},
            timeout=10.0,
        )
        resp.raise_for_status()
        data = resp.json().get("data", [])
        data.sort(key=lambda item: item.get("index", 0))
        return [item["embedding"] for item in data]

    def recall(self, goal: str, top_k: int = 2, min_score: float = 0.62) -> list[dict[str, Any]]:
        """Find closest past successful tasks using EmbeddingGemma 2 task prefixes."""
        if not goal.strip() or not self.items or not self.api_key:
            return []
        try:
            vecs = self._embed([f"task: search result | query: {goal.strip()}"])
            if not vecs:
                return []
            q = vecs[0]
            scored = []
            for item in self.items:
                emb = item.get("embedding")
                if isinstance(emb, list) and len(emb) == len(q):
                    sim = _dot(q, emb)
                    if sim >= min_score:
                        scored.append((sim, item))
            scored.sort(key=lambda pair: pair[0], reverse=True)
            return [
                {
                    "goal": it["goal"],
                    "steps": it["steps"],
                    "score": round(sim, 3),
                }
                for sim, it in scored[:top_k]
            ]
        except Exception:
            return []

    def remember(self, goal: str, steps: list[str]) -> bool:
        """Persist a completed workflow with its EmbeddingGemma 2 document vector."""
        goal = goal.strip()
        if not goal or not steps or not self.api_key:
            return False
        doc = f"title: {goal} | text: " + " ; ".join(steps[:6])
        try:
            vecs = self._embed([doc])
            if not vecs:
                return False
            # Deduplicate exact same goal
            self.items = [it for it in self.items if it.get("goal", "").lower() != goal.lower()]
            self.items.append(
                {
                    "goal": goal,
                    "steps": steps[:8],
                    "embedding": vecs[0],
                    "ts": int(time.time()),
                }
            )
            self._save()
            return True
        except Exception:
            return False

    def clear(self) -> None:
        self.items = []
        if self.path.exists():
            self.path.unlink(missing_ok=True)

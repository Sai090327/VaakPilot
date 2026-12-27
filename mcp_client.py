#!/usr/bin/env python3
"""Minimal pure-Python stdio JSON-RPC 2.0 MCP client for VaakPilot.

Lets any user connect local/CLI MCP servers from ~/.config/vaakpilot/config.json
(e.g. filesystem, git, Sarvam API MCP `uvx sarvam-mcp`, or custom tools) with zero
extra dependencies.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import threading
from typing import Any


class StdioMCPServer:
    def __init__(self, spec: dict[str, Any]) -> None:
        self.name = str(spec.get("name", "mcp"))
        self.command = str(spec.get("command", "")).strip()
        raw_args = spec.get("args", [])
        if isinstance(raw_args, str):
            self.args = shlex.split(raw_args)
        else:
            self.args = [str(a) for a in raw_args]
        self.env = {str(k): str(v) for k, v in (spec.get("env") or {}).items()}
        self._proc: subprocess.Popen | None = None
        self._id = 0
        self._lock = threading.Lock()
        self.tools: list[dict[str, Any]] = []

    def start(self) -> list[dict[str, Any]]:
        if not self.command:
            return []
        env = os.environ.copy()
        env.update(self.env)
        self._proc = subprocess.Popen(
            [self.command, *self.args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            bufsize=1,
            env=env,
        )
        self._request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "vaakpilot", "version": "1.0.0"},
            },
        )
        self._notify("notifications/initialized", {})
        res = self._request("tools/list", {})
        self.tools = list(res.get("tools", [])) if isinstance(res, dict) else []
        return self.tools

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        assert self._proc is not None and self._proc.stdin is not None
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        self._proc.stdin.write(json.dumps(msg) + "\n")
        self._proc.stdin.flush()

    def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            assert self._proc is not None and self._proc.stdin is not None and self._proc.stdout is not None
            self._id += 1
            req_id = self._id
            msg = {"jsonrpc": "2.0", "id": req_id, "method": method, "params": params}
            self._proc.stdin.write(json.dumps(msg) + "\n")
            self._proc.stdin.flush()
            while True:
                line = self._proc.stdout.readline()
                if not line:
                    raise RuntimeError(f"MCP server '{self.name}' closed stdout")
                try:
                    data = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if data.get("id") == req_id:
                    if "error" in data:
                        raise RuntimeError(f"MCP error ({self.name}): {data['error']}")
                    return data.get("result", {})

    def call_tool(self, tool_name: str, arguments: dict[str, Any]) -> str:
        res = self._request("tools/call", {"name": tool_name, "arguments": arguments})
        content = res.get("content", [])
        if isinstance(content, list):
            parts = [str(c.get("text", "")) for c in content if isinstance(c, dict) and "text" in c]
            if parts:
                return "\n".join(parts)[:600]
        return json.dumps(res)[:600]

    def close(self) -> None:
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=2)
            except Exception:
                self._proc.kill()
            self._proc = None


class MCPManager:
    """Starts enabled stdio MCP servers from config and routes tool calls."""

    def __init__(self, specs: list[dict[str, Any]]) -> None:
        self._servers: dict[str, StdioMCPServer] = {}
        self._tool_map: dict[str, tuple[StdioMCPServer, str]] = {}
        self._specs = specs

    def start_all(self) -> list[str]:
        summary: list[str] = []
        for spec in self._specs:
            if not spec.get("enabled") or not spec.get("command"):
                continue
            srv = StdioMCPServer(spec)
            try:
                tools = srv.start()
                self._servers[srv.name] = srv
                for t in tools:
                    tname = str(t.get("name", ""))
                    if not tname:
                        continue
                    fq = f"{srv.name}:{tname}"
                    self._tool_map[fq] = (srv, tname)
                    desc = str(t.get("description", "")).replace("\n", " ")[:120]
                    summary.append(f"- {fq}: {desc}")
            except Exception as exc:
                print(f"[VaakPilot MCP] skipped '{srv.name}': {exc}", flush=True)
                srv.close()
        return summary

    def call(self, qualified_name: str, arguments: dict[str, Any] | None = None) -> str:
        target = self._tool_map.get(qualified_name)
        if not target:
            raise RuntimeError(f"Unknown MCP tool: {qualified_name}")
        srv, tname = target
        return srv.call_tool(tname, arguments or {})

    def close_all(self) -> None:
        for srv in self._servers.values():
            srv.close()
        self._servers.clear()
        self._tool_map.clear()

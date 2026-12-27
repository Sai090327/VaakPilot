#!/usr/bin/env python3
"""VaakPilot — Native First-Boot Setup Wizard (for any user on first launch).

Configures:
1. API Provider & Model (Sarvam AI, OpenAI, OpenRouter, Anthropic, Gemini, Local Ollama/LM Studio, Custom)
2. External CLI Agents (Antigravity `agy`, Codex, Hermes, Claude Code, OpenClaw, Aider, Gemini CLI, Custom)
3. MCP Servers (stdio JSON-RPC servers, e.g. `uvx sarvam-mcp`, filesystem, or custom)
4. Voice & Safety preferences (language, Live/Dry, Bulbul TTS, Reticle, EmbeddingGemma 2 memory)

Saves privately to ~/.config/vaakpilot/config.json (chmod 600).
Run anytime with `python3 setup_wizard.py` or `python3 overlay.py --setup`.
"""

from __future__ import annotations

import subprocess
import threading
from typing import Any, Callable

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402

from providers import test_connection  # noqa: E402
from settings import (  # noqa: E402
    CONFIG_PATH,
    LOCAL_BACKENDS,
    PROVIDER_PRESETS,
    detect_cli_agents,
    detect_local_backends,
    load_settings,
    save_settings,
)

WIZARD_CSS = b"""
window.wizard {
    background-color: #0b0f18;
    color: #eef2f8;
}
.wiz-title {
    font-size: 21px;
    font-weight: 800;
    color: #ff6b2c;
}
.wiz-sub {
    font-size: 12px;
    color: #93a3bd;
}
.wiz-section {
    font-size: 11px;
    font-weight: 800;
    color: #ff9c63;
    letter-spacing: 0.6px;
}
.wiz-card {
    background-color: #131926;
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 12px;
    padding: 12px 14px;
}
notebook > header {
    background-color: #101521;
    border-bottom: 1px solid rgba(255, 255, 255, 0.10);
}
notebook > header tab {
    padding: 7px 14px;
    color: #95a5bf;
    font-weight: 700;
    font-size: 12px;
}
notebook > header tab:checked {
    color: #ff9c63;
    border-bottom: 2px solid #ff6b2c;
}
entry, combobox button {
    background-color: #0d121d;
    color: #f4f7fc;
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 8px;
    padding: 5px 9px;
}
button.primary {
    background-image: linear-gradient(135deg, #ff7b3d, #e04a16);
    color: #ffffff;
    border: none;
    border-radius: 10px;
    padding: 8px 18px;
    font-weight: 800;
    font-size: 13px;
}
button.secondary {
    background-image: none;
    background-color: #1c2436;
    color: #dce5f4;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 10px;
    padding: 6px 14px;
    font-weight: 700;
    font-size: 12px;
}
button.chip {
    background-image: none;
    background-color: #182032;
    color: #cfe0ff;
    border: 1px solid rgba(255, 107, 44, 0.40);
    border-radius: 999px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 700;
}
.ok-text { color: #34d399; font-weight: 700; font-size: 12px; }
.err-text { color: #fb7185; font-weight: 700; font-size: 12px; }
.muted { color: #8c9db8; font-size: 11px; }
"""


class SetupWizard(Gtk.Window):
    def __init__(
        self,
        existing_cfg: dict[str, Any] | None = None,
        on_done: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        super().__init__(title="VaakPilot — First-Run Setup Wizard")
        self.on_done = on_done
        self.cfg = dict(existing_cfg) if existing_cfg else load_settings()
        self.set_default_size(680, 560)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.get_style_context().add_class("wizard")

        provider = Gtk.CssProvider()
        provider.load_from_data(WIZARD_CSS)
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        # Merge auto-detected CLI agents with any previously saved agent configs
        detected = detect_cli_agents()
        saved_by_id = {a.get("id"): a for a in self.cfg.get("agents", []) if isinstance(a, dict)}
        self.agent_rows: list[dict[str, Any]] = []
        for det in detected:
            prev = saved_by_id.get(det["id"])
            if prev:
                det["enabled"] = bool(prev.get("enabled", False))
                det["cmd_template"] = str(prev.get("cmd_template") or det["cmd_template"])
            self.agent_rows.append(det)
        # Keep any custom user-added agents
        known_ids = {d["id"] for d in detected}
        for aid, prev in saved_by_id.items():
            if aid not in known_ids:
                self.agent_rows.append(dict(prev))

        self.mcp_rows: list[dict[str, Any]] = [
            dict(s) for s in self.cfg.get("mcp_servers", []) if isinstance(s, dict)
        ]

        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        outer.set_margin_top(18)
        outer.set_margin_bottom(16)
        outer.set_margin_start(20)
        outer.set_margin_end(20)
        self.add(outer)

        # Header
        title = Gtk.Label(label="Welcome to VaakPilot")
        title.get_style_context().add_class("wiz-title")
        title.set_halign(Gtk.Align.START)
        sub = Gtk.Label(
            label="Configure your API provider, local models, external agents (Antigravity, Codex, Hermes…), and MCP servers. Saved privately to ~/.config/vaakpilot/config.json."
        )
        sub.set_line_wrap(True)
        sub.get_style_context().add_class("wiz-sub")
        sub.set_halign(Gtk.Align.START)
        outer.pack_start(title, False, False, 0)
        outer.pack_start(sub, False, False, 0)

        # Tabs
        self.notebook = Gtk.Notebook()
        self.notebook.append_page(self._build_provider_tab(), Gtk.Label(label="1. Provider & API"))
        self.notebook.append_page(self._build_agents_tab(), Gtk.Label(label="2. CLI Agents"))
        self.notebook.append_page(self._build_mcp_tab(), Gtk.Label(label="3. MCP Servers"))
        self.notebook.append_page(self._build_prefs_tab(), Gtk.Label(label="4. Voice & Safety"))
        outer.pack_start(self.notebook, True, True, 0)

        # Footer buttons
        footer = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.test_status = Gtk.Label(label="")
        self.test_status.set_halign(Gtk.Align.START)
        self.test_status.set_line_wrap(True)
        footer.pack_start(self.test_status, True, True, 0)

        cancel_btn = Gtk.Button(label="Cancel")
        cancel_btn.get_style_context().add_class("secondary")
        cancel_btn.connect("clicked", lambda _b: self.destroy())
        footer.pack_start(cancel_btn, False, False, 0)

        save_btn = Gtk.Button(label="Save & Launch VaakPilot")
        save_btn.get_style_context().add_class("primary")
        save_btn.connect("clicked", self._on_save)
        footer.pack_start(save_btn, False, False, 0)
        outer.pack_start(footer, False, False, 0)

        self.show_all()

    # ── Tab 1: Provider & API Key ────────────────────────────────────────
    def _build_provider_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        box.set_margin_top(14)
        box.set_margin_start(6)
        box.set_margin_end(6)

        grid = Gtk.Grid(column_spacing=12, row_spacing=10)
        box.pack_start(grid, False, False, 0)

        grid.attach(self._lbl("Provider"), 0, 0, 1, 1)
        self.provider_combo = Gtk.ComboBoxText()
        for pid, meta in PROVIDER_PRESETS.items():
            self.provider_combo.append(pid, meta["label"])
        self.provider_combo.set_active_id(self.cfg.get("provider", "sarvam"))
        self.provider_combo.connect("changed", self._on_provider_changed)
        grid.attach(self.provider_combo, 1, 0, 1, 1)

        grid.attach(self._lbl("Base URL"), 0, 1, 1, 1)
        self.base_url_entry = Gtk.Entry()
        self.base_url_entry.set_hexpand(True)
        self.base_url_entry.set_text(str(self.cfg.get("base_url") or PROVIDER_PRESETS["sarvam"]["base_url"]))
        grid.attach(self.base_url_entry, 1, 1, 1, 1)

        grid.attach(self._lbl("Model ID"), 0, 2, 1, 1)
        self.model_combo = Gtk.ComboBoxText.new_with_entry()
        self.model_entry = self.model_combo.get_child()
        self._populate_models(self.cfg.get("provider", "sarvam"), str(self.cfg.get("model") or "glm5.3-flash"))
        grid.attach(self.model_combo, 1, 2, 1, 1)

        grid.attach(self._lbl("API Key"), 0, 3, 1, 1)
        self.api_key_entry = Gtk.Entry()
        self.api_key_entry.set_visibility(False)
        self.api_key_entry.set_placeholder_text("Leave blank for local Ollama / LM Studio")
        self.api_key_entry.set_text(str(self.cfg.get("api_key") or ""))
        grid.attach(self.api_key_entry, 1, 3, 1, 1)

        grid.attach(self._lbl("Sarvam Key (optional)"), 0, 4, 1, 1)
        self.sarvam_key_entry = Gtk.Entry()
        self.sarvam_key_entry.set_visibility(False)
        self.sarvam_key_entry.set_placeholder_text("For Voice (saaras/bulbul), Clef & Memory when using another planner")
        self.sarvam_key_entry.set_text(str(self.cfg.get("sarvam_api_key") or ""))
        grid.attach(self.sarvam_key_entry, 1, 4, 1, 1)

        # Dedicated interactive Local AI Setup Panel (shown when Provider == "local")
        self.local_card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.local_card.get_style_context().add_class("wiz-card")
        self.local_card.set_no_show_all(True)

        l_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        l_title = Gtk.Label(label="LOCAL AI SETUP  (No API key required)")
        l_title.get_style_context().add_class("wiz-section")
        l_hdr.pack_start(l_title, False, False, 0)
        scan_btn = Gtk.Button(label="Scan Servers & Models")
        scan_btn.get_style_context().add_class("chip")
        scan_btn.connect("clicked", lambda _b: self._scan_local_backends())
        l_hdr.pack_end(scan_btn, False, False, 0)
        self.local_card.pack_start(l_hdr, False, False, 0)

        preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        for backend in LOCAL_BACKENDS:
            b = Gtk.Button(label=f"{backend['name']} (:{backend['port']})")
            b.get_style_context().add_class("chip")
            b.connect("clicked", lambda _btn, bk=backend: self._select_local_backend(bk))
            preset_row.pack_start(b, False, False, 0)
        self.local_card.pack_start(preset_row, False, False, 0)

        self.local_status_lbl = Gtk.Label(label="Pick a backend above or click Scan Servers & Models.")
        self.local_status_lbl.set_line_wrap(True)
        self.local_status_lbl.set_halign(Gtk.Align.START)
        self.local_status_lbl.get_style_context().add_class("muted")
        self.local_card.pack_start(self.local_status_lbl, False, False, 0)

        helper_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        inst_btn = Gtk.Button(label="Install Ollama")
        inst_btn.get_style_context().add_class("secondary")
        inst_btn.connect("clicked", lambda _b: self._run_in_terminal("curl -fsSL https://ollama.com/install.sh | sh"))
        serve_btn = Gtk.Button(label="Start Ollama")
        serve_btn.get_style_context().add_class("secondary")
        serve_btn.connect("clicked", lambda _b: self._run_in_terminal("ollama serve"))
        pull_btn = Gtk.Button(label="Pull gemma3:4b (vision)")
        pull_btn.get_style_context().add_class("secondary")
        pull_btn.connect("clicked", lambda _b: self._run_in_terminal("ollama pull gemma3:4b"))
        helper_row.pack_start(inst_btn, False, False, 0)
        helper_row.pack_start(serve_btn, False, False, 0)
        helper_row.pack_start(pull_btn, False, False, 0)
        self.local_card.pack_start(helper_row, False, False, 0)
        box.pack_start(self.local_card, False, False, 0)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        test_btn = Gtk.Button(label="Test Connection")
        test_btn.get_style_context().add_class("secondary")
        test_btn.connect("clicked", self._on_test_connection)
        row.pack_start(test_btn, False, False, 0)
        note = Gtk.Label(label=f"Stored privately at {CONFIG_PATH} (mode 0600)")
        note.get_style_context().add_class("muted")
        row.pack_start(note, False, False, 0)
        box.pack_start(row, False, False, 4)

        self._update_local_card_visibility(self.cfg.get("provider", "sarvam"))
        return box

    def _update_local_card_visibility(self, pid: str) -> None:
        if pid == "local":
            self.local_card.set_no_show_all(False)
            self.local_card.show_all()
            self._scan_local_backends()
        else:
            self.local_card.hide()
            self.local_card.set_no_show_all(True)

    def _select_local_backend(self, backend: dict[str, Any]) -> None:
        self.base_url_entry.set_text(backend["base_url"])
        self.model_combo.remove_all()
        for m in backend.get("models", []):
            self.model_combo.append_text(m)
        if backend.get("models"):
            self.model_entry.set_text(backend["models"][0])
        self.local_status_lbl.set_text(
            f"Selected {backend['name']} ({backend['base_url']}). Click Scan or Test Connection."
        )

    def _scan_local_backends(self) -> None:
        self.local_status_lbl.set_text("Scanning local ports (11434, 1234, 8080, 8000)...")

        def _work() -> None:
            results = detect_local_backends()

            def _apply() -> bool:
                parts = []
                running_any = None
                for bk in results:
                    if bk["running"]:
                        n = len(bk["detected_models"])
                        parts.append(f"✓ {bk['name']} RUNNING ({n} models)")
                        if running_any is None:
                            running_any = bk
                    elif bk["installed"]:
                        parts.append(f"• {bk['name']} installed (stopped)")
                    else:
                        parts.append(f"✗ {bk['name']} not installed")
                if running_any is not None:
                    self.base_url_entry.set_text(running_any["base_url"])
                    if running_any["detected_models"]:
                        self.model_combo.remove_all()
                        for m in running_any["detected_models"]:
                            self.model_combo.append_text(m)
                        self.model_entry.set_text(running_any["detected_models"][0])
                self.local_status_lbl.set_text("  |  ".join(parts))
                return False

            GLib.idle_add(_apply)

        threading.Thread(target=_work, daemon=True).start()

    @staticmethod
    def _run_in_terminal(cmd: str) -> None:
        subprocess.Popen(
            ["foot", "-e", "bash", "-lc", f"{cmd}; echo ''; read -rp 'Done. Press Enter to close...'"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    def _populate_models(self, pid: str, current_model: str = "") -> None:
        self.model_combo.remove_all()
        meta = PROVIDER_PRESETS.get(pid, {})
        for m in meta.get("models", []):
            self.model_combo.append_text(m)
        self.model_entry.set_text(current_model or meta.get("default_model", ""))

    def _on_provider_changed(self, combo: Gtk.ComboBoxText) -> None:
        pid = combo.get_active_id() or "sarvam"
        meta = PROVIDER_PRESETS.get(pid, {})
        self.base_url_entry.set_text(meta.get("base_url", ""))
        self._populate_models(pid, meta.get("default_model", ""))
        self._update_local_card_visibility(pid)

    def _collect_provider_cfg(self) -> dict[str, Any]:
        pid = self.provider_combo.get_active_id() or "sarvam"
        api_key = self.api_key_entry.get_text().strip()
        sarvam_key = self.sarvam_key_entry.get_text().strip()
        if pid == "sarvam" and api_key and not sarvam_key:
            sarvam_key = api_key
        return {
            "provider": pid,
            "base_url": self.base_url_entry.get_text().strip(),
            "model": self.model_entry.get_text().strip(),
            "api_key": api_key,
            "sarvam_api_key": sarvam_key,
        }

    def _on_test_connection(self, _btn: Gtk.Button) -> None:
        snap = dict(self.cfg)
        snap.update(self._collect_provider_cfg())
        self.test_status.set_text("Testing connection...")
        self.test_status.get_style_context().remove_class("ok-text")
        self.test_status.get_style_context().remove_class("err-text")

        def _worker() -> None:
            ok, msg = test_connection(snap)

            def _upd() -> bool:
                self.test_status.set_text(("✓ " if ok else "✗ ") + msg)
                self.test_status.get_style_context().add_class("ok-text" if ok else "err-text")
                return False

            GLib.idle_add(_upd)

        threading.Thread(target=_worker, daemon=True).start()

    # ── Tab 2: External CLI Agents ───────────────────────────────────────
    def _build_agents_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(12)
        box.set_margin_start(6)
        box.set_margin_end(6)

        info = Gtk.Label(
            label="Enable external coding/task agents VaakPilot can delegate heavy work to (detected automatically on your machine):"
        )
        info.set_line_wrap(True)
        info.get_style_context().add_class("muted")
        info.set_halign(Gtk.Align.START)
        box.pack_start(info, False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.agents_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        scrolled.add(self.agents_list_box)
        box.pack_start(scrolled, True, True, 0)
        self._agent_widgets: list[tuple[dict[str, Any], Gtk.CheckButton, Gtk.Entry]] = []
        self._rebuild_agents_list()

        # Add custom CLI agent row
        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.custom_agent_name = Gtk.Entry()
        self.custom_agent_name.set_placeholder_text("Custom agent name")
        self.custom_agent_cmd = Gtk.Entry()
        self.custom_agent_cmd.set_placeholder_text("Command template, e.g. myagent {prompt}")
        add_btn = Gtk.Button(label="+ Add")
        add_btn.get_style_context().add_class("secondary")
        add_btn.connect("clicked", self._on_add_custom_agent)
        add_row.pack_start(self.custom_agent_name, False, False, 0)
        add_row.pack_start(self.custom_agent_cmd, True, True, 0)
        add_row.pack_start(add_btn, False, False, 0)
        box.pack_start(add_row, False, False, 0)
        return box

    def _rebuild_agents_list(self) -> None:
        for child in self.agents_list_box.get_children():
            self.agents_list_box.remove(child)
        self._agent_widgets.clear()
        for agent in self.agent_rows:
            card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            card.get_style_context().add_class("wiz-card")
            chk = Gtk.CheckButton(label=str(agent.get("name", agent.get("id", "agent"))))
            chk.set_active(bool(agent.get("enabled", False)))
            status_lbl = Gtk.Label(label="✓ Found" if agent.get("installed") else "Not installed")
            status_lbl.get_style_context().add_class("ok-text" if agent.get("installed") else "muted")
            cmd_entry = Gtk.Entry()
            cmd_entry.set_text(str(agent.get("cmd_template", "")))
            cmd_entry.set_hexpand(True)
            card.pack_start(chk, False, False, 0)
            card.pack_start(status_lbl, False, False, 0)
            card.pack_start(cmd_entry, True, True, 0)
            self.agents_list_box.pack_start(card, False, False, 0)
            self._agent_widgets.append((agent, chk, cmd_entry))
        self.agents_list_box.show_all()

    def _on_add_custom_agent(self, _btn: Gtk.Button) -> None:
        name = self.custom_agent_name.get_text().strip()
        cmd = self.custom_agent_cmd.get_text().strip()
        if not name or not cmd:
            return
        aid = name.lower().replace(" ", "_")
        self.agent_rows.append(
            {"id": aid, "name": name, "bin": cmd.split()[0], "installed": True, "enabled": True, "cmd_template": cmd}
        )
        self.custom_agent_name.set_text("")
        self.custom_agent_cmd.set_text("")
        self._rebuild_agents_list()

    # ── Tab 3: MCP Servers ───────────────────────────────────────────────
    def _build_mcp_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.set_margin_top(12)
        box.set_margin_start(6)
        box.set_margin_end(6)

        info = Gtk.Label(
            label="Connect stdio MCP servers so VaakPilot can call external tools alongside desktop clicks & typing:"
        )
        info.set_line_wrap(True)
        info.get_style_context().add_class("muted")
        info.set_halign(Gtk.Align.START)
        box.pack_start(info, False, False, 0)

        presets = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        p1 = Gtk.Button(label="+ Sarvam API MCP")
        p1.get_style_context().add_class("chip")
        p1.connect("clicked", lambda _b: self._add_mcp_entry("sarvam", "uvx", "sarvam-mcp"))
        p2 = Gtk.Button(label="+ Filesystem MCP")
        p2.get_style_context().add_class("chip")
        p2.connect("clicked", lambda _b: self._add_mcp_entry("fs", "npx", "-y @modelcontextprotocol/server-filesystem ~"))
        presets.pack_start(p1, False, False, 0)
        presets.pack_start(p2, False, False, 0)
        box.pack_start(presets, False, False, 0)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.mcp_list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        scrolled.add(self.mcp_list_box)
        box.pack_start(scrolled, True, True, 0)
        self._mcp_widgets: list[tuple[dict[str, Any], Gtk.CheckButton]] = []
        self._rebuild_mcp_list()

        add_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.mcp_name_entry = Gtk.Entry()
        self.mcp_name_entry.set_placeholder_text("name")
        self.mcp_name_entry.set_width_chars(10)
        self.mcp_cmd_entry = Gtk.Entry()
        self.mcp_cmd_entry.set_placeholder_text("command (e.g. uvx)")
        self.mcp_args_entry = Gtk.Entry()
        self.mcp_args_entry.set_placeholder_text("args (e.g. sarvam-mcp)")
        add_btn = Gtk.Button(label="+ Add")
        add_btn.get_style_context().add_class("secondary")
        add_btn.connect("clicked", self._on_add_custom_mcp)
        add_row.pack_start(self.mcp_name_entry, False, False, 0)
        add_row.pack_start(self.mcp_cmd_entry, False, False, 0)
        add_row.pack_start(self.mcp_args_entry, True, True, 0)
        add_row.pack_start(add_btn, False, False, 0)
        box.pack_start(add_row, False, False, 0)
        return box

    def _add_mcp_entry(self, name: str, command: str, args: str) -> None:
        if any(s.get("name") == name for s in self.mcp_rows):
            return
        self.mcp_rows.append({"name": name, "command": command, "args": args, "enabled": True})
        self._rebuild_mcp_list()

    def _on_add_custom_mcp(self, _btn: Gtk.Button) -> None:
        name = self.mcp_name_entry.get_text().strip()
        cmd = self.mcp_cmd_entry.get_text().strip()
        args = self.mcp_args_entry.get_text().strip()
        if not name or not cmd:
            return
        self._add_mcp_entry(name, cmd, args)
        self.mcp_name_entry.set_text("")
        self.mcp_cmd_entry.set_text("")
        self.mcp_args_entry.set_text("")

    def _remove_mcp(self, target: dict[str, Any]) -> None:
        self.mcp_rows = [s for s in self.mcp_rows if s is not target]
        self._rebuild_mcp_list()

    def _rebuild_mcp_list(self) -> None:
        for child in self.mcp_list_box.get_children():
            self.mcp_list_box.remove(child)
        self._mcp_widgets.clear()
        if not self.mcp_rows:
            empty = Gtk.Label(label="No MCP servers added yet (optional — click a preset above or add your own).")
            empty.get_style_context().add_class("muted")
            empty.set_halign(Gtk.Align.START)
            self.mcp_list_box.pack_start(empty, False, False, 0)
        for srv in self.mcp_rows:
            card = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            card.get_style_context().add_class("wiz-card")
            chk = Gtk.CheckButton(label=f"{srv.get('name')}  →  {srv.get('command')} {srv.get('args', '')}")
            chk.set_active(bool(srv.get("enabled", True)))
            rm = Gtk.Button(label="×")
            rm.get_style_context().add_class("secondary")
            rm.connect("clicked", lambda _b, s=srv: self._remove_mcp(s))
            card.pack_start(chk, True, True, 0)
            card.pack_end(rm, False, False, 0)
            self.mcp_list_box.pack_start(card, False, False, 0)
            self._mcp_widgets.append((srv, chk))
        self.mcp_list_box.show_all()

    # ── Tab 4: Voice & Safety Preferences ────────────────────────────────
    def _build_prefs_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(14)
        box.set_margin_start(6)
        box.set_margin_end(6)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.pack_start(self._lbl("Default Language"), False, False, 0)
        self.lang_combo = Gtk.ComboBoxText()
        for code in ("Auto", "TE", "HI", "TA", "EN"):
            self.lang_combo.append(code, code)
        self.lang_combo.set_active_id(str(self.cfg.get("lang", "Auto")))
        row.pack_start(self.lang_combo, False, False, 0)
        row.pack_start(self._lbl("Steps (0 = Auto per prompt)"), False, False, 0)
        self.steps_spin = Gtk.SpinButton.new_with_range(0, 100, 1)
        self.steps_spin.set_value(int(self.cfg.get("max_steps", 0)))
        row.pack_start(self.steps_spin, False, False, 0)
        box.pack_start(row, False, False, 0)

        self.chk_live = Gtk.CheckButton(label="Start in LIVE mode (executes clicks & typing immediately)")
        self.chk_live.set_active(bool(self.cfg.get("live_mode", True)))
        self.chk_speak = Gtk.CheckButton(label="Enable spoken feedback via Sarvam bulbul:v4-flash")
        self.chk_speak.set_active(bool(self.cfg.get("speak", True)))
        self.chk_reticle = Gtk.CheckButton(label="Show glowing click-through target reticle on screen")
        self.chk_reticle.set_active(bool(self.cfg.get("show_reticle", True)))
        self.chk_mem = Gtk.CheckButton(label="Enable semantic workflow memory (embeddinggemma-2)")
        self.chk_mem.set_active(bool(self.cfg.get("use_memory", True)))
        for c in (self.chk_live, self.chk_speak, self.chk_reticle, self.chk_mem):
            box.pack_start(c, False, False, 0)
        return box

    @staticmethod
    def _lbl(text: str) -> Gtk.Label:
        lbl = Gtk.Label(label=text)
        lbl.set_halign(Gtk.Align.START)
        lbl.get_style_context().add_class("wiz-section")
        return lbl

    def _on_save(self, _btn: Gtk.Button) -> None:
        self.cfg.update(self._collect_provider_cfg())
        agents_out = []
        for agent, chk, cmd_entry in self._agent_widgets:
            updated = dict(agent)
            updated["enabled"] = chk.get_active()
            updated["cmd_template"] = cmd_entry.get_text().strip()
            agents_out.append(updated)
        self.cfg["agents"] = agents_out

        mcp_out = []
        for srv, chk in self._mcp_widgets:
            updated = dict(srv)
            updated["enabled"] = chk.get_active()
            mcp_out.append(updated)
        self.cfg["mcp_servers"] = mcp_out

        self.cfg["lang"] = self.lang_combo.get_active_id() or "Auto"
        self.cfg["max_steps"] = int(self.steps_spin.get_value())
        self.cfg["live_mode"] = self.chk_live.get_active()
        self.cfg["speak"] = self.chk_speak.get_active()
        self.cfg["show_reticle"] = self.chk_reticle.get_active()
        self.cfg["use_memory"] = self.chk_mem.get_active()
        self.cfg["configured"] = True

        save_settings(self.cfg)
        cb = self.on_done
        if cb:
            cb(self.cfg)
        self.destroy()


def main() -> int:
    win = SetupWizard(on_done=lambda _c: print(f"Saved config to {CONFIG_PATH}"))
    win.connect("destroy", lambda _w: Gtk.main_quit())
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

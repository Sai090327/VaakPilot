#!/usr/bin/env python3
"""VaakPilot — High-fidelity native Skydive/Freefall-style floating companion for Sway.

Zero browser, zero web server. Uses GTK3 + GtkLayerShell + Cairo:
- Animated living voice orb reacting live to mic amplitude (`saaras:v4` + VAD + keyterms)
- Click-through fullscreen targeting reticle (`reticle.py`) on the real Sway desktop
- Multi-step autonomous execution (`glm5.3-flash` / `gemma4` + `clef` safety gate)
- Semantic workflow memory (`embeddinggemma-2` via `memory.py`)
- Natural spoken replies (`bulbul:v4-flash` via `ffplay`)
- Collapsible frosted settings & task-history drawer (`≡`)
"""

from __future__ import annotations

import math
import sys
import threading
from typing import Any

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
import cairo  # noqa: E402
from gi.repository import Gdk, GLib, Gtk, GtkLayerShell  # noqa: E402

from agent import (  # noqa: E402
    LANG_SPEAKERS,
    NativeVoiceRecorder,
    VaakAgent,
    detect_script_lang,
    load_env,
    load_recent_history,
    stop_speaking,
)
from memory import SemanticMemory  # noqa: E402
from reticle import ReticleOverlay  # noqa: E402
from settings import (  # noqa: E402
    PROVIDER_PRESETS,
    get_active_sarvam_key,
    get_enabled_agents,
    get_enabled_mcp_servers,
    load_settings,
    needs_first_run,
    save_settings,
)
from setup_wizard import SetupWizard  # noqa: E402
from uinput_kb import VirtualInput  # noqa: E402

CSS = b"""
window {
    background-color: transparent;
}
.root-box {
    background-color: transparent;
}
.status-pill {
    background-color: rgba(11, 15, 24, 0.90);
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 999px;
    padding: 6px 15px;
    color: #e8eef8;
    font-size: 12px;
    font-weight: 600;
}
.status-pill.risk {
    border-color: rgba(251, 113, 133, 0.78);
    color: #fecdd3;
}
.status-pill.done {
    border-color: rgba(52, 211, 153, 0.58);
    color: #a7f3d0;
}
.confirm-bar {
    background-color: rgba(38, 12, 20, 0.95);
    border: 1.5px solid rgba(251, 113, 133, 0.78);
    border-radius: 16px;
    padding: 9px 14px;
    color: #ffe4e6;
    font-size: 12px;
    font-weight: 600;
}
.drawer {
    background-color: rgba(12, 16, 26, 0.94);
    border: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: 18px;
    padding: 14px 16px;
    color: #dce5f4;
    font-size: 12px;
    min-width: 470px;
}
.drawer-title {
    color: #ff9c63;
    font-size: 11px;
    font-weight: 800;
    letter-spacing: 0.6px;
}
.hist-row {
    color: #b4c2d8;
    font-size: 11px;
}
.capsule {
    background-color: rgba(13, 17, 27, 0.92);
    border: 1.5px solid rgba(255, 255, 255, 0.17);
    border-radius: 999px;
    padding: 6px 10px 6px 8px;
    box-shadow: 0 20px 48px rgba(0, 0, 0, 0.58);
}
.capsule.busy {
    border-color: rgba(255, 107, 44, 0.82);
}
.capsule.listening {
    border-color: rgba(251, 113, 133, 0.85);
}
.capsule.speaking {
    border-color: rgba(52, 211, 153, 0.72);
}
entry.cmd-entry {
    background-color: transparent;
    border: none;
    box-shadow: none;
    color: #f6f8fc;
    font-size: 14px;
    caret-color: #ff6b2c;
    min-width: 360px;
    padding: 4px 8px;
}
combobox button.combo {
    background-image: none;
    background-color: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.13);
    border-radius: 999px;
    color: #e4ebf7;
    font-size: 11px;
    font-weight: 700;
    padding: 2px 8px;
    min-height: 26px;
}
button.mode-btn {
    border-radius: 999px;
    padding: 4px 11px;
    background-image: none;
    background-color: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.14);
    color: #c8d3e6;
    font-size: 11px;
    font-weight: 800;
}
button.mode-btn.live {
    background-color: rgba(255, 107, 44, 0.26);
    border-color: rgba(255, 107, 44, 0.82);
    color: #ffd7c2;
}
button.go-btn {
    border-radius: 999px;
    padding: 5px 15px;
    background-image: none;
    background-color: #f5f7fb;
    border: none;
    color: #0b0e16;
    font-size: 12px;
    font-weight: 800;
}
button.go-btn.stop {
    background-color: #f43f5e;
    color: #ffffff;
}
button.orb-btn {
    border-radius: 999px;
    min-width: 44px;
    min-height: 44px;
    padding: 0;
    margin: 0;
    background-image: none;
    background-color: transparent;
    border: none;
    box-shadow: none;
}
button.util-btn {
    border-radius: 999px;
    min-width: 32px;
    min-height: 32px;
    padding: 0 6px;
    background-image: none;
    background-color: rgba(255, 255, 255, 0.10);
    border: 1px solid rgba(255, 255, 255, 0.16);
    color: #f0f4fb;
    font-size: 14px;
    font-weight: 800;
}
button.util-btn:hover {
    background-color: rgba(255, 255, 255, 0.20);
    color: #ffffff;
}
button.confirm-cancel {
    border-radius: 999px;
    padding: 4px 12px;
    background-image: none;
    background-color: rgba(255, 255, 255, 0.10);
    border: 1px solid rgba(255, 255, 255, 0.20);
    color: #f5f7fb;
    font-size: 11px;
    font-weight: 700;
}
button.confirm-proceed {
    border-radius: 999px;
    padding: 4px 12px;
    background-image: none;
    background-color: #f43f5e;
    border: none;
    color: #ffffff;
    font-size: 11px;
    font-weight: 800;
}
button.clear-btn {
    border-radius: 8px;
    padding: 3px 9px;
    background-image: none;
    background-color: rgba(244, 63, 94, 0.16);
    border: 1px solid rgba(244, 63, 94, 0.45);
    color: #fda4af;
    font-size: 11px;
    font-weight: 700;
}
"""


class LivingOrb(Gtk.Button):
    """Clickable animated Cairo orb reacting to idle / listening / thinking / speaking / risk."""

    def __init__(self, on_click) -> None:
        super().__init__()
        self.set_relief(Gtk.ReliefStyle.NONE)
        self.set_focus_on_click(False)
        self.get_style_context().add_class("orb-btn")
        self.set_tooltip_text("Talk (saaras:v4, auto-stop on silence)")
        self.state = "idle"
        self.level = 0.0
        self._phase = 0.0

        self.area = Gtk.DrawingArea()
        self.area.set_size_request(44, 44)
        self.area.connect("draw", self._on_draw)
        self.add(self.area)

        self.connect("clicked", lambda _b: on_click())
        GLib.timeout_add(33, self._tick)

    def set_state(self, state: str) -> None:
        self.state = state

    def set_level(self, level: float) -> None:
        self.level = max(0.0, min(1.0, level))

    def _tick(self) -> bool:
        speed = 0.22 if self.state in ("thinking", "listening") else (0.16 if self.state == "speaking" else 0.06)
        self._phase += speed
        self.area.queue_draw()
        return True

    def _on_draw(self, _widget: Gtk.Widget, cr: cairo.Context) -> bool:
        w = self.area.get_allocated_width()
        h = self.area.get_allocated_height()
        cx, cy = w / 2.0, h / 2.0

        # Palette by state
        if self.state == "listening":
            c_hi, c_mid, c_lo = (1.0, 0.78, 0.84), (0.98, 0.30, 0.45), (0.55, 0.06, 0.18)
        elif self.state == "speaking":
            c_hi, c_mid, c_lo = (0.82, 1.0, 0.92), (0.20, 0.83, 0.60), (0.03, 0.36, 0.25)
        elif self.state == "risk":
            c_hi, c_mid, c_lo = (1.0, 0.82, 0.82), (0.96, 0.25, 0.37), (0.48, 0.05, 0.12)
        elif self.state == "thinking":
            c_hi, c_mid, c_lo = (1.0, 0.92, 0.78), (1.0, 0.56, 0.22), (0.72, 0.20, 0.05)
        else:
            c_hi, c_mid, c_lo = (1.0, 0.84, 0.72), (1.0, 0.42, 0.17), (0.52, 0.14, 0.04)

        breathe = (math.sin(self._phase) + 1.0) * 0.5
        amp = self.level * 5.0 if self.state == "listening" else (breathe * 1.8)
        base_r = 16.0 + min(3.8, amp * 0.65)

        # Outer soft glow
        glow = cairo.RadialGradient(cx, cy, base_r * 0.6, cx, cy, 22.0)
        glow.add_color_stop_rgba(0, c_mid[0], c_mid[1], c_mid[2], 0.48 if self.state != "idle" else 0.28)
        glow.add_color_stop_rgba(1, c_mid[0], c_mid[1], c_mid[2], 0.0)
        cr.set_source(glow)
        cr.arc(cx, cy, 22.0, 0, math.tau)
        cr.fill()

        # Core sphere gradient
        grad = cairo.RadialGradient(cx - 5, cy - 6, 1.5, cx, cy, base_r)
        grad.add_color_stop_rgba(0, c_hi[0], c_hi[1], c_hi[2], 1.0)
        grad.add_color_stop_rgba(0.46, c_mid[0], c_mid[1], c_mid[2], 1.0)
        grad.add_color_stop_rgba(1, c_lo[0], c_lo[1], c_lo[2], 1.0)
        cr.set_source(grad)
        cr.arc(cx, cy, base_r, 0, math.tau)
        cr.fill()

        # Thinking orbit arc
        if self.state == "thinking":
            cr.set_line_width(2.0)
            cr.set_source_rgba(1, 1, 1, 0.85)
            cr.arc(cx, cy, base_r + 2.8, self._phase * 2.1, self._phase * 2.1 + 1.6)
            cr.stroke()

        # Minimal mic glyph inside orb
        cr.set_source_rgba(1, 1, 1, 0.94)
        cr.set_line_width(1.7)
        cr.rectangle(cx - 2.3, cy - 5.5, 4.6, 7.2)
        cr.fill()
        cr.arc(cx, cy - 1.0, 5.2, 0.2, math.pi - 0.2)
        cr.stroke()
        cr.move_to(cx, cy + 4.3)
        cr.line_to(cx, cy + 6.9)
        cr.stroke()
        return False


class VaakPilotOverlay(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        load_env()
        self.cfg = load_settings()

        self.set_title("VaakPilot")
        self.set_decorated(False)
        self.set_app_paintable(True)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        provider = Gtk.CssProvider()
        provider.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_anchor(self, GtkLayerShell.Edge.BOTTOM, True)
        GtkLayerShell.set_margin(self, GtkLayerShell.Edge.BOTTOM, 24)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.ON_DEMAND)
        GtkLayerShell.set_namespace(self, "vaakpilot")

        self.busy = False
        self.recording = False
        self._hands_free = False
        self._cancel_listen = False
        self._speaking = False
        self._rearm_pending = False
        self.agent: VaakAgent | None = None
        self.recorder = NativeVoiceRecorder()
        self.vinput = VirtualInput()
        try:
            self.vinput.open()
        except Exception as exc:
            print(f"[VaakPilot] VirtualInput init warning: {exc}", flush=True)
        self.reticle = ReticleOverlay()
        self._confirm_event: threading.Event | None = None
        self._confirm_allowed = False

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        root.get_style_context().add_class("root-box")
        root.set_halign(Gtk.Align.CENTER)
        self.add(root)

        # Collapsible Settings & History Drawer (hidden by default)
        self.drawer = self._build_drawer()
        self.drawer.set_no_show_all(True)
        self.drawer.set_halign(Gtk.Align.CENTER)
        root.pack_start(self.drawer, False, False, 0)

        # Floating status pill (compact max width so long Telugu summaries never stretch fullscreen)
        self.status_label = Gtk.Label(label="")
        self.status_label.set_max_width_chars(62)
        self.status_label.set_line_wrap(True)
        self.status_label.set_line_wrap_mode(2)  # Pango.WrapMode.WORD_CHAR
        self.status_label.set_justify(Gtk.Justification.CENTER)
        self.status_label.get_style_context().add_class("status-pill")
        self.status_label.set_no_show_all(True)
        self.status_label.set_halign(Gtk.Align.CENTER)
        root.pack_start(self.status_label, False, False, 0)

        # Inline Clef safety confirmation bar
        self.confirm_bar = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self.confirm_bar.get_style_context().add_class("confirm-bar")
        self.confirm_bar.set_no_show_all(True)
        self.confirm_bar.set_halign(Gtk.Align.CENTER)
        self.confirm_label = Gtk.Label(label="")
        cancel_btn = Gtk.Button(label="Cancel (Esc)")
        cancel_btn.get_style_context().add_class("confirm-cancel")
        cancel_btn.connect("clicked", lambda _b: self._resolve_confirm(False))
        proceed_btn = Gtk.Button(label="Proceed")
        proceed_btn.get_style_context().add_class("confirm-proceed")
        proceed_btn.connect("clicked", lambda _b: self._resolve_confirm(True))
        self.confirm_bar.pack_start(self.confirm_label, False, False, 0)
        self.confirm_bar.pack_start(cancel_btn, False, False, 0)
        self.confirm_bar.pack_start(proceed_btn, False, False, 0)
        root.pack_start(self.confirm_bar, False, False, 0)

        # Main floating capsule
        self.capsule = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.capsule.get_style_context().add_class("capsule")
        root.pack_start(self.capsule, False, False, 0)

        self.orb = LivingOrb(self.on_mic_clicked)
        self.capsule.pack_start(self.orb, False, False, 0)

        self.entry = Gtk.Entry()
        self.entry.set_placeholder_text("Talk or type anything — Telugu, Hindi, Tamil, English...")
        self.entry.get_style_context().add_class("cmd-entry")
        self.entry.connect("activate", self.on_go_clicked)
        self.capsule.pack_start(self.entry, True, True, 0)

        self.lang_combo = Gtk.ComboBoxText()
        for code in LANG_SPEAKERS.keys():
            self.lang_combo.append(code, code)
        self.lang_combo.set_active_id(self.cfg["lang"])
        self.lang_combo.connect("changed", self._on_lang_changed)
        self.capsule.pack_start(self.lang_combo, False, False, 0)

        self.mode_btn = Gtk.Button(label="LIVE" if self.cfg["live_mode"] else "DRY")
        self.mode_btn.get_style_context().add_class("mode-btn")
        if self.cfg["live_mode"]:
            self.mode_btn.get_style_context().add_class("live")
        self.mode_btn.set_tooltip_text("Toggle LIVE vs DRY preview mode")
        self.mode_btn.connect("clicked", self.on_toggle_mode)
        self.capsule.pack_start(self.mode_btn, False, False, 0)

        self.go_btn = Gtk.Button(label="Go")
        self.go_btn.get_style_context().add_class("go-btn")
        self.go_btn.connect("clicked", self.on_go_clicked)
        self.capsule.pack_start(self.go_btn, False, False, 0)

        drawer_btn = Gtk.Button(label="Menu")
        drawer_btn.set_tooltip_text("Settings, Provider, Local AI, Agents, MCP & History")
        drawer_btn.get_style_context().add_class("util-btn")
        drawer_btn.connect("clicked", self.on_toggle_drawer)
        self.capsule.pack_start(drawer_btn, False, False, 0)

        quit_btn = Gtk.Button(label="X")
        quit_btn.set_tooltip_text("Quit VaakPilot")
        quit_btn.get_style_context().add_class("util-btn")
        quit_btn.connect("clicked", lambda _b: self.on_quit())
        self.capsule.pack_start(quit_btn, False, False, 0)

        self.connect("key-press-event", self.on_key_press)
        self.connect("destroy", lambda _w: self._cleanup_and_quit())
        self.show_all()
        GLib.idle_add(lambda: (self.entry.grab_focus(), False)[1])

    def _build_drawer(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.get_style_context().add_class("drawer")

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self.drawer_hdr_lbl = Gtk.Label(label=self._drawer_header_text())
        self.drawer_hdr_lbl.get_style_context().add_class("drawer-title")
        hdr.pack_start(self.drawer_hdr_lbl, False, False, 0)
        setup_btn = Gtk.Button(label="Setup Wizard")
        setup_btn.get_style_context().add_class("clear-btn")
        setup_btn.connect("clicked", lambda _b: self.open_setup_wizard())
        hdr.pack_end(setup_btn, False, False, 0)
        box.pack_start(hdr, False, False, 0)

        row1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row1.pack_start(Gtk.Label(label="Model:"), False, False, 0)
        self.model_combo = Gtk.ComboBoxText.new_with_entry()
        self.model_entry = self.model_combo.get_child()
        self._populate_drawer_models()
        self.model_combo.connect("changed", self._on_setting_changed)
        row1.pack_start(self.model_combo, False, False, 0)

        row1.pack_start(Gtk.Label(label="Steps (0=auto):"), False, False, 0)
        self.steps_spin = Gtk.SpinButton.new_with_range(0, 100, 1)
        self.steps_spin.set_value(int(self.cfg.get("max_steps", 0)))
        self.steps_spin.set_tooltip_text("0 = auto-adjust from prompt complexity (expands if progressing)")
        self.steps_spin.connect("value-changed", self._on_setting_changed)
        row1.pack_start(self.steps_spin, False, False, 0)

        clear_btn = Gtk.Button(label="Clear Memory")
        clear_btn.get_style_context().add_class("clear-btn")
        clear_btn.connect("clicked", self._on_clear_memory)
        row1.pack_end(clear_btn, False, False, 0)
        box.pack_start(row1, False, False, 0)

        row2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        self.chk_speak = Gtk.CheckButton(label="Voice replies (bulbul)")
        self.chk_speak.set_active(bool(self.cfg["speak"]))
        self.chk_speak.connect("toggled", self._on_setting_changed)
        self.chk_reticle = Gtk.CheckButton(label="Target reticle")
        self.chk_reticle.set_active(bool(self.cfg["show_reticle"]))
        self.chk_reticle.connect("toggled", self._on_setting_changed)
        self.chk_mem = Gtk.CheckButton(label="Memory (embeddinggemma-2)")
        self.chk_mem.set_active(bool(self.cfg["use_memory"]))
        self.chk_mem.connect("toggled", self._on_setting_changed)
        self.chk_always_listen = Gtk.CheckButton(label="Always listen (hands-free)")
        self.chk_always_listen.set_active(bool(self.cfg.get("always_listen", True)))
        self.chk_always_listen.connect("toggled", self._on_setting_changed)
        row2.pack_start(self.chk_speak, False, False, 0)
        row2.pack_start(self.chk_reticle, False, False, 0)
        row2.pack_start(self.chk_mem, False, False, 0)
        row2.pack_start(self.chk_always_listen, False, False, 0)
        box.pack_start(row2, False, False, 0)

        hist_title = Gtk.Label(label="RECENT RUNS")
        hist_title.get_style_context().add_class("drawer-title")
        hist_title.set_halign(Gtk.Align.START)
        box.pack_start(hist_title, False, False, 0)

        self.hist_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        box.pack_start(self.hist_box, False, False, 0)
        self._refresh_history()
        return box

    def _refresh_history(self) -> None:
        for child in self.hist_box.get_children():
            self.hist_box.remove(child)
        rows = load_recent_history(limit=4)
        if not rows:
            empty = Gtk.Label(label="No runs yet — speak or type a task.")
            empty.get_style_context().add_class("hist-row")
            empty.set_halign(Gtk.Align.START)
            self.hist_box.pack_start(empty, False, False, 0)
        else:
            for item in rows:
                txt = f"• [{item.get('status', '?')}] {str(item.get('goal', ''))[:44]} ({item.get('steps', 0)} steps, {item.get('duration_s', 0)}s)"
                lbl = Gtk.Label(label=txt)
                lbl.get_style_context().add_class("hist-row")
                lbl.set_halign(Gtk.Align.START)
                self.hist_box.pack_start(lbl, False, False, 0)
        self.hist_box.show_all()

    def _on_lang_changed(self, combo: Gtk.ComboBoxText) -> None:
        self.cfg["lang"] = combo.get_active_id() or "Auto"
        save_settings(self.cfg)

    def _drawer_header_text(self) -> str:
        prov = str(self.cfg.get("provider", "sarvam")).upper()
        n_agents = len(get_enabled_agents(self.cfg))
        n_mcp = len(get_enabled_mcp_servers(self.cfg))
        return f"{prov}  ·  {n_agents} AGENT(S)  ·  {n_mcp} MCP"

    def _populate_drawer_models(self) -> None:
        self.model_combo.remove_all()
        pid = str(self.cfg.get("provider", "sarvam"))
        for m in PROVIDER_PRESETS.get(pid, {}).get("models", []):
            self.model_combo.append_text(m)
        self.model_entry.set_text(str(self.cfg.get("model", "glm5.3-flash")))

    def open_setup_wizard(self) -> None:
        self.drawer.hide()

        def _applied(new_cfg: dict[str, Any]) -> None:
            self.cfg = new_cfg
            self.drawer_hdr_lbl.set_text(self._drawer_header_text())
            self._populate_drawer_models()
            self.lang_combo.set_active_id(str(self.cfg.get("lang", "Auto")))
            self.chk_speak.set_active(bool(self.cfg.get("speak", True)))
            self.chk_reticle.set_active(bool(self.cfg.get("show_reticle", True)))
            self.chk_mem.set_active(bool(self.cfg.get("use_memory", True)))
            self.chk_always_listen.set_active(bool(self.cfg.get("always_listen", True)))
            self._set_status(
                f"Configured: {self.cfg.get('provider')} / {self.cfg.get('model')} ({len(get_enabled_agents(self.cfg))} agents, {len(get_enabled_mcp_servers(self.cfg))} MCP)",
                "done",
            )

        SetupWizard(existing_cfg=self.cfg, on_done=_applied)

    def _on_setting_changed(self, _widget: Gtk.Widget) -> None:
        model_txt = self.model_entry.get_text().strip()
        if model_txt:
            self.cfg["model"] = model_txt
        self.cfg["speak"] = self.chk_speak.get_active()
        self.cfg["show_reticle"] = self.chk_reticle.get_active()
        self.cfg["use_memory"] = self.chk_mem.get_active()
        self.cfg["always_listen"] = self.chk_always_listen.get_active()
        if not self.cfg["always_listen"]:
            self._hands_free = False
        self.cfg["max_steps"] = int(self.steps_spin.get_value())
        save_settings(self.cfg)

    def _on_clear_memory(self, _btn: Gtk.Button) -> None:
        SemanticMemory(api_key=get_active_sarvam_key(self.cfg)).clear()
        self._set_status("Semantic workflow memory cleared.", "done")

    def on_toggle_drawer(self, _btn: Gtk.Button) -> None:
        if self.drawer.get_visible():
            self.drawer.hide()
            self.drawer.set_no_show_all(True)
        else:
            self._refresh_history()
            self.drawer.set_no_show_all(False)
            self.drawer.show_all()

    def _set_status(self, text: str, kind: str = "") -> None:
        def _upd() -> bool:
            ctx = self.status_label.get_style_context()
            ctx.remove_class("risk")
            ctx.remove_class("done")
            if kind:
                ctx.add_class(kind)
            if text:
                self.status_label.set_text(text)
                self.status_label.show()
            else:
                self.status_label.hide()
            return False

        GLib.idle_add(_upd)

    def _set_orb_state(self, state: str) -> None:
        def _upd() -> bool:
            self.orb.set_state(state)
            ctx = self.capsule.get_style_context()
            for cls in ("busy", "listening", "speaking"):
                ctx.remove_class(cls)
            if state == "thinking":
                ctx.add_class("busy")
            elif state in ("listening", "risk"):
                ctx.add_class("listening")
            elif state == "speaking":
                ctx.add_class("speaking")
            return False

        GLib.idle_add(_upd)

    def _set_busy(self, busy: bool) -> None:
        def _upd() -> bool:
            self.busy = busy
            if busy:
                self.go_btn.set_label("Stop")
                self.go_btn.get_style_context().add_class("stop")
                self.drawer.hide()
            else:
                self.go_btn.set_label("Go")
                self.go_btn.get_style_context().remove_class("stop")
                self.confirm_bar.hide()
                self._refresh_history()
            return False

        GLib.idle_add(_upd)

    def _ask_confirm(self, plan: dict, risk_p: float) -> bool:
        ev = threading.Event()
        self._confirm_event = ev
        self._confirm_allowed = False
        self._set_orb_state("risk")

        def _show() -> bool:
            self.confirm_label.set_text(
                f"Risky (clef {risk_p:.2f}): {plan.get('action')} -> {plan.get('target')}"
            )
            self.confirm_bar.set_no_show_all(False)
            self.confirm_bar.show_all()
            return False

        GLib.idle_add(_show)
        ev.wait()
        self._confirm_event = None
        return self._confirm_allowed

    def _resolve_confirm(self, allow: bool) -> None:
        self._confirm_allowed = allow
        self.confirm_bar.hide()
        self.confirm_bar.set_no_show_all(True)
        if self._confirm_event is not None:
            self._confirm_event.set()

    def on_key_press(self, _widget: Gtk.Widget, event: Gdk.EventKey) -> bool:
        if event.keyval == Gdk.KEY_Escape:
            if self._confirm_event is not None:
                self._resolve_confirm(False)
                return True
            if self.busy and self.agent is not None:
                self._hands_free = False
                self._rearm_pending = False
                self.agent.stop()
                self._set_status("Stopped (Esc).")
                return True
            if self.recording:
                self._hands_free = False
                self._cancel_listen = True
                self.recorder.stop()
                self._set_status("Mic paused (Esc). Click orb to listen again.")
                return True
            if self.drawer.get_visible():
                self.drawer.hide()
                return True
        return False

    def on_toggle_mode(self, _btn: Gtk.Button) -> None:
        self.cfg["live_mode"] = not self.cfg["live_mode"]
        save_settings(self.cfg)
        if self.cfg["live_mode"]:
            self.mode_btn.set_label("LIVE")
            self.mode_btn.get_style_context().add_class("live")
            self._set_status("LIVE mode ON — VaakPilot executes actions directly (Esc stops anytime).")
        else:
            self.mode_btn.set_label("DRY")
            self.mode_btn.get_style_context().remove_class("live")
            self._set_status("DRY mode — shows targeting reticle & moves cursor only.")

    def on_mic_clicked(self) -> None:
        # Allow clicking the orb while busy to interrupt the previous task & start a new voice command immediately!
        if self.busy and self.agent is not None:
            self.agent.stop()
            stop_speaking()
            if self._confirm_event is not None:
                self._resolve_confirm(False)
            self._set_status("Interrupted — listening for your new command...")
            self.busy = False
        if self.recording:
            # Clicking orb while actively listening: stop hands-free & cancel if silent, or send now
            self._cancel_listen = False
            self.recorder.stop()
            return

        stop_speaking()
        self._cancel_listen = False
        self._rearm_pending = False
        self._hands_free = bool(self.cfg.get("always_listen", True))
        self._begin_listen()

    def _begin_listen(self) -> None:
        if self.recording or self.busy:
            return
        self.recording = True
        self._set_orb_state("listening")
        silence_s = float(self.cfg.get("silence_seconds", 2.6))
        if silence_s < 1.8:
            silence_s = 2.6
        self._set_status(
            f"Listening{' (hands-free)' if self._hands_free else ''}... speak freely ({silence_s:.1f}s pause sends)"
        )
        lang = self.cfg["lang"]

        def _listen_worker() -> None:
            try:
                transcript, ms = self.recorder.listen_until_silence(
                    lang,
                    silence_seconds=silence_s,
                    on_state=lambda s: self._set_status(s),
                    on_level=lambda lv: GLib.idle_add(lambda v=lv: (self.orb.set_level(v), False)[1]),
                )
                detected_lang = self.recorder.last_detected_lang or detect_script_lang(transcript, lang)

                def _done() -> bool:
                    self.recording = False
                    self.orb.set_level(0.0)
                    if self._cancel_listen:
                        self._cancel_listen = False
                        self._set_orb_state("idle")
                        return False
                    if transcript:
                        self.entry.set_text(transcript)
                        self._set_status(f"Heard ({ms}ms): {transcript[:90]}")
                        self._start_task(transcript, lang_override=detected_lang if lang == "Auto" else None)
                    elif self._hands_free and not self.busy:
                        # Idle recycle: stay continuously listening until user speaks or presses Esc
                        GLib.timeout_add(350, lambda: (self._begin_listen() if self._hands_free and not self.busy and not self.recording else None, False)[1])
                    else:
                        self._set_orb_state("idle")
                        self._set_status("Didn't hear speech — click the orb and speak.")
                    return False

                GLib.idle_add(_done)
            except Exception as exc:
                err_msg = str(exc)

                def _err() -> bool:
                    self.recording = False
                    self.orb.set_level(0.0)
                    self._hands_free = False
                    self._set_orb_state("idle")
                    self._set_status(f"Mic error: {err_msg}", "risk")
                    return False

                GLib.idle_add(_err)

        threading.Thread(target=_listen_worker, daemon=True).start()

    def _schedule_rearm(self, delay_ms: int = 700) -> None:
        if not (self._hands_free and bool(self.cfg.get("always_listen", True))):
            return
        if self._rearm_pending:
            return
        self._rearm_pending = True

        def _fire() -> bool:
            self._rearm_pending = False
            if self.busy or self.recording or self._speaking or not self._hands_free:
                if self._speaking and self._hands_free and not self.busy:
                    self._schedule_rearm(450)
                return False
            self._begin_listen()
            return False

        GLib.timeout_add(delay_ms, _fire)

    def on_go_clicked(self, _widget: Gtk.Widget) -> None:
        if self.busy and self.agent is not None:
            self.agent.stop()
            if self._confirm_event is not None:
                self._resolve_confirm(False)
            self._set_status("Stopping...")
            return
        goal = self.entry.get_text().strip()
        if not goal:
            self._set_status("Type a command or click the orange mic orb to speak.")
            return
        self._start_task(goal)

    def _start_task(self, goal: str, lang_override: str | None = None) -> None:
        self._set_busy(True)
        self._set_orb_state("thinking")
        run_cfg = dict(self.cfg)
        if lang_override and lang_override in LANG_SPEAKERS:
            run_cfg["lang"] = lang_override
        self.agent = VaakAgent(cfg=run_cfg, vinput=self.vinput)
        live = bool(self.cfg["live_mode"])
        show_reticle = bool(self.cfg["show_reticle"])

        def hide_for_os() -> None:
            def _h() -> bool:
                GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.NONE)
                self.reticle.hide_now()
                self.hide()
                return False
            GLib.idle_add(_h)

        def show_after_os() -> None:
            def _s() -> bool:
                self.show()
                GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.ON_DEMAND)
                return False
            GLib.idle_add(_s)

        def on_target(px: int, py: int, label: str, risk_p: float) -> None:
            if show_reticle:
                self.reticle.flash(px, py, label, risk_p, duration_ms=520 if live else 900)

        def on_step_meta(meta: dict[str, Any]) -> None:
            if meta["risk_p"] >= 0.5:
                self._set_orb_state("risk")
            else:
                self._set_orb_state("thinking")

        def on_status_smart(msg: str) -> None:
            kind = "done" if msg.startswith("Done") else ("risk" if "Risky" in msg or "Error" in msg else "")
            self._set_status(msg, kind)

        def _on_speaking(flag: bool) -> None:
            self._speaking = flag
            self._set_orb_state("speaking" if flag else "idle")
            if not flag and not self.busy:
                GLib.idle_add(lambda: (self._schedule_rearm(500), False)[1])

        def _worker() -> None:
            assert self.agent is not None
            try:
                self.agent.run_task(
                    goal,
                    live=live,
                    max_steps=int(self.cfg.get("max_steps", 0)),
                    on_status=on_status_smart,
                    on_step_meta=on_step_meta,
                    on_target=on_target,
                    on_speaking=_on_speaking,
                    before_capture=hide_for_os,
                    after_capture=show_after_os,
                    before_action=hide_for_os,
                    after_action=show_after_os,
                    confirm_risk=self._ask_confirm,
                )
            except Exception as exc:
                print(f"[VaakPilot ERROR] {type(exc).__name__}: {exc}", flush=True)
                self._set_status(f"Error: {exc}", "risk")
            finally:
                show_after_os()
                self._set_orb_state("idle")
                self._set_busy(False)
                if self._hands_free and not self._speaking:
                    GLib.idle_add(lambda: (self._schedule_rearm(800), False)[1])

        threading.Thread(target=_worker, daemon=True).start()

    def _cleanup_and_quit(self) -> None:
        self.vinput.close()
        Gtk.main_quit()

    def on_quit(self) -> None:
        if self.agent is not None:
            self.agent.stop()
        self.reticle.hide_now()
        self._cleanup_and_quit()


def main() -> int:
    force_setup = "--setup" in sys.argv
    if force_setup or needs_first_run():
        launched = {"ok": False}

        def _launch_overlay(_cfg: dict[str, Any]) -> None:
            launched["ok"] = True
            win = VaakPilotOverlay()
            win.present()

        wiz = SetupWizard(on_done=_launch_overlay)
        wiz.connect("destroy", lambda _w: None if launched["ok"] else Gtk.main_quit())
        Gtk.main()
        return 0

    win = VaakPilotOverlay()
    win.present()
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

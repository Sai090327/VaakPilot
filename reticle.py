#!/usr/bin/env python3
"""VaakPilot click-through full-screen targeting reticle overlay for Sway (Wayland).

Draws a brief animated glowing crosshair + label directly on top of the real
desktop where VaakPilot is about to click, using Cairo with an empty input region
so mouse clicks pass right through untouched.
"""

from __future__ import annotations

import math

import gi

gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
import cairo  # noqa: E402
from gi.repository import Gdk, GLib, Gtk, GtkLayerShell  # noqa: E402


class ReticleOverlay(Gtk.Window):
    """Non-interactive fullscreen layer-shell window for animated click previews."""

    def __init__(self) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.set_decorated(False)
        self.set_app_paintable(True)
        self.set_accept_focus(False)
        self.set_focus_on_map(False)

        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual is not None:
            self.set_visual(visual)

        GtkLayerShell.init_for_window(self)
        GtkLayerShell.set_layer(self, GtkLayerShell.Layer.OVERLAY)
        GtkLayerShell.set_keyboard_mode(self, GtkLayerShell.KeyboardMode.NONE)
        GtkLayerShell.set_exclusive_zone(self, -1)
        GtkLayerShell.set_namespace(self, "vaakpilot-reticle")
        for edge in (
            GtkLayerShell.Edge.TOP,
            GtkLayerShell.Edge.BOTTOM,
            GtkLayerShell.Edge.LEFT,
            GtkLayerShell.Edge.RIGHT,
        ):
            GtkLayerShell.set_anchor(self, edge, True)

        self._tx = 0.0
        self._ty = 0.0
        self._label = ""
        self._risk = 0.0
        self._phase = 0.0
        self._anim_id: int | None = None
        self._hide_id: int | None = None

        self.area = Gtk.DrawingArea()
        self.area.connect("draw", self._on_draw)
        self.add(self.area)

        self.connect("realize", self._make_click_through)

    def _make_click_through(self, _widget: Gtk.Widget) -> None:
        # Empty input region ensures clicks ALWAYS pass straight through to the OS app
        region = cairo.Region()
        self.input_shape_combine_region(region)
        if self.get_window() is not None:
            self.get_window().input_shape_combine_region(region, 0, 0)

    def flash(self, x: int, y: int, label: str = "", risk_p: float = 0.0, duration_ms: int = 620) -> None:
        """Show animated glowing crosshair at (x, y) on the real desktop, then auto-hide."""
        def _start() -> bool:
            if self._hide_id is not None:
                GLib.source_remove(self._hide_id)
                self._hide_id = None
            if self._anim_id is not None:
                GLib.source_remove(self._anim_id)
                self._anim_id = None

            self._tx = float(x)
            self._ty = float(y)
            self._label = label[:40]
            self._risk = risk_p
            self._phase = 0.0
            self.show_all()
            self._make_click_through(self)
            self._anim_id = GLib.timeout_add(16, self._tick)
            self._hide_id = GLib.timeout_add(duration_ms, self._stop)
            return False

        GLib.idle_add(_start)

    def hide_now(self) -> None:
        def _h() -> bool:
            self._stop()
            return False

        GLib.idle_add(_h)

    def _tick(self) -> bool:
        self._phase += 0.09
        self.area.queue_draw()
        return True

    def _stop(self) -> bool:
        if self._anim_id is not None:
            GLib.source_remove(self._anim_id)
            self._anim_id = None
        self._hide_id = None
        self.hide()
        return False

    def _on_draw(self, _widget: Gtk.Widget, cr: cairo.Context) -> bool:
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.set_operator(cairo.OPERATOR_OVER)

        x, y = self._tx, self._ty
        risky = self._risk >= 0.5
        r, g, b = (0.98, 0.35, 0.45) if risky else (1.0, 0.42, 0.17)

        # Expanding halo ring
        pulse = (math.sin(self._phase * 1.8) + 1.0) * 0.5
        halo_r = 28.0 + 18.0 * pulse
        cr.set_source_rgba(r, g, b, 0.16 * (1.0 - 0.5 * pulse))
        cr.arc(x, y, halo_r, 0, math.tau)
        cr.fill()
        cr.set_line_width(2.5)
        cr.set_source_rgba(r, g, b, 0.85 * (1.0 - 0.35 * pulse))
        cr.arc(x, y, halo_r, 0, math.tau)
        cr.stroke()

        # Inner crisp target ring + center dot
        cr.set_line_width(2.2)
        cr.set_source_rgba(1, 1, 1, 0.95)
        cr.arc(x, y, 12.0, 0, math.tau)
        cr.stroke()
        cr.set_source_rgba(r, g, b, 1.0)
        cr.arc(x, y, 4.0, 0, math.tau)
        cr.fill()

        # Crosshair ticks
        cr.set_line_width(2.5)
        for dx1, dy1, dx2, dy2 in (
            (-42, 0, -18, 0),
            (18, 0, 42, 0),
            (0, -42, 0, -18),
            (0, 18, 0, 42),
        ):
            cr.move_to(x + dx1, y + dy1)
            cr.line_to(x + dx2, y + dy2)
            cr.stroke()

        # Compact floating label pill
        if self._label:
            cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(13.0)
            ext = cr.text_extents(self._label)
            pw = ext.width + 20
            ph = 26
            alloc = self.get_allocation()
            px = max(12.0, min(alloc.width - pw - 12.0, x - pw / 2))
            py = y + 36 if y + 36 + ph < alloc.height - 12 else y - 36 - ph

            rad = 8.0
            cr.new_sub_path()
            cr.arc(px + pw - rad, py + rad, rad, -math.pi / 2, 0)
            cr.arc(px + pw - rad, py + ph - rad, rad, 0, math.pi / 2)
            cr.arc(px + rad, py + ph - rad, rad, math.pi / 2, math.pi)
            cr.arc(px + rad, py + rad, rad, math.pi, 3 * math.pi / 2)
            cr.close_path()
            cr.set_source_rgba(0.05, 0.07, 0.11, 0.92)
            cr.fill_preserve()
            cr.set_source_rgba(r, g, b, 0.95)
            cr.set_line_width(1.6)
            cr.stroke()

            cr.set_source_rgba(1, 1, 1, 0.98)
            cr.move_to(px + 10, py + 17.5)
            cr.show_text(self._label)

        return False

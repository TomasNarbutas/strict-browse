"""Multi-monitor gate layout for Wayland (one fullscreen window per output)."""

from __future__ import annotations

import time

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, GLib, Gtk  # noqa: E402


def gdk_monitors(display: Gdk.Display | None = None) -> list[Gdk.Monitor]:
    display = display or Gdk.Display.get_default()
    if display is None:
        return []
    model = display.get_monitors()
    return [model.get_item(i) for i in range(model.get_n_items())]


def wait_for_monitors(display: Gdk.Display | None = None, timeout: float = 15.0) -> list[Gdk.Monitor]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        monitors = gdk_monitors(display)
        if monitors:
            return monitors
        time.sleep(0.1)
    return gdk_monitors(display)


def fullscreen_on_monitor(window: Gtk.Window, monitor: Gdk.Monitor | None) -> None:
    if monitor is not None:
        geometry = monitor.get_geometry()
        window.set_default_size(geometry.width, geometry.height)
    fullscreen_fn = getattr(window, "fullscreen_on_monitor", None)
    if monitor is not None and callable(fullscreen_fn):
        fullscreen_fn(monitor)
        return
    window.fullscreen()


def _prepare_window(window: Gtk.Window) -> None:
    window.set_decorated(False)
    window.set_deletable(False)
    window.set_resizable(False)


def _make_overlay(app: Gtk.Application, monitor: Gdk.Monitor) -> Gtk.Window:
    window = Gtk.Window(application=app)
    _prepare_window(window)
    window.set_can_focus(False)
    window.add_css_class("overlay")
    box = Gtk.Box()
    box.set_vexpand(True)
    box.set_hexpand(True)
    box.add_css_class("overlay-bg")
    window.set_child(box)
    window.present()
    fullscreen_on_monitor(window, monitor)
    return window


def _create_layout(app: Gtk.Application, gate_window: Gtk.Window, overlays: list[Gtk.Window]) -> list[Gtk.Window]:
    monitors = gdk_monitors()
    if not monitors:
        return overlays

    for overlay in overlays:
        overlay.close()

    overlays = [_make_overlay(app, monitor) for monitor in monitors[1:]]
    _prepare_window(gate_window)
    gate_window.present()
    fullscreen_on_monitor(gate_window, monitors[0])
    gate_window.present()
    return overlays


def _refresh_layout(app: Gtk.Application, gate_window: Gtk.Window, overlays: list[Gtk.Window]) -> None:
    monitors = gdk_monitors()
    if not monitors:
        return
    needed = len(monitors) - 1
    while len(overlays) > needed:
        overlays.pop().close()
    while len(overlays) < needed:
        overlays.append(_make_overlay(app, monitors[len(overlays) + 1]))
    for overlay, monitor in zip(overlays, monitors[1:]):
        fullscreen_on_monitor(overlay, monitor)
    fullscreen_on_monitor(gate_window, monitors[0])
    gate_window.present()


def setup_multi_monitor_gate(app: Gtk.Application, gate_window: Gtk.Window) -> list[Gtk.Window]:
    wait_for_monitors(timeout=15.0)
    overlays = _create_layout(app, gate_window, [])

    def retry(_user_data: object | None = None) -> bool:
        _refresh_layout(app, gate_window, overlays)
        return False

    for delay_ms in (250, 500, 1000, 2000, 3000):
        GLib.timeout_add(delay_ms, retry)
    return overlays

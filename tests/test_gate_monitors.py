import unittest
from unittest.mock import patch

from strict_browse.gate import monitors


class Window:
    def __init__(self):
        self.closed = False

    def close(self):
        self.closed = True

    def present(self):
        pass

    def set_decorated(self, *_args): pass
    def set_deletable(self, *_args): pass
    def set_resizable(self, *_args): pass


class Monitor:
    pass


def install_display(test, current):
    test.enterContext(patch.object(monitors, "gdk_monitors", lambda: current[:]))
    test.enterContext(patch.object(monitors, "wait_for_monitors", lambda **_kwargs: current[:]))
    callbacks = []
    test.enterContext(patch.object(monitors.GLib, "timeout_add", lambda _delay, fn: callbacks.append(fn)))
    created = []

    def make_overlay(_app, monitor):
        window = Window()
        window.monitor = monitor
        created.append(window)
        return window

    test.enterContext(patch.object(monitors, "_make_overlay", make_overlay))
    fullscreen_calls = []
    test.enterContext(patch.object(monitors, "fullscreen_on_monitor", lambda *args: fullscreen_calls.append(args)))
    return callbacks, created, fullscreen_calls


class GateMonitorTests(unittest.TestCase):
    def test_one_monitor_has_no_overlay(self):
        current = [Monitor()]
        _callbacks, created, fullscreen_calls = install_display(self, current)
        gate = Window()
        overlays = monitors.setup_multi_monitor_gate(object(), gate)
        self.assertEqual(overlays, [])
        self.assertEqual(created, [])
        self.assertIn((gate, current[0]), fullscreen_calls)

    def test_two_monitors_have_one_overlay(self):
        current = [Monitor(), Monitor()]
        _callbacks, created, _fullscreen_calls = install_display(self, current)
        overlays = monitors.setup_multi_monitor_gate(object(), Window())
        self.assertEqual(overlays, created)
        self.assertEqual(len(overlays), 1)


    def test_startup_retry_reconciles_overlay_collection_in_place(self):
        current = [Monitor()]
        callbacks, created, _fullscreen_calls = install_display(self, current)
        overlays = monitors.setup_multi_monitor_gate(object(), Window())
        identity = id(overlays)

        current.append(Monitor())
        callbacks[0](None)
        self.assertEqual(id(overlays), identity)
        self.assertEqual(len(overlays), 1)
        late_overlay = overlays[0]

        current.pop()
        callbacks[1](None)
        self.assertEqual(id(overlays), identity)
        self.assertEqual(overlays, [])
        self.assertTrue(late_overlay.closed)
        self.assertEqual(len(created), 1)

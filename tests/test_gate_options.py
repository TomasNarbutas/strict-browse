import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from strict_browse.common.config import simple_block_config
from strict_browse.gate.app import GateApp
from strict_browse.gate.client import RetryAfter


class PickerBox:
    def __init__(self, **_kwargs):
        self.children = []

    def set_valign(self, *_args):
        pass

    def set_halign(self, *_args):
        pass

    def append(self, child):
        self.children.append(child)


class PickerButton:
    def __init__(self, *, label):
        self.label = label
        self.callback = None
        self.callback_args = ()
        self.css_classes = []

    def set_size_request(self, *_args):
        pass

    def set_tooltip_text(self, *_args):
        pass

    def add_css_class(self, name):
        self.css_classes.append(name)

    def connect(self, _signal, callback, *args):
        self.callback = callback
        self.callback_args = args

    def click(self):
        self.callback(self, *self.callback_args)


class ModePickerRoutingTests(unittest.TestCase):
    def show_picker(self, laptop):
        gate = Mock()
        gate._show_mode_picker = lambda: GateApp._show_mode_picker(gate)
        buttons = []

        def make_button(*, label):
            button = PickerButton(label=label)
            buttons.append(button)
            return button

        gtk = SimpleNamespace(
            Box=PickerBox,
            Button=make_button,
            Align=SimpleNamespace(CENTER="center"),
            Orientation=SimpleNamespace(VERTICAL="vertical"),
        )
        with patch("strict_browse.gate.app.Gtk", gtk), patch(
            "strict_browse.gate.app.is_laptop_profile", return_value=laptop
        ):
            GateApp._show_mode_picker(gate)
        return gate, {button.label: button for button in buttons}

    def test_laptop_has_only_free_strict_lockdown_and_routes_clicks(self):
        gate, buttons = self.show_picker(laptop=True)

        self.assertEqual(set(buttons), {"Free browsing mode", "Simple Block", "LOCKDOWN"})
        buttons["Free browsing mode"].click()
        gate._on_free.assert_called_once()
        buttons["Simple Block"].click()
        gate._on_simple_block.assert_called_once()
        buttons["LOCKDOWN"].click()
        gate._show_lockdown_setup.assert_called_once()
        self.assertIn("mode-option", buttons["Free browsing mode"].css_classes)
        self.assertIn("mode-option", buttons["Simple Block"].css_classes)
        self.assertIn("mode-option", buttons["LOCKDOWN"].css_classes)

    def test_desktop_keeps_all_existing_choices_and_routes_clicks(self):
        gate, buttons = self.show_picker(laptop=False)

        self.assertEqual(set(buttons), {
            "Free browsing mode", "Strict working mode", "Simple block",
            "Youtube whitelist", "LOCKDOWN",
        })
        buttons["Free browsing mode"].click()
        gate._on_free.assert_called_once()
        buttons["Strict working mode"].click()
        gate._show_strict_config.assert_called_once()
        buttons["Simple block"].click()
        gate._on_simple_block.assert_called_once()
        buttons["Youtube whitelist"].click()
        gate._on_youtube_whitelist.assert_called_once()
        buttons["LOCKDOWN"].click()
        gate._show_lockdown_setup.assert_called_once()


class StrictOptionsTests(unittest.TestCase):
    def test_simple_block_retry_cancel_returns_to_picker_without_strict_page(self):
        gate = Mock()
        gate.stack.get_child_by_name.return_value = None
        gate.stack.get_visible_child_name.return_value = None
        gate._free_return_page = None
        gate._pending_strict = simple_block_config()
        GateApp._on_free_nevermind(gate)
        gate._show_mode_picker.assert_called_once()
        self.assertIsNone(gate._pending_strict)

    def test_youtube_whitelist_applies_without_local_countdown(self) -> None:
        gate = Mock()
        gate._apply_strict_config.side_effect = lambda config: GateApp._apply_strict_config(gate, config)

        GateApp._on_youtube_whitelist(gate)

        config = gate.client.apply_strict.call_args.args[0]
        self.assertEqual(config.mode, "strict")
        self.assertEqual(config.list_type, "blacklist")
        self.assertTrue(config.youtube_curation)
        self.assertFalse(config.youtube_playback)
        gate._show_free_countdown.assert_not_called()
        gate._quit.assert_called_once()

    def test_added_blacklist_restriction_applies_immediately(self) -> None:
        gate = Mock()
        gate._list_type = "blacklist"
        gate._bl_entries = [
            Mock(get_text=Mock(return_value=domain))
            for domain in [*simple_block_config().domains, "example.com"]
        ]
        gate.youtube_protection.get_active.return_value = True
        gate.family_dns.get_active.return_value = True

        GateApp._on_continue(gate)

        gate._apply_strict_config.assert_called_once()
        gate._show_free_countdown.assert_not_called()

    def test_removed_baseline_or_unchecked_protection_is_sent_to_enforcer(self) -> None:
        baseline = simple_block_config().domains
        for domains, youtube, family in (
            (baseline[1:], True, True),
            (baseline, False, True),
            (baseline, True, False),
        ):
            with self.subTest(domains=domains, youtube=youtube, family=family):
                gate = Mock()
                gate._list_type = "blacklist"
                gate._bl_entries = [
                    Mock(get_text=Mock(return_value=domain)) for domain in domains
                ]
                gate.youtube_protection.get_active.return_value = youtube
                gate.family_dns.get_active.return_value = family

                GateApp._on_continue(gate)

                gate._show_free_countdown.assert_not_called()
                gate._apply_strict_config.assert_called_once()
                config = gate._apply_strict_config.call_args.args[0]
                self.assertEqual(config.youtube_protection, youtube)
                self.assertEqual(config.family_dns, family)

    def test_strict_countdown_starts_only_on_server_retry(self) -> None:
        gate = Mock()
        config = simple_block_config()
        gate.client.apply_strict.side_effect = RetryAfter(23)
        GateApp._apply_strict_config(gate, config)
        gate._show_free_countdown.assert_called_once_with(23)
        self.assertEqual(gate._pending_strict, config)
        gate._quit.assert_not_called()

    def test_tick_displays_server_time_instead_of_decrementing(self) -> None:
        gate = Mock()
        gate._pending_strict = None
        gate.client.apply_free.side_effect = RetryAfter(41)
        self.assertTrue(GateApp._on_free_tick(gate))
        gate._free_countdown_message.assert_called_once_with(41)
        gate._quit.assert_not_called()

    def test_tick_quits_only_after_server_success(self) -> None:
        gate = Mock()
        gate._pending_strict = None
        self.assertFalse(GateApp._on_free_tick(gate))
        gate.client.apply_free.assert_called_once()
        gate._quit.assert_called_once()


if __name__ == "__main__":
    unittest.main()

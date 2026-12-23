#!/usr/bin/env python3
"""GTK4 login gate for strict-browse."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
import re
import subprocess
import sys
import threading

import gi

gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gdk, GLib, Gtk  # noqa: E402

from strict_browse.common.config import BrowseConfig, simple_block_config, youtube_whitelist_config
from strict_browse.common.domains import normalize_domain_list
from strict_browse.common.folders import load_folders, new_folder, remove_folder, save_folders, upsert_folder
from strict_browse.common.paths import is_laptop_profile
from strict_browse.gate.client import GateClient, RetryAfter
from strict_browse.gate.cosmic_shortcuts import install as install_cosmic_shortcuts
from strict_browse.gate.cosmic_shortcuts import restore as restore_cosmic_shortcuts
from strict_browse.gate.monitors import setup_multi_monitor_gate
from strict_browse.enforcer.api import request
from strict_browse.enforcer.session import GateError


CSS = """
window.gate { background-color: white; }
.gate-root { color: #17212b; background-color: white; }
window.overlay { background-color: white; }
.overlay-bg { background-color: white; }
.panel-title { font-size: 18px; font-weight: bold; padding: 8px; }
.panel-inactive { opacity: 0.55; }
.continue-btn { background-color: #b8e6b8; font-weight: bold; }
.lockdown-title { font-size: 48px; font-weight: bold; letter-spacing: 4px; }
.lockdown-countdown { font-size: 28px; }
.danger-btn { background-color: #e6b8b8; }
.mode-option {
  color: #17212b;
  background-color: #e8f1fa;
  background-image: none;
  text-shadow: none;
  border: 1px solid #7892aa;
  border-radius: 12px;
  font-weight: 700;
}
.mode-option:hover { color: #102033; background-color: #c9def1; }
.mode-option:focus-visible { outline: 3px solid #1769aa; outline-offset: 3px; }
.mode-option.danger-btn { color: #521a1a; background-color: #f2c8c8; border-color: #a64c4c; }
.mode-option.danger-btn:hover { color: #421111; background-color: #e9aaaa; }
.mode-option.danger-btn:focus-visible { outline-color: #a52c2c; }
"""


class FolderDialog(Adw.Window):
    def __init__(
        self,
        parent: Gtk.Window,
        folder: dict | None = None,
        on_done: Callable[["FolderDialog"], None] | None = None,
    ) -> None:
        super().__init__(transient_for=parent, modal=True, title="Folder")
        self.set_default_size(440, 420)
        self.result: dict | None = None
        self._on_done = on_done
        self._domain_entries: list[Gtk.Entry] = []

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.set_margin_top(16)
        box.set_margin_bottom(16)
        box.set_margin_start(16)
        box.set_margin_end(16)
        self.set_content(box)

        box.append(Gtk.Label(label="Folder name", halign=Gtk.Align.START))
        self.name_entry = Gtk.Entry()
        if folder:
            self.name_entry.set_text(folder.get("name", ""))
        box.append(self.name_entry)

        box.append(Gtk.Label(label="Sites in folder", halign=Gtk.Align.START))
        self.domain_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.append(self.domain_list)

        add_btn = Gtk.Button(label="+ Add site")
        add_btn.connect("clicked", lambda *_: self._add_domain_row(""))
        box.append(add_btn)

        domains = folder.get("domains", []) if folder else [""]
        if not domains:
            domains = [""]
        for domain in domains:
            self._add_domain_row(domain)

        actions = Gtk.Box(spacing=8)
        actions.set_halign(Gtk.Align.END)
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: self.close())
        save = Gtk.Button(label="Save")
        save.add_css_class("suggested-action")
        save.connect("clicked", self._on_save)
        actions.append(cancel)
        actions.append(save)
        box.append(actions)

    def _add_domain_row(self, value: str) -> None:
        entry = Gtk.Entry(text=value)
        self.domain_list.append(entry)
        self._domain_entries.append(entry)

    def _on_save(self, *_args) -> None:
        name = self.name_entry.get_text().strip()
        if not name:
            self._alert("Enter a folder name.")
            return
        raw = [e.get_text() for e in self._domain_entries if e.get_text().strip()]
        domains = normalize_domain_list(raw)
        if not domains:
            self._alert("Add at least one valid domain.")
            return
        if len(domains) != len([r for r in raw if r.strip()]):
            self._alert("One or more domains are invalid.")
            return
        self.result = {"name": name, "domains": domains}
        if self._on_done is not None:
            self._on_done(self)
        self.close()

    def _alert(self, message: str) -> None:
        dialog = Adw.MessageDialog(heading="Invalid folder", body=message, transient_for=self)
        dialog.add_response("ok", "OK")
        dialog.set_default_response("ok")
        dialog.set_close_response("ok")
        dialog.connect("response", lambda *_: dialog.destroy())
        dialog.present()


class GateApp(Adw.Application):
    def __init__(self, *, removal_only: bool = False) -> None:
        app_id = "com.strictbrowse.youtube-list" if removal_only else "com.strictbrowse.gate"
        super().__init__(application_id=app_id)
        self.client = GateClient()
        self.overlays: list[Gtk.Window] = []
        self._list_type = "whitelist"
        self._wl_entries: list[Gtk.Entry] = []
        self._bl_entries: list[Gtk.Entry] = []
        self._folders: list[dict] = load_folders()
        self._free_timer_id: int | None = None
        self._free_countdown_label: Gtk.Label | None = None
        self._free_return_page: str | None = None
        self._lockdown_timer_id: int | None = None
        self._lockdown_countdown: Gtk.Label | None = None
        self.lockdown_only = False
        self.removal_only = removal_only
        self._pending_strict: BrowseConfig | None = None

    def _stack_show(self, widget: Gtk.Widget, name: str) -> None:
        existing = self.stack.get_child_by_name(name)
        if existing is not None:
            self.stack.remove(existing)
        self.stack.add_named(widget, name)
        self.stack.set_visible_child_name(name)

    def _show_youtube_list(self) -> None:
        if self.get_active_window() is not None:
            self.get_active_window().present()
            return
        self.window = Gtk.ApplicationWindow(
            application=self, title="Youtube whitelist", default_width=640, default_height=480,
        )
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        for side in ("top", "bottom", "start", "end"):
            getattr(box, f"set_margin_{side}")(16)
        box.append(Gtk.Label(label="Youtube whitelist", css_classes=["title-1"]))
        box.append(Gtk.Label(label="Saved videos can only be removed here.", wrap=True))
        self._youtube_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        scrolled = Gtk.ScrolledWindow(vexpand=True)
        scrolled.set_child(self._youtube_rows)
        box.append(scrolled)
        self.window.set_child(box)
        self.window.present()
        self._youtube_request()

    def _youtube_request(self, video_id: str | None = None) -> None:
        self._youtube_rows.set_sensitive(False)
        def worker() -> None:
            try:
                if video_id is not None:
                    removed = request("remove_youtube_whitelist", config={"video_id": video_id})
                    if not removed.get("ok"):
                        raise GateError(removed.get("error", "Could not remove video"))
                response = request("list_youtube_whitelist")
                if not response.get("ok"):
                    raise GateError(response.get("error", "Could not load Youtube whitelist"))
            except (GateError, OSError, ValueError) as exc:
                GLib.idle_add(self._youtube_error, str(exc))
                return
            GLib.idle_add(self._render_youtube_list, response.get("videos", []))
        threading.Thread(target=worker, daemon=True).start()

    def _youtube_error(self, message: str) -> bool:
        self._youtube_rows.set_sensitive(True)
        self._error(message)
        return False

    def _render_youtube_list(self, videos: list[dict[str, str]]) -> bool:
        child = self._youtube_rows.get_first_child()
        while child is not None:
            following = child.get_next_sibling()
            self._youtube_rows.remove(child)
            child = following
        for video in videos:
            video_id = video.get("video_id", "")
            if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
                continue
            title = video.get("title") or video_id
            url = f"https://www.youtube.com/watch?v={video_id}"
            row = Gtk.Box(spacing=12)
            details = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4, hexpand=True)
            details.append(Gtk.Label(label=title, wrap=True, selectable=True, xalign=0))
            details.append(Gtk.LinkButton(uri=url, label=url, halign=Gtk.Align.START))
            row.append(details)
            remove = Gtk.Button(label="Remove", valign=Gtk.Align.CENTER)
            remove.set_tooltip_text(f"Remove {title}")
            remove.update_property([Gtk.AccessibleProperty.LABEL], [f"Remove {title}"])
            remove.connect("clicked", lambda *_args, key=video_id: self._youtube_request(key))
            row.append(remove)
            self._youtube_rows.append(row)
        if self._youtube_rows.get_first_child() is None:
            self._youtube_rows.append(Gtk.Label(label="No saved videos."))
        self._youtube_rows.set_sensitive(True)
        return False

    def do_activate(self) -> None:
        if self.removal_only:
            if is_laptop_profile():
                self.quit()
                return
            self._show_youtube_list()
            return
        installed_shortcuts = install_cosmic_shortcuts()
        try:
            self._do_activate_impl()
        except Exception:
            if installed_shortcuts:
                restore_cosmic_shortcuts()
            import traceback
            from pathlib import Path

            log = Path.home() / ".local/state/strict-browse-gate.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text(traceback.format_exc())
            raise

    def _do_activate_impl(self) -> None:
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode())
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

        window = Gtk.ApplicationWindow(application=self)
        window.add_css_class("gate")
        self.window = window
        root = Gtk.Box()
        root.set_vexpand(True)
        root.set_hexpand(True)
        root.add_css_class("gate-root")
        self.stack = Gtk.Stack()
        self.stack.set_vexpand(True)
        self.stack.set_hexpand(True)
        root.append(self.stack)
        window.set_child(root)

        try:
            lockdown = self.client.get_lockdown()
        except GateError:
            lockdown = {"active": False}

        if lockdown.get("active"):
            try:
                self.client.open_lockdown()
            except GateError as exc:
                self._error(str(exc))
                return
            self._show_lockdown_screen()
        elif self.lockdown_only:
            try:
                self.client.open_lockdown()
            except GateError as exc:
                self._error(str(exc))
                return
            self._show_lockdown_setup()
        else:
            try:
                self.client.open()
            except GateError as exc:
                self._error(str(exc))
                return
            self._show_mode_picker()
        self.overlays = setup_multi_monitor_gate(self, window)

    def _show_mode_picker(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)
        laptop = is_laptop_profile()
        options = [
            ("Free browsing mode", self._on_free, None),
            (
                "Simple Block" if laptop else "Strict working mode",
                self._on_simple_block if laptop else lambda *_: self._show_strict_config(),
                None,
            ),
        ]
        if not laptop:
            options.extend([
                ("Simple block", self._on_simple_block, None),
                ("Youtube whitelist", self._on_youtube_whitelist, "curation"),
            ])
        options.append(("LOCKDOWN", lambda *_: self._show_lockdown_setup(), "danger-btn"))
        for label, callback, extra_class in options:
            button = Gtk.Button(label=label)
            button.set_size_request(320, 56)
            button.add_css_class("mode-option")
            if extra_class == "danger-btn":
                button.add_css_class("danger-btn")
            elif extra_class == "curation":
                button.set_tooltip_text(
                    "Curate saved YouTube videos without playback; baseline blocks stay active."
                )
            button.connect("clicked", callback)
            box.append(button)
        self._stack_show(box, "mode-picker")

    def _show_strict_config(self) -> None:
        try:
            self._show_strict_config_impl()
        except Exception:
            import traceback
            from pathlib import Path

            log = Path.home() / ".local/state/strict-browse-gate.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            with log.open("a") as fh:
                fh.write(traceback.format_exc())
            self._error("Could not open strict mode setup. See strict-browse-gate.log.")

    def _show_strict_config_impl(self) -> None:
        self._wl_entries.clear()
        self._bl_entries.clear()
        self._folders = load_folders()
        self._list_type = "whitelist"

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(24)
        root.set_margin_bottom(24)
        root.set_margin_start(24)
        root.set_margin_end(24)

        columns = Gtk.Box(spacing=16)
        columns.set_vexpand(True)
        columns.set_hexpand(True)

        self.wl_panel = self._build_list_panel("Whitelist", "whitelist")
        self.bl_panel = self._build_list_panel("Blacklist", "blacklist")
        folder_panel = self._build_folder_panel()

        columns.append(self.wl_panel)
        columns.append(self.bl_panel)
        columns.append(folder_panel)
        root.append(columns)

        protections = Gtk.Box(spacing=16)
        self.youtube_protection = Gtk.CheckButton(label="Youtube protection", active=True)
        self.family_dns = Gtk.CheckButton(label="Family DNS", active=True)
        protections.append(self.youtube_protection)
        protections.append(self.family_dns)
        root.append(protections)
        root.append(Gtk.Label(
            label="Extra restrictions apply immediately. Removing baseline blocks or unchecking a protection takes 60 seconds.",
            wrap=True,
        ))

        footer = Gtk.Box(spacing=12)
        back = Gtk.Button(label="← Back")
        back.connect("clicked", lambda *_: self._show_mode_picker())
        cont = Gtk.Button(label="CONTINUE →")
        cont.add_css_class("continue-btn")
        cont.connect("clicked", self._on_continue)
        footer.append(back)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        footer.append(spacer)
        footer.append(cont)
        root.append(footer)

        self._stack_show(root, "strict-config")
        for domain in normalize_domain_list(simple_block_config().domains):
            self._add_domain_row("blacklist", domain)
        self._select_list("whitelist")
        self._ensure_entry_row("whitelist")

    def _build_list_panel(self, title: str, list_type: str) -> Gtk.Box:
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        panel.set_size_request(280, 400)
        panel.set_hexpand(True)
        panel.add_css_class("panel")
        panel.list_type = list_type  # type: ignore[attr-defined]

        header = Gtk.Button(label=title)
        header.add_css_class("panel-title")
        header.connect("clicked", lambda *_: self._select_list(list_type))
        panel.append(header)

        scrolled = Gtk.ScrolledWindow(vexpand=True)
        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        scrolled.set_child(list_box)
        panel.append(scrolled)

        plus = Gtk.Button(label="+")
        plus.connect("clicked", lambda *_: self._add_domain_row(list_type))
        panel.append(plus)

        panel.list_box = list_box  # type: ignore[attr-defined]
        return panel

    def _build_folder_panel(self) -> Gtk.Box:
        panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        panel.set_size_request(280, 400)
        panel.set_hexpand(True)
        title = Gtk.Label(label="Folders")
        title.add_css_class("panel-title")
        panel.append(title)

        self.folder_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        scrolled = Gtk.ScrolledWindow(vexpand=True)
        scrolled.set_child(self.folder_box)
        panel.append(scrolled)

        add = Gtk.Button(label="+")
        add.connect("clicked", self._create_folder)
        panel.append(add)
        panel.append(Gtk.Label(label="Click a folder to add its sites to the active list"))
        self._render_folders()
        return panel

    def _render_folders(self) -> None:
        child = self.folder_box.get_first_child()
        while child is not None:
            next_child = child.get_next_sibling()
            self.folder_box.remove(child)
            child = next_child
        for folder in self._folders:
            row = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            row.set_margin_bottom(8)
            top = Gtk.Box(spacing=8)
            name_btn = Gtk.Button(label=folder.get("name", "Folder"))
            name_btn.set_hexpand(True)
            name_btn.connect("clicked", lambda *_f, f=folder: self._add_folder_domains(f))
            remove_btn = Gtk.Button(label="Remove")
            remove_btn.set_tooltip_text(f"Remove folder {folder.get('name', 'Folder')}")
            remove_btn.connect("clicked", lambda *_f, f=folder: self._remove_folder(f))
            top.append(name_btn)
            top.append(remove_btn)
            row.append(top)
            count = len(folder.get("domains", []))
            row.append(Gtk.Label(label=f"{count} site(s)", halign=Gtk.Align.START))
            row.append(Gtk.Label(
                label=", ".join(normalize_domain_list(folder.get("domains", []))),
                halign=Gtk.Align.START, wrap=True, selectable=True,
            ))
            self.folder_box.append(row)

    def _add_folder_domains(self, folder: dict) -> None:
        entries = self._wl_entries if self._list_type == "whitelist" else self._bl_entries
        existing = {e.get_text().strip().lower() for e in entries if e.get_text().strip()}
        for domain in folder.get("domains", []):
            if domain.lower() in existing:
                continue
            self._add_domain_row(self._list_type, domain)
            existing.add(domain.lower())

    def _create_folder(self, *_args) -> None:
        dialog = FolderDialog(self.window, on_done=self._after_folder_dialog)
        dialog.present()

    def _after_folder_dialog(self, dialog: FolderDialog) -> None:
        if dialog.result:
            folder = new_folder(dialog.result["name"], dialog.result["domains"])
            self._folders = upsert_folder(self._folders, folder)
            save_folders(self._folders)
            self._render_folders()

    def _remove_folder(self, folder: dict) -> None:
        self._folders = remove_folder(self._folders, folder["id"])
        save_folders(self._folders)
        self._render_folders()

    def _select_list(self, list_type: str) -> None:
        self._list_type = list_type
        if list_type == "whitelist":
            self.wl_panel.remove_css_class("panel-inactive")
            self.bl_panel.add_css_class("panel-inactive")
        else:
            self.bl_panel.remove_css_class("panel-inactive")
            self.wl_panel.add_css_class("panel-inactive")
        self._ensure_entry_row(list_type)

    def _entries_for(self, list_type: str) -> tuple[Gtk.Box, list[Gtk.Entry]]:
        if list_type == "whitelist":
            return self.wl_panel.list_box, self._wl_entries  # type: ignore[attr-defined]
        return self.bl_panel.list_box, self._bl_entries  # type: ignore[attr-defined]

    def _ensure_entry_row(self, list_type: str) -> None:
        _box, entries = self._entries_for(list_type)
        if not entries:
            self._add_domain_row(list_type)

    def _add_domain_row(self, list_type: str, value: str = "") -> None:
        list_box, entries = self._entries_for(list_type)
        entry = Gtk.Entry(text=value)
        entry.set_editable(not self.removal_only)
        focus_ctl = Gtk.EventControllerFocus()
        focus_ctl.connect("enter", lambda *_e, lt=list_type: self._select_list(lt))
        entry.add_controller(focus_ctl)
        row = Gtk.Box(spacing=6)
        entry.set_hexpand(True)
        row.append(entry)
        remove = Gtk.Button(label="Remove")
        remove.set_tooltip_text(f"Remove {value or 'domain'}")
        def remove_entry(*_args) -> None:
            entries.remove(entry)
            list_box.remove(row)
        remove.connect("clicked", remove_entry)
        row.append(remove)
        list_box.append(row)
        entries.append(entry)

    def _on_free(self, *_args) -> None:
        self._pending_strict = None
        self._finish_free_mode()

    def _free_countdown_message(self, seconds: int) -> str:
        unit = "second" if seconds == 1 else "seconds"
        if self._pending_strict is not None:
            return f"Reduced restrictions apply in {seconds} {unit}…"
        return f"Free browsing starts in {seconds} {unit}…"

    def _show_free_countdown(self, seconds: int) -> None:
        self._cancel_free_timer()
        self._free_return_page = self.stack.get_visible_child_name()

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)

        self._free_countdown_label = Gtk.Label(label=self._free_countdown_message(seconds))
        nevermind = Gtk.Button(label="Nevermind")
        nevermind.set_size_request(320, 56)
        nevermind.connect("clicked", self._on_free_nevermind)
        box.append(self._free_countdown_label)
        box.append(nevermind)
        self._stack_show(box, "free-countdown")

        self._free_timer_id = GLib.timeout_add_seconds(1, self._on_free_tick)

    def _on_free_tick(self) -> bool:
        try:
            if self._pending_strict is not None:
                self.client.apply_strict(self._pending_strict)
            else:
                self.client.apply_free()
        except RetryAfter as exc:
            if self._free_countdown_label is not None:
                self._free_countdown_label.set_text(self._free_countdown_message(exc.seconds))
            return True
        except GateError as exc:
            self._on_free_nevermind()
            self._error(str(exc))
            return False
        self._quit()
        return False

    def _on_free_nevermind(self, *_args) -> None:
        self._cancel_free_timer()
        self._free_countdown_label = None
        if self._pending_strict is not None:
            self._pending_strict = None
            if self._free_return_page:
                self.stack.set_visible_child_name(self._free_return_page)
            else:
                self._show_mode_picker()
            self._free_return_page = None
        else:
            self._show_mode_picker()

    def _cancel_free_timer(self) -> None:
        if self._free_timer_id is not None:
            GLib.source_remove(self._free_timer_id)
            self._free_timer_id = None

    def _finish_free_mode(self) -> None:
        try:
            self.client.apply_free()
        except RetryAfter as exc:
            self._show_free_countdown(exc.seconds)
            return
        except GateError as exc:
            self._error(str(exc))
            return
        self._quit()

    def _on_simple_block(self, *_args) -> None:
        self._apply_strict_config(simple_block_config())

    def _on_youtube_whitelist(self, *_args) -> None:
        self._apply_strict_config(youtube_whitelist_config())

    def _apply_strict_config(self, config: BrowseConfig) -> None:
        try:
            self.client.apply_strict(config)
        except RetryAfter as exc:
            self._pending_strict = config
            self._show_free_countdown(exc.seconds)
            return
        except GateError as exc:
            self._error(str(exc))
            return
        self._quit()

    def _on_continue(self, *_args) -> None:
        entries = self._wl_entries if self._list_type == "whitelist" else self._bl_entries
        raw = [e.get_text() for e in entries if e.get_text().strip()]
        domains = normalize_domain_list(raw)
        if not domains and self._list_type == "whitelist":
            self._error("Add at least one valid domain (e.g. google.com).")
            return
        if len(domains) != len([r for r in raw if r.strip()]):
            self._error("One or more entries are not valid domains.")
            return
        config = BrowseConfig(
            mode="strict", list_type=self._list_type, domains=domains,
            youtube_protection=self.youtube_protection.get_active(),
            family_dns=self.family_dns.get_active(),
        )
        self._apply_strict_config(config)

    def _show_lockdown_setup(self) -> None:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)

        box.append(Gtk.Label(label="Lockdown until"))

        date_box = Gtk.Box(spacing=8)
        self._lockdown_date = Gtk.Entry()
        self._lockdown_date.set_placeholder_text("YYYY/MM/DD")
        self._lockdown_date.set_width_chars(12)
        self._lockdown_time = Gtk.Entry()
        self._lockdown_time.set_placeholder_text("HH:MM")
        self._lockdown_time.set_width_chars(8)
        self._lockdown_date.connect("changed", self._update_lockdown_remaining)
        self._lockdown_time.connect("changed", self._update_lockdown_remaining)
        date_box.append(self._lockdown_date)
        date_box.append(self._lockdown_time)
        box.append(date_box)

        self._lockdown_remaining = Gtk.Label(label="Enter a valid future date and time")
        box.append(self._lockdown_remaining)

        footer = Gtk.Box(spacing=12)
        back = Gtk.Button(label="← Back")
        back.connect("clicked", self._on_lockdown_back)
        cont = Gtk.Button(label="CONTINUE →")
        cont.add_css_class("danger-btn")
        cont.connect("clicked", self._on_lockdown_continue)
        footer.append(back)
        spacer = Gtk.Box()
        spacer.set_hexpand(True)
        footer.append(spacer)
        footer.append(cont)
        box.append(footer)

        self._stack_show(box, "lockdown-setup")

    def _on_lockdown_back(self, *_args) -> None:
        if self.lockdown_only:
            self._quit()
        else:
            self._show_mode_picker()

    def _lockdown_target(self) -> datetime | None:
        try:
            target = datetime.strptime(
                f"{self._lockdown_date.get_text().strip()} {self._lockdown_time.get_text().strip()}",
                "%Y/%m/%d %H:%M",
            )
        except ValueError:
            return None
        if target <= datetime.now():
            return None
        return target

    def _update_lockdown_remaining(self, *_args) -> None:
        target = self._lockdown_target()
        if target is None:
            self._lockdown_remaining.set_text("Enter a valid future date and time")
            return
        seconds = (target - datetime.now()).total_seconds()
        hours, rem = divmod(seconds, 3600)
        minutes = rem / 60
        self._lockdown_remaining.set_text(f"Locked for {int(hours)} hours {int(minutes)} minutes")

    def _on_lockdown_continue(self, *_args) -> None:
        target = self._lockdown_target()
        if target is None:
            self._error("Enter a valid future date and time (YYYY/MM/DD HH:MM).")
            return
        try:
            self.client.apply_lockdown(target.isoformat())
        except GateError as exc:
            self._error(str(exc))
            return
        self._show_lockdown_screen()

    def _show_lockdown_screen(self) -> None:
        self._cancel_lockdown_timer()

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=24)
        box.set_valign(Gtk.Align.CENTER)
        box.set_halign(Gtk.Align.CENTER)

        title = Gtk.Label(label="LOCKDOWN")
        title.add_css_class("lockdown-title")
        self._lockdown_countdown = Gtk.Label(label="")
        self._lockdown_countdown.add_css_class("lockdown-countdown")

        poweroff = Gtk.Button(label="Turn off computer")
        poweroff.set_size_request(320, 56)
        poweroff.connect("clicked", self._on_poweroff)

        box.append(title)
        box.append(self._lockdown_countdown)
        box.append(Gtk.Label(label=""))
        box.append(poweroff)
        self._stack_show(box, "lockdown")

        self._on_lockdown_tick()
        self._lockdown_timer_id = GLib.timeout_add_seconds(1, self._on_lockdown_tick)

    def _on_lockdown_tick(self, *_args) -> bool:
        try:
            state = self.client.get_lockdown()
        except GateError:
            return True
        if not state.get("active"):
            self._cancel_lockdown_timer()
            try:
                self.client.release_lockdown()
            except GateError:
                pass
            try:
                self.client.open()
            except GateError:
                pass
            self._show_mode_picker()
            return False
        if self._lockdown_countdown is not None:
            self._lockdown_countdown.set_text(self._format_remaining(state["remaining"]))
        return True

    def _format_remaining(self, seconds: int) -> str:
        days, seconds = divmod(seconds, 86400)
        hours, seconds = divmod(seconds, 3600)
        minutes, secs = divmod(seconds, 60)
        prefix = f"{days}d " if days else ""
        return f"{prefix}{hours}h {minutes}m {secs}s remaining"

    def _on_poweroff(self, *_args) -> None:
        subprocess.run(["systemctl", "poweroff"], check=False)

    def _cancel_lockdown_timer(self) -> None:
        if self._lockdown_timer_id is not None:
            GLib.source_remove(self._lockdown_timer_id)
            self._lockdown_timer_id = None

    def _error(self, message: str) -> None:
        dialog = Adw.MessageDialog(heading="Error", body=message, transient_for=self.window)
        dialog.add_response("ok", "OK")
        dialog.set_default_response("ok")
        dialog.set_close_response("ok")
        dialog.present()

    def _quit(self) -> None:
        self._cancel_free_timer()
        self._cancel_lockdown_timer()
        restore_cosmic_shortcuts()
        for overlay in self.overlays:
            overlay.close()
        self.window.close()
        self.quit()


def main() -> int:
    app = GateApp(removal_only="--youtube-list" in sys.argv)
    app.lockdown_only = "--lockdown" in sys.argv
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

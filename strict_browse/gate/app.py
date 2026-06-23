#!/usr/bin/env python3
"""GTK4 login gate for strict-browse."""

from __future__ import annotations

import gi

gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Adw, Gdk, Gtk  # noqa: E402

from strict_browse.common.config import BrowseConfig, simple_block_config
from strict_browse.common.domains import normalize_domain_list
from strict_browse.common.folders import load_folders, new_folder, remove_folder, save_folders, upsert_folder
from strict_browse.gate.client import GateClient
from strict_browse.gate.cosmic_shortcuts import install as install_cosmic_shortcuts
from strict_browse.gate.cosmic_shortcuts import restore as restore_cosmic_shortcuts
from strict_browse.gate.monitors import setup_multi_monitor_gate
from strict_browse.enforcer.session import GateError


CSS = """
window.gate { background-color: white; }
.gate-root { background-color: white; }
window.overlay { background-color: white; }
.overlay-bg { background-color: white; }
.panel-title { font-size: 18px; font-weight: bold; padding: 8px; }
.panel-inactive { opacity: 0.55; }
.continue-btn { background-color: #b8e6b8; font-weight: bold; }
"""


class FolderDialog(Adw.Window):
    def __init__(self, parent: Gtk.Window, folder: dict | None = None) -> None:
        super().__init__(transient_for=parent, modal=True, title="Folder")
        self.set_default_size(440, 420)
        self.result: dict | None = None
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
        self.close()

    def _alert(self, message: str) -> None:
        dialog = Adw.MessageDialog(heading="Invalid folder", body=message, transient_for=self)
        dialog.add_response("ok", "OK")
        dialog.set_default_response("ok")
        dialog.set_close_response("ok")
        dialog.present()


class GateApp(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id="com.strictbrowse.gate")
        self.client = GateClient()
        self.overlays: list[Gtk.Window] = []
        self._list_type = "whitelist"
        self._wl_entries: list[Gtk.Entry] = []
        self._bl_entries: list[Gtk.Entry] = []
        self._folders: list[dict] = load_folders()

    def _stack_show(self, widget: Gtk.Widget, name: str) -> None:
        existing = self.stack.get_child_by_name(name)
        if existing is not None:
            self.stack.remove(existing)
        self.stack.add_named(widget, name)
        self.stack.set_visible_child_name(name)

    def do_activate(self) -> None:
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

        free_btn = Gtk.Button(label="Free browsing mode")
        free_btn.set_size_request(320, 56)
        free_btn.connect("clicked", self._on_free)
        strict_btn = Gtk.Button(label="Strict working mode")
        strict_btn.set_size_request(320, 56)
        strict_btn.connect("clicked", lambda *_: self._show_strict_config())
        simple_btn = Gtk.Button(label="Simple block")
        simple_btn.set_size_request(320, 56)
        simple_btn.connect("clicked", self._on_simple_block)
        box.append(free_btn)
        box.append(strict_btn)
        box.append(simple_btn)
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
            remove_btn = Gtk.Button(label="×")
            remove_btn.connect("clicked", lambda *_f, f=folder: self._remove_folder(f))
            top.append(name_btn)
            top.append(remove_btn)
            row.append(top)
            count = len(folder.get("domains", []))
            row.append(Gtk.Label(label=f"{count} site(s)", halign=Gtk.Align.START))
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
        dialog = FolderDialog(self.window)
        dialog.connect("destroy", lambda *_: self._after_folder_dialog(dialog))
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
        focus_ctl = Gtk.EventControllerFocus()
        focus_ctl.connect("enter", lambda *_e, lt=list_type: self._select_list(lt))
        entry.add_controller(focus_ctl)
        list_box.append(entry)
        entries.append(entry)

    def _on_free(self, *_args) -> None:
        try:
            self.client.apply_free()
        except GateError as exc:
            self._error(str(exc))
            return
        self._quit()

    def _on_simple_block(self, *_args) -> None:
        try:
            self.client.apply_strict(simple_block_config())
        except GateError as exc:
            self._error(str(exc))
            return
        self._quit()

    def _on_continue(self, *_args) -> None:
        entries = self._wl_entries if self._list_type == "whitelist" else self._bl_entries
        raw = [e.get_text() for e in entries if e.get_text().strip()]
        domains = normalize_domain_list(raw)
        if not domains:
            self._error("Add at least one valid domain (e.g. google.com).")
            return
        if len(domains) != len([r for r in raw if r.strip()]):
            self._error("One or more entries are not valid domains.")
            return
        config = BrowseConfig(mode="strict", list_type=self._list_type, domains=domains)
        try:
            self.client.apply_strict(config)
        except GateError as exc:
            self._error(str(exc))
            return
        self._quit()

    def _error(self, message: str) -> None:
        dialog = Adw.MessageDialog(heading="Error", body=message, transient_for=self.window)
        dialog.add_response("ok", "OK")
        dialog.set_default_response("ok")
        dialog.set_close_response("ok")
        dialog.present()

    def _quit(self) -> None:
        restore_cosmic_shortcuts()
        for overlay in self.overlays:
            overlay.close()
        self.window.close()
        self.quit()


def main() -> int:
    app = GateApp()
    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

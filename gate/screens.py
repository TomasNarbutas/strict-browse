"""Tkinter UI screens for strict-browse gate."""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox
from typing import Any, Callable

from domain_utils import normalize_domain_list
from folder_dialog import FolderDialog
from folders import load_folders, new_folder, remove_folder, save_folders, upsert_folder

BG = "#ffffff"
INACTIVE_BG = "#d9d9d9"
FOLDER_BG = "#f4f4f4"
BORDER = "#000000"
DROP_HIGHLIGHT = "#b8d4ff"
CONTINUE_BG = "#b8e6b8"
TEXT = "#000000"


class ModePickerScreen(tk.Frame):
    def __init__(self, master: tk.Misc, on_free: Callable[[], None], on_strict: Callable[[], None]):
        super().__init__(master, bg=BG)
        self.on_free = on_free
        self.on_strict = on_strict
        self._build()

    def _build(self) -> None:
        self.place(relx=0, rely=0, relwidth=1, relheight=1)

        btn_font = tkfont.Font(family="sans-serif", size=16)
        container = tk.Frame(self, bg=BG)
        container.place(relx=0.5, rely=0.5, anchor="center")

        tk.Button(
            container,
            text="Free browsing mode",
            font=btn_font,
            bg=BG,
            fg=TEXT,
            relief="solid",
            bd=2,
            highlightthickness=2,
            highlightbackground=BORDER,
            width=28,
            height=2,
            command=self.on_free,
        ).pack(pady=12)

        tk.Button(
            container,
            text="Strict working mode",
            font=btn_font,
            bg=BG,
            fg=TEXT,
            relief="solid",
            bd=2,
            highlightthickness=2,
            highlightbackground=BORDER,
            width=28,
            height=2,
            command=self.on_strict,
        ).pack(pady=12)


class StrictConfigScreen(tk.Frame):
    def __init__(
        self,
        master: tk.Misc,
        on_continue: Callable[[str, list[str]], None],
        on_back: Callable[[], None],
        initial_list_type: str = "whitelist",
    ):
        super().__init__(master, bg=BG)
        self.on_continue = on_continue
        self.on_back = on_back
        self.list_type = tk.StringVar(value=initial_list_type)
        self.whitelist_entries: list[tk.Entry] = []
        self.blacklist_entries: list[tk.Entry] = []
        self.wl_plus: tk.Button | None = None
        self.bl_plus: tk.Button | None = None
        self.wl_plus_row: tk.Frame | None = None
        self.bl_plus_row: tk.Frame | None = None
        self.folders: list[dict[str, Any]] = load_folders()
        self.entry_font = tkfont.Font(family="sans-serif", size=12)
        self._drag_folder: dict[str, Any] | None = None
        self._drag_ghost: tk.Toplevel | None = None
        self._drag_active = False
        self._drag_start: tuple[int, int] | None = None
        self._build()
        self._select_list(initial_list_type)
        self._render_folders()

    def _build(self) -> None:
        self.place(relx=0, rely=0, relwidth=1, relheight=1)

        header_font = tkfont.Font(family="sans-serif", size=16, weight="bold")

        main = tk.Frame(self, bg=BG)
        main.place(relx=0.5, rely=0.45, anchor="center", width=1150, height=420)

        self.left_panel = tk.Frame(main, bg=BG, highlightthickness=2, highlightbackground=BORDER)
        self.left_panel.place(relx=0, rely=0, relwidth=0.31, relheight=0.85)

        self.middle_panel = tk.Frame(main, bg=INACTIVE_BG, highlightthickness=2, highlightbackground=BORDER)
        self.middle_panel.place(relx=0.335, rely=0, relwidth=0.31, relheight=0.85)

        self.folder_panel = tk.Frame(main, bg=FOLDER_BG, highlightthickness=2, highlightbackground=BORDER)
        self.folder_panel.place(relx=0.67, rely=0, relwidth=0.31, relheight=0.85)

        wl_header = tk.Label(self.left_panel, text="Whitelist", font=header_font, bg=BG, fg=TEXT, cursor="hand2")
        wl_header.pack(pady=(12, 8))
        wl_header.bind("<Button-1>", lambda _e: self._select_list("whitelist"))

        self.wl_list_frame = tk.Frame(self.left_panel, bg=BG)
        self.wl_list_frame.pack(fill="both", expand=True, padx=16, pady=4)
        self.wl_plus, self.wl_plus_row = self._add_plus(
            self.wl_list_frame, self.whitelist_entries, active=True
        )

        bl_header = tk.Label(
            self.middle_panel, text="Blacklist", font=header_font, bg=INACTIVE_BG, fg=TEXT, cursor="hand2"
        )
        bl_header.pack(pady=(12, 8))
        bl_header.bind("<Button-1>", lambda _e: self._select_list("blacklist"))

        self.bl_list_frame = tk.Frame(self.middle_panel, bg=INACTIVE_BG)
        self.bl_list_frame.pack(fill="both", expand=True, padx=16, pady=4)
        self.bl_plus, self.bl_plus_row = self._add_plus(
            self.bl_list_frame, self.blacklist_entries, active=False
        )

        folder_header = tk.Label(
            self.folder_panel, text="Folders", font=header_font, bg=FOLDER_BG, fg=TEXT
        )
        folder_header.pack(pady=(12, 8))

        self.folder_list_frame = tk.Frame(self.folder_panel, bg=FOLDER_BG)
        self.folder_list_frame.pack(fill="both", expand=True, padx=16, pady=4)

        self.folder_plus_row = tk.Frame(self.folder_panel, bg=FOLDER_BG)
        self.folder_plus_row.pack(fill="x", padx=16, pady=(0, 12))
        tk.Button(
            self.folder_plus_row,
            text="+",
            font=self.entry_font,
            bg=BG,
            fg=TEXT,
            relief="solid",
            bd=1,
            command=self._create_folder,
        ).pack(fill="x", ipady=4)

        tk.Label(
            self.folder_panel,
            text="Drag a folder into Whitelist or Blacklist",
            font=tkfont.Font(family="sans-serif", size=10),
            bg=FOLDER_BG,
            fg=TEXT,
            wraplength=260,
            justify="center",
        ).pack(padx=12, pady=(0, 8))

        tk.Button(
            self,
            text="CONTINUE →",
            font=header_font,
            bg=CONTINUE_BG,
            fg=TEXT,
            relief="solid",
            bd=2,
            highlightthickness=2,
            highlightbackground=BORDER,
            padx=20,
            pady=8,
            command=self._handle_continue,
        ).place(relx=0.92, rely=0.92, anchor="center")

        tk.Button(
            self,
            text="← Back",
            font=self.entry_font,
            bg=BG,
            fg=TEXT,
            relief="flat",
            command=self.on_back,
        ).place(relx=0.08, rely=0.92, anchor="center")

    def _render_folders(self) -> None:
        for child in self.folder_list_frame.winfo_children():
            child.destroy()

        for folder in self.folders:
            self._create_folder_card(folder)

    def _create_folder_card(self, folder: dict[str, Any]) -> None:
        card = tk.Frame(
            self.folder_list_frame,
            bg=BG,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        card.pack(fill="x", pady=6)

        top = tk.Frame(card, bg=BG)
        top.pack(fill="x", padx=8, pady=(8, 4))

        drag_handle = tk.Label(
            top,
            text="⋮⋮",
            font=tkfont.Font(family="sans-serif", size=12),
            bg=BG,
            fg=TEXT,
            cursor="fleur",
        )
        drag_handle.pack(side="left", padx=(0, 8))

        name = tk.Label(
            top,
            text=folder.get("name", "Folder"),
            font=tkfont.Font(family="sans-serif", size=12, weight="bold"),
            bg=BG,
            fg=TEXT,
            cursor="hand2",
        )
        name.pack(side="left", anchor="w", fill="x", expand=True)
        name.bind("<Double-Button-1>", lambda _e, f=folder: self._edit_folder(f))

        tk.Button(
            top,
            text="×",
            font=tkfont.Font(family="sans-serif", size=12, weight="bold"),
            bg=BG,
            fg=TEXT,
            relief="flat",
            command=lambda f=folder: self._remove_folder(f),
        ).pack(side="right")

        count = len(folder.get("domains", []))
        subtitle = tk.Label(
            card,
            text=f"{count} site{'s' if count != 1 else ''} · double-click to edit",
            font=tkfont.Font(family="sans-serif", size=10),
            bg=BG,
            fg=TEXT,
        )
        subtitle.pack(anchor="w", padx=8, pady=(0, 8))

        for widget in (card, drag_handle, subtitle):
            widget.bind("<ButtonPress-1>", lambda e, f=folder: self._start_folder_drag(e, f))
            widget.bind("<B1-Motion>", self._folder_drag)
            widget.bind("<ButtonRelease-1>", self._end_folder_drag)

    def _create_folder(self) -> None:
        dialog = FolderDialog(self, folder=None)
        self.wait_window(dialog)
        if not dialog.result:
            return
        folder = new_folder(dialog.result["name"], dialog.result["domains"])
        self.folders = upsert_folder(self.folders, folder)
        save_folders(self.folders)
        self._render_folders()

    def _edit_folder(self, folder: dict[str, Any]) -> None:
        dialog = FolderDialog(self, folder=folder)
        self.wait_window(dialog)
        if not dialog.result:
            return
        updated = {
            "id": folder["id"],
            "name": dialog.result["name"],
            "domains": dialog.result["domains"],
        }
        self.folders = upsert_folder(self.folders, updated)
        save_folders(self.folders)
        self._render_folders()

    def _remove_folder(self, folder: dict[str, Any]) -> None:
        if not messagebox.askyesno(
            "Remove folder",
            f"Remove folder \"{folder.get('name', 'Folder')}\"?",
            parent=self,
        ):
            return
        self.folders = remove_folder(self.folders, folder["id"])
        save_folders(self.folders)
        self._render_folders()

    def _start_folder_drag(self, event: tk.Event, folder: dict[str, Any]) -> None:
        self._drag_folder = folder
        self._drag_active = False
        self._drag_start = (event.x_root, event.y_root)

    def _folder_drag(self, event: tk.Event) -> None:
        if self._drag_folder is None or self._drag_start is None:
            return
        dx = abs(event.x_root - self._drag_start[0])
        dy = abs(event.y_root - self._drag_start[1])
        if not self._drag_active and dx + dy < 8:
            return
        if not self._drag_active:
            self._drag_active = True
            if self._drag_ghost is not None:
                self._drag_ghost.destroy()
            self._drag_ghost = tk.Toplevel(self)
            self._drag_ghost.overrideredirect(True)
            self._drag_ghost.attributes("-topmost", True)
            tk.Label(
                self._drag_ghost,
                text=self._drag_folder.get("name", "Folder"),
                font=tkfont.Font(family="sans-serif", size=12, weight="bold"),
                bg=CONTINUE_BG,
                fg=TEXT,
                relief="solid",
                bd=1,
                padx=10,
                pady=6,
            ).pack()
        self._move_drag_ghost(event)
        target = self._drop_target_at(event.x_root, event.y_root)
        self._set_drop_highlight(target)

    def _end_folder_drag(self, event: tk.Event) -> None:
        if self._drag_active and self._drag_folder:
            target = self._drop_target_at(event.x_root, event.y_root)
            if target:
                self._drop_folder_into(self._drag_folder, target)
        if self._drag_ghost is not None:
            self._drag_ghost.destroy()
            self._drag_ghost = None
        self._drag_folder = None
        self._drag_start = None
        self._drag_active = False
        self._set_drop_highlight(None)

    def _move_drag_ghost(self, event: tk.Event) -> None:
        if self._drag_ghost is None:
            return
        self._drag_ghost.geometry(f"+{event.x_root + 12}+{event.y_root + 12}")

    def _drop_target_at(self, x_root: int, y_root: int) -> str | None:
        widget = self.winfo_containing(x_root, y_root)
        while widget is not None:
            if widget is self.left_panel:
                return "whitelist"
            if widget is self.middle_panel:
                return "blacklist"
            widget = widget.master
        return None

    def _set_drop_highlight(self, target: str | None) -> None:
        self.left_panel.configure(
            highlightbackground=DROP_HIGHLIGHT if target == "whitelist" else BORDER
        )
        self.middle_panel.configure(
            highlightbackground=DROP_HIGHLIGHT if target == "blacklist" else BORDER
        )

    def _drop_folder_into(self, folder: dict[str, Any], target: str) -> None:
        self._select_list(target)
        if target == "whitelist":
            parent = self.wl_list_frame
            entries = self.whitelist_entries
            plus_row = self.wl_plus_row
        else:
            parent = self.bl_list_frame
            entries = self.blacklist_entries
            plus_row = self.bl_plus_row
        if plus_row is None:
            return

        existing = {e.get().strip().lower() for e in entries if e.get().strip()}
        for domain in folder.get("domains", []):
            if domain.lower() in existing:
                continue
            self._add_entry(parent, entries, plus_row, domain, self.entry_font, active=True)
            existing.add(domain.lower())

    def _select_list(self, list_type: str) -> None:
        self.list_type.set(list_type)
        if list_type == "whitelist":
            self.left_panel.configure(bg=BG)
            self.middle_panel.configure(bg=INACTIVE_BG)
            self.wl_list_frame.configure(bg=BG)
            self.bl_list_frame.configure(bg=INACTIVE_BG)
            self._set_panel_labels(self.left_panel, BG)
            self._set_panel_labels(self.middle_panel, INACTIVE_BG)
            self._set_entries_state(self.whitelist_entries, True)
            self._set_entries_state(self.blacklist_entries, False)
            if self.wl_plus:
                self.wl_plus.configure(state="normal", bg=BG)
            if self.bl_plus:
                self.bl_plus.configure(state="disabled", bg=INACTIVE_BG)
        else:
            self.left_panel.configure(bg=INACTIVE_BG)
            self.middle_panel.configure(bg=BG)
            self.wl_list_frame.configure(bg=INACTIVE_BG)
            self.bl_list_frame.configure(bg=BG)
            self._set_panel_labels(self.left_panel, INACTIVE_BG)
            self._set_panel_labels(self.middle_panel, BG)
            self._set_entries_state(self.whitelist_entries, False)
            self._set_entries_state(self.blacklist_entries, True)
            if self.wl_plus:
                self.wl_plus.configure(state="disabled", bg=INACTIVE_BG)
            if self.bl_plus:
                self.bl_plus.configure(state="normal", bg=BG)

    def _set_panel_labels(self, panel: tk.Frame, bg: str) -> None:
        for child in panel.winfo_children():
            if isinstance(child, tk.Label):
                child.configure(bg=bg)
            elif isinstance(child, tk.Frame):
                child.configure(bg=bg)

    def _set_entries_state(self, entries: list[tk.Entry], active: bool) -> None:
        state = "normal" if active else "disabled"
        bg = BG if active else INACTIVE_BG
        for entry in entries:
            entry.configure(state=state, bg=bg)

    def _add_entry(
        self,
        parent: tk.Frame,
        entries: list[tk.Entry],
        plus_row: tk.Frame,
        value: str,
        entry_font: tkfont.Font,
        active: bool = True,
    ) -> None:
        row = tk.Frame(parent, bg=parent.cget("bg"))
        row.pack(fill="x", pady=4, before=plus_row)
        entry = tk.Entry(
            row,
            font=entry_font,
            relief="solid",
            bd=1,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        entry.pack(fill="x", ipady=6)
        if value:
            entry.insert(0, value)
        if not active:
            entry.configure(state="disabled", bg=INACTIVE_BG)
        entries.append(entry)

    def _add_plus(
        self,
        parent: tk.Frame,
        entries: list[tk.Entry],
        active: bool,
    ) -> tuple[tk.Button, tk.Frame]:
        plus_row = tk.Frame(parent, bg=parent.cget("bg"))
        plus_row.pack(fill="x", pady=4)

        def add_row() -> None:
            if self.list_type.get() == "whitelist" and entries is self.whitelist_entries:
                self._add_entry(parent, entries, plus_row, "", self.entry_font, active=True)
            elif self.list_type.get() == "blacklist" and entries is self.blacklist_entries:
                self._add_entry(parent, entries, plus_row, "", self.entry_font, active=True)

        plus = tk.Button(
            plus_row,
            text="+",
            font=self.entry_font,
            bg=BG if active else INACTIVE_BG,
            fg=TEXT,
            relief="solid",
            bd=1,
            command=add_row,
            state="normal" if active else "disabled",
        )
        plus.pack(fill="x", ipady=4)
        return plus, plus_row

    def _collect_domains(self, entries: list[tk.Entry]) -> list[str]:
        return [e.get() for e in entries if e.get().strip()]

    def _handle_continue(self) -> None:
        list_type = self.list_type.get()
        raw = self._collect_domains(
            self.whitelist_entries if list_type == "whitelist" else self.blacklist_entries
        )
        domains = normalize_domain_list(raw)
        if not domains:
            messagebox.showerror(
                "Invalid list",
                "Add at least one valid domain (e.g. google.com).",
                parent=self,
            )
            return
        if len(domains) != len([r for r in raw if r.strip()]):
            messagebox.showerror(
                "Invalid domain",
                "One or more entries are not valid domains.",
                parent=self,
            )
            return
        self.on_continue(list_type, domains)

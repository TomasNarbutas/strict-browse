"""Dialog for creating or editing a domain folder."""

from __future__ import annotations

import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox
from typing import Any

from domain_utils import normalize_domain_list

BG = "#ffffff"
BORDER = "#000000"
TEXT = "#000000"
DIALOG_WIDTH = 440
DIALOG_MIN_HEIGHT = 360


class FolderDialog(tk.Toplevel):
    def __init__(self, master: tk.Misc, folder: dict[str, Any] | None = None):
        root = master.winfo_toplevel()
        super().__init__(root)
        self.title("Folder")
        self.configure(bg=BG)
        self.resizable(True, True)
        self.minsize(DIALOG_WIDTH, DIALOG_MIN_HEIGHT)
        self.transient(root)
        self.attributes("-topmost", True)

        self.result: dict[str, Any] | None = None
        self._entries: list[tk.Entry] = []
        self._plus_row: tk.Frame | None = None

        header_font = tkfont.Font(family="sans-serif", size=14, weight="bold")
        entry_font = tkfont.Font(family="sans-serif", size=12)

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True, padx=16, pady=16)

        tk.Label(body, text="Folder name", font=header_font, bg=BG, fg=TEXT).pack(
            anchor="w", pady=(0, 4)
        )
        self.name_entry = tk.Entry(
            body,
            font=entry_font,
            relief="solid",
            bd=1,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.name_entry.pack(fill="x", pady=(0, 12), ipady=6)
        if folder:
            self.name_entry.insert(0, folder.get("name", ""))

        tk.Label(body, text="Sites in folder", font=header_font, bg=BG, fg=TEXT).pack(
            anchor="w", pady=(0, 4)
        )

        self.list_frame = tk.Frame(body, bg=BG, height=180)
        self.list_frame.pack(fill="both", expand=True, pady=(0, 12))
        self.list_frame.pack_propagate(True)

        self._plus_row = tk.Frame(self.list_frame, bg=BG)
        self._plus_row.pack(fill="x", pady=4, side="bottom")

        domains = folder.get("domains", []) if folder else []
        if domains:
            for domain in domains:
                self._add_domain_row(domain, entry_font)
        else:
            self._add_domain_row("", entry_font)

        tk.Button(
            self._plus_row,
            text="+",
            font=entry_font,
            bg=BG,
            fg=TEXT,
            relief="solid",
            bd=1,
            command=lambda: self._add_domain_row("", entry_font),
        ).pack(fill="x", ipady=6)

        buttons = tk.Frame(body, bg=BG)
        buttons.pack(fill="x")
        tk.Button(buttons, text="Cancel", width=10, command=self._cancel).pack(side="right", padx=(8, 0))
        tk.Button(buttons, text="Save", width=10, command=self._save).pack(side="right")

        self.update_idletasks()
        height = max(DIALOG_MIN_HEIGHT, self.winfo_reqheight())
        x = root.winfo_rootx() + max(40, (root.winfo_width() - DIALOG_WIDTH) // 2)
        y = root.winfo_rooty() + max(40, (root.winfo_height() - height) // 2)
        self.geometry(f"{DIALOG_WIDTH}x{height}+{x}+{y}")

        self.grab_set()
        self.lift()
        self.focus_force()
        self.name_entry.focus_set()

        self.protocol("WM_DELETE_WINDOW", self._cancel)

    def _add_domain_row(self, value: str, entry_font: tkfont.Font) -> None:
        row = tk.Frame(self.list_frame, bg=BG)
        row.pack(fill="x", pady=4, before=self._plus_row)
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
        self._entries.append(entry)

    def _save(self) -> None:
        name = self.name_entry.get().strip()
        if not name:
            messagebox.showerror("Invalid folder", "Enter a folder name.", parent=self)
            return
        raw = [e.get() for e in self._entries if e.get().strip()]
        domains = normalize_domain_list(raw)
        if not domains:
            messagebox.showerror("Invalid folder", "Add at least one valid domain.", parent=self)
            return
        if len(domains) != len([r for r in raw if r.strip()]):
            messagebox.showerror("Invalid folder", "One or more domains are invalid.", parent=self)
            return
        self.result = {"name": name, "domains": domains}
        self.destroy()

    def _cancel(self) -> None:
        self.result = None
        self.destroy()

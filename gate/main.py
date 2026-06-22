#!/usr/bin/env python3
"""Strict-browse login gate — mode picker and strict configuration UI."""

from __future__ import annotations

import os
import sys
import tkinter as tk
from tkinter import messagebox

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config_io import apply_free_mode, apply_strict_mode, get_session
from screens import ModePickerScreen, StrictConfigScreen

BG = "#ffffff"


class GateApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("Strict Browse")
        self.root.configure(bg=BG)
        self.root.attributes("-fullscreen", True)
        self.root.attributes("-topmost", True)
        self.root.protocol("WM_DELETE_WINDOW", self._block_close)
        self.root.bind("<Escape>", self._block_close)
        self.current_screen: tk.Frame | None = None
        try:
            get_session()
        except RuntimeError as exc:
            messagebox.showerror("Error", f"Could not start gate session:\n{exc}")
            sys.exit(1)
        self._show_mode_picker()

    def _block_close(self, *_args) -> None:
        pass

    def _clear_screen(self) -> None:
        if self.current_screen is not None:
            self.current_screen.destroy()
            self.current_screen = None

    def _show_mode_picker(self) -> None:
        self._clear_screen()
        self.current_screen = ModePickerScreen(
            self.root,
            on_free=self._choose_free,
            on_strict=self._show_strict_config,
        )

    def _show_strict_config(self) -> None:
        self._clear_screen()
        self.current_screen = StrictConfigScreen(
            self.root,
            on_continue=self._choose_strict,
            on_back=self._show_mode_picker,
        )

    def _choose_free(self) -> None:
        try:
            apply_free_mode()
        except RuntimeError as exc:
            messagebox.showerror("Error", f"Could not apply free mode:\n{exc}", parent=self.root)
            return
        self.root.destroy()

    def _choose_strict(self, list_type: str, domains: list[str]) -> None:
        try:
            apply_strict_mode(list_type, domains)
        except RuntimeError as exc:
            messagebox.showerror("Error", f"Could not apply strict mode:\n{exc}", parent=self.root)
            return
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def main() -> int:
    app = GateApp()
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

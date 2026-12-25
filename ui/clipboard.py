"""Clipboard helpers for CustomTkinter (right-click menus + Sinhala-safe Ctrl+C/V/X/A)."""

from __future__ import annotations

import tkinter as tk
from typing import Callable


def _clear_ctk_placeholder(ctk_entry) -> None:
    """Clear CTkEntry placeholder safely before pasting via right-click or shortcut."""
    try:
        ctk_entry.focus_set()
        if getattr(ctk_entry, "_placeholder_text_active", False):
            deactivate = getattr(ctk_entry, "_deactivate_placeholder", None)
            if callable(deactivate):
                deactivate()
    except Exception:
        pass


def _paste_into_entry(ctk_entry, tk_entry: tk.Entry) -> str:
    _clear_ctk_placeholder(ctk_entry)
    try:
        text = tk_entry.clipboard_get()
    except tk.TclError:
        return "break"
    if not text:
        return "break"
    try:
        if tk_entry.selection_present():
            tk_entry.delete(tk.SEL_FIRST, tk.SEL_LAST)
    except tk.TclError:
        pass
    tk_entry.insert(tk.INSERT, text)
    return "break"


def _copy_from_entry(tk_entry: tk.Entry) -> str:
    try:
        if tk_entry.selection_present():
            selected = tk_entry.selection_get()
            tk_entry.clipboard_clear()
            tk_entry.clipboard_append(selected)
    except tk.TclError:
        pass
    return "break"


def _cut_from_entry(tk_entry: tk.Entry) -> str:
    _copy_from_entry(tk_entry)
    try:
        if tk_entry.selection_present():
            tk_entry.delete(tk.SEL_FIRST, tk.SEL_LAST)
    except tk.TclError:
        pass
    return "break"


def _select_all_entry(tk_entry: tk.Entry) -> str:
    tk_entry.select_range(0, tk.END)
    tk_entry.icursor(tk.END)
    return "break"


def enable_entry_clipboard(ctk_entry) -> None:
    """Enable right-click Cut/Copy/Paste/Select All and layout-independent Ctrl+X/C/V/A.

    Matching Windows virtual keycodes (A=65, C=67, V=86, X=88) makes shortcuts work
    even when the active keyboard layout is Sinhala (si-LK) or another non-Latin layout.
    """
    tk_entry = getattr(ctk_entry, "_entry", ctk_entry)
    if not isinstance(tk_entry, tk.Entry):
        return

    menu = tk.Menu(tk_entry, tearoff=0, bg="#1b212e", fg="#e5e7eb", activebackground="#234e70", activeforeground="#ffffff")
    menu.add_command(label="Cut", command=lambda: _cut_from_entry(tk_entry))
    menu.add_command(label="Copy", command=lambda: _copy_from_entry(tk_entry))
    menu.add_command(label="Paste", command=lambda: _paste_into_entry(ctk_entry, tk_entry))
    menu.add_separator()
    menu.add_command(label="Select All", command=lambda: _select_all_entry(tk_entry))

    def _popup(event: tk.Event) -> None:
        tk_entry.focus_set()
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _on_ctrl_key(event: tk.Event) -> str | None:
        # Respect AltGr (on some layouts Ctrl+Alt is typed for special chars)
        if event.state & 0x0008 and event.state & 0x0004:
            return None
        code = event.keycode
        sym = (event.keysym or "").lower()
        if code == 86 or sym == "v":
            return _paste_into_entry(ctk_entry, tk_entry)
        if code == 67 or sym == "c":
            return _copy_from_entry(tk_entry)
        if code == 88 or sym == "x":
            return _cut_from_entry(tk_entry)
        if code == 65 or sym == "a":
            return _select_all_entry(tk_entry)
        return None

    tk_entry.bind("<Button-3>", _popup, add="+")
    tk_entry.bind("<Control-KeyPress>", _on_ctrl_key, add="+")
    tk_entry.bind("<<Paste>>", lambda _e: _paste_into_entry(ctk_entry, tk_entry))
    tk_entry.bind("<<Copy>>", lambda _e: _copy_from_entry(tk_entry))
    tk_entry.bind("<<Cut>>", lambda _e: _cut_from_entry(tk_entry))


def copy_text_to_clipboard(root: tk.Misc, text: str) -> None:
    try:
        root.clipboard_clear()
        root.clipboard_append(text)
    except tk.TclError:
        pass


def attach_copy_menu(widget, text_getter: Callable[[], str], root: tk.Misc) -> None:
    """Attach a right-click 'Copy Message' menu to a chat bubble or label."""
    menu = tk.Menu(root, tearoff=0, bg="#1b212e", fg="#e5e7eb", activebackground="#234e70", activeforeground="#ffffff")
    menu.add_command(label="Copy Message", command=lambda: copy_text_to_clipboard(root, text_getter()))

    def _popup(event: tk.Event) -> None:
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    widget.bind("<Button-3>", _popup, add="+")
    inner = getattr(widget, "_label", None)
    if inner is not None:
        inner.bind("<Button-3>", _popup, add="+")

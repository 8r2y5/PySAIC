"""
Author box with name suggestions from the chat history, used by the
history search panel and the export window.
"""

from tkinter import Entry, Listbox, StringVar
from typing import Callable, Optional

from pysaic.history.types import AuthorSuggestion

SUGGESTION_LIMIT = 8
MAX_VISIBLE_SUGGESTIONS = 6
HIDE_DELAY_MS = 150
TK_BREAK = "break"


class AuthorAutocomplete:
    """
    Shows `listbox` (already placed with grid, then hidden) under `entry`
    while the typed text matches known nicks. Down moves into the list,
    Enter or a click picks a name, Escape closes the list.
    """

    def __init__(
        self,
        entry: Entry,
        listbox: Listbox,
        variable: StringVar,
        suggest: Callable[[str, int], list[AuthorSuggestion]],
        on_pick: Optional[Callable[[], None]] = None,
    ):
        self.entry = entry
        self.listbox = listbox
        self.variable = variable
        self.suggest = suggest
        self.on_pick = on_pick
        self.suggestions: list[AuthorSuggestion] = []
        self._filling = False
        self._hide_job = None
        variable.trace_add("write", self._changed)
        entry.bind("<Down>", self._focus_list, add="+")
        entry.bind("<FocusOut>", self._focus_out, add="+")
        listbox.bind("<Return>", self.pick)
        listbox.bind("<ButtonRelease-1>", self.pick)
        listbox.bind("<Escape>", self._escape)
        listbox.bind("<FocusOut>", self._focus_out)

    def set(self, nick: str):
        """Fill in a name without suggesting anything."""
        self._filling = True
        try:
            self.variable.set(nick)
        finally:
            self._filling = False
        self.hide()

    def hide(self):
        self.listbox.grid_remove()

    def _changed(self, *_args):
        if self._filling:
            return
        prefix = self.variable.get().strip()
        suggestions = self.suggest(prefix, SUGGESTION_LIMIT) if prefix else []
        if (
            len(suggestions) == 1
            and suggestions[0].nick == prefix
            and suggestions[0].address_count <= 1
        ):
            suggestions = []
        self.suggestions = suggestions
        self.listbox.delete(0, "end")
        if not suggestions:
            self.hide()
            return
        for suggestion in suggestions:
            self.listbox.insert("end", suggestion.label)
        self.listbox.configure(
            height=min(len(suggestions), MAX_VISIBLE_SUGGESTIONS)
        )
        self.listbox.grid()

    def _focus_list(self, _event=None):
        if not self.suggestions:
            return None
        self.listbox.focus_set()
        self.listbox.selection_clear(0, "end")
        self.listbox.selection_set(0)
        self.listbox.activate(0)
        return TK_BREAK

    def pick(self, _event=None):
        selection = self.listbox.curselection()
        if not selection:
            return TK_BREAK
        self.set(self.suggestions[selection[0]].nick)
        self.entry.focus_set()
        self.entry.icursor("end")
        if self.on_pick is not None:
            self.on_pick()
        return TK_BREAK

    def _escape(self, _event=None):
        self.hide()
        self.entry.focus_set()
        return TK_BREAK

    def _focus_out(self, _event=None):
        if self._hide_job is not None:
            self.entry.after_cancel(self._hide_job)
        self._hide_job = self.entry.after(
            HIDE_DELAY_MS, self._hide_unless_focused
        )

    def _hide_unless_focused(self):
        self._hide_job = None
        try:
            focused = self.entry.focus_get()
        except KeyError:  # focus is in a menu or a closed window
            focused = None
        if focused not in (self.entry, self.listbox):
            self.hide()

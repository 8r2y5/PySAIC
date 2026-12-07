"""Ctrl+F: find text in the messages loaded in a chat tab."""

from tkinter import Button, Entry, Frame, IntVar, Label, Text
from typing import Callable, Optional

MATCH_TAG = "FindMatch"
CURRENT_TAG = "FindCurrent"
REFRESH_DELAY_MS = 150


class FindBar(Frame):
    """
    A slim bar under the chat. Every match is marked, Enter goes to the
    previous (older) match, Shift+Enter to the next (newer) one, Esc closes.
    """

    def __init__(self, master, text_widget: Text, colors, font=None):
        super().__init__(master, background=colors.background.app)
        self.text_widget = text_widget
        self.on_close: Optional[Callable[[], None]] = None
        self._refresh_job = None
        self.current: Optional[int] = None

        style = {
            "background": colors.background.app,
            "foreground": colors.content.text,
        }
        if font is not None:
            style["font"] = font
        self.label = Label(self, text="Find:", **style)
        self.label.pack(side="left", padx=(2, 4))
        self.entry = Entry(
            self,
            background=colors.background.content,
            foreground=colors.content.text,
            insertbackground=colors.content.text,
            **({"font": font} if font is not None else {}),
        )
        self.entry.pack(side="left", fill="x", expand=True, pady=2)
        self.count_label = Label(self, text="", width=9, **style)
        self.count_label.pack(side="left", padx=4)
        self.older_button = Button(
            self, text="▲", width=2, command=self.previous, **style
        )
        self.older_button.pack(side="left")
        self.newer_button = Button(
            self, text="▼", width=2, command=self.next, **style
        )
        self.newer_button.pack(side="left", padx=(2, 0))
        self.close_button = Button(
            self, text="✕", width=2, command=self.close, **style
        )
        self.close_button.pack(side="left", padx=(2, 2))

        self.entry.bind("<Return>", self._on_return)
        self.entry.bind("<Shift-Return>", self._on_shift_return)
        self.entry.bind("<Escape>", lambda _event: self.close())
        self.entry.bind("<KeyRelease>", self._on_key_release)

    _open = False

    @property
    def is_open(self) -> bool:
        return self._open

    def open(self):
        self._open = True
        self.grid()
        self.entry.focus_set()
        self.entry.select_range(0, "end")
        self.refresh()

    def close(self):
        self._open = False
        self._clear_tags()
        self.count_label.config(text="")
        self.current = None
        self.grid_remove()
        if self.on_close is not None:
            self.on_close()
        return "break"

    def _clear_tags(self):
        self.text_widget.tag_remove(MATCH_TAG, "1.0", "end")
        self.text_widget.tag_remove(CURRENT_TAG, "1.0", "end")

    def matches(self) -> list[tuple[str, str]]:
        ranges = self.text_widget.tag_ranges(MATCH_TAG)
        return [
            (str(ranges[index]), str(ranges[index + 1]))
            for index in range(0, len(ranges), 2)
        ]

    def refresh(self, keep_position: bool = False):
        """Mark every match of the typed text (case-insensitive)."""
        self._refresh_job = None
        current_start = None
        if keep_position and self.current is not None:
            current = self.text_widget.tag_ranges(CURRENT_TAG)
            current_start = str(current[0]) if current else None
        self._clear_tags()
        pattern = self.entry.get()
        if not pattern:
            self.current = None
            self.count_label.config(text="")
            return
        length = IntVar()
        index = "1.0"
        while True:
            index = self.text_widget.search(
                pattern,
                index,
                stopindex="end",
                nocase=True,
                count=length,
            )
            if not index or not length.get():
                break
            end = f"{index}+{length.get()}c"
            self.text_widget.tag_add(MATCH_TAG, index, end)
            index = end

        found = self.matches()
        if not found:
            self.current = None
            self.count_label.config(text="no match")
            return
        if current_start is not None:
            starts = [start for start, _ in found]
            if current_start in starts:
                self._select(starts.index(current_start), scroll=False)
                return
        # chats are read from the bottom: start at the newest match
        self._select(len(found) - 1)

    def _select(self, position: int, scroll: bool = True):
        found = self.matches()
        if not found:
            return
        position %= len(found)
        self.current = position
        self.text_widget.tag_remove(CURRENT_TAG, "1.0", "end")
        start, end = found[position]
        self.text_widget.tag_add(CURRENT_TAG, start, end)
        if scroll:
            self.text_widget.see(start)
        self.count_label.config(text=f"{position + 1}/{len(found)}")

    def previous(self):
        """The match above (older)."""
        if self.current is not None:
            self._select(self.current - 1)
        return "break"

    def next(self):
        """The match below (newer)."""
        if self.current is not None:
            self._select(self.current + 1)
        return "break"

    def _on_return(self, _event):
        return self.previous()

    def _on_shift_return(self, _event):
        return self.next()

    def _on_key_release(self, event):
        if event.keysym in (
            "Return",
            "KP_Enter",
            "Escape",
            "Shift_L",
            "Shift_R",
        ):
            return
        if self._refresh_job is not None:
            self.after_cancel(self._refresh_job)
        self._refresh_job = self.after(REFRESH_DELAY_MS, self.refresh)

    def text_changed(self):
        """Lines were added to the chat; mark matches in them too."""
        if self._open and self.entry.get():
            self.refresh(keep_position=True)

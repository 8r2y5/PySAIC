"""
Scrolling through older messages: loading more at the top without moving
what the user is reading, and the "Jump to Present" button.
"""

import logging
from tkinter import Button, TclError, Text
from typing import Callable, Optional

from pysaic.ui.history.renderer import UNSEEN_LINES_CALLBACK, is_at_bottom

logger = logging.getLogger(__name__)

JUMP_TEXT = "↓ Jump to Present"


def new_messages_text(count: int) -> str:
    noun = "message" if count == 1 else "messages"
    return f"↓ {count} new {noun}"


_VIEW_ANCHOR = "pysaic_view_anchor"


def keep_view_while(widget: Text, change: Callable[[], object]):
    """
    Run `change` (which adds or removes lines at the top) and scroll so the
    text the user was looking at stays exactly where it was on screen.
    Returns what `change` returned.
    """
    top = widget.index("@0,0")
    info = widget.dlineinfo(top)
    old_y = info[1] if info else 0
    # a mark follows its text through inserts above it; with right gravity
    # it also moves past text inserted exactly at its position
    widget.mark_set(_VIEW_ANCHOR, top)
    widget.mark_gravity(_VIEW_ANCHOR, "right")
    try:
        result = change()
        new_top = widget.index(_VIEW_ANCHOR)
    finally:
        widget.mark_unset(_VIEW_ANCHOR)
    widget.yview(new_top)
    widget.update_idletasks()
    info = widget.dlineinfo(new_top)
    if info:
        shift = info[1] - old_y
        if shift:
            widget.yview_scroll(shift, "pixels")
    return result


class JumpToPresentButton(Button):
    """
    Floats at the bottom right of the chat while the newest messages are
    out of view, and counts the ones that arrived in the meantime.
    """

    def __init__(self, master, text_widget: Text, **kwargs):
        super().__init__(
            master,
            text=JUMP_TEXT,
            command=self.jump,
            relief="raised",
            borderwidth=1,
            cursor="hand2",
            **kwargs,
        )
        self.text_widget = text_widget
        self.unseen = 0
        # set while the chat shows an old stretch of history instead of
        # the live chat; the button then brings the live chat back
        self.viewing_history_window = False
        self.on_jump: Optional[Callable[[], None]] = None
        setattr(text_widget, UNSEEN_LINES_CALLBACK, self.add_unseen)
        self._shown = False
        self._recheck_pending = False

    def add_unseen(self, count: int):
        self.unseen += count
        self.refresh()

    def view_changed(self):
        """The chat scrolled (or got new lines)."""
        self._check_view()
        # Tk reports the scroll before it has measured every line, so look
        # again once it is idle, otherwise the button can stay up at the
        # bottom of the chat
        if not self._recheck_pending:
            self._recheck_pending = True
            self.after_idle(self._recheck)

    def _recheck(self):
        self._recheck_pending = False
        try:
            self._check_view()
        except TclError:  # the tab was closed meanwhile
            pass

    def _check_view(self):
        if is_at_bottom(self.text_widget) and not self.viewing_history_window:
            self.unseen = 0
        self.refresh()

    @property
    def should_show(self) -> bool:
        return self.viewing_history_window or not is_at_bottom(
            self.text_widget
        )

    def refresh(self):
        self.config(
            text=new_messages_text(self.unseen) if self.unseen else JUMP_TEXT
        )
        if self.should_show and not self._shown:
            self.place(
                in_=self.text_widget,
                relx=1.0,
                rely=1.0,
                x=-8,
                y=-8,
                anchor="se",
            )
            self.lift()
            self._shown = True
        elif not self.should_show and self._shown:
            self.place_forget()
            self._shown = False

    def jump(self):
        if self.on_jump is not None and self.viewing_history_window:
            self.on_jump()
        self.viewing_history_window = False
        self.unseen = 0
        self.text_widget.yview_moveto(1.0)
        self.refresh()


class Scrollback:
    """
    Loads older messages when the user reaches the top of a chat tab.
    `load_page(before_id)` returns (lines, oldest_id) for the messages
    before `before_id`, oldest first.

    While the tab shows an old stretch of history, it also loads newer
    messages at the bottom: `load_newer_page(after_id)` returns
    (lines, newest_id, reached_present). Once the present is reached,
    `on_reached_present` is called and the live chat takes over.
    """

    def __init__(
        self,
        text_widget: Text,
        prepend: Callable[[list], int],
        load_page: Callable[[Optional[int]], tuple[list, Optional[int]]],
        before_id: Optional[int],
        append: Optional[Callable[[list], object]] = None,
        load_newer_page: Optional[
            Callable[[int], tuple[list, Optional[int], bool]]
        ] = None,
        after_id: Optional[int] = None,
        on_reached_present: Optional[Callable[[], None]] = None,
    ):
        self.text_widget = text_widget
        self.prepend = prepend
        self.load_page = load_page
        self.before_id = before_id
        self.exhausted = before_id is None
        self._loading = False
        self.append = append
        self.load_newer_page = load_newer_page
        # None: the bottom of the tab is the live chat
        self.after_id = after_id if load_newer_page is not None else None
        self.on_reached_present = on_reached_present

    def at_top(self) -> bool:
        return self.text_widget.yview()[0] <= 0.0

    def load_older(self) -> int:
        """Add the previous page above. Returns how many lines came in."""
        if self.exhausted or self._loading:
            return 0
        self._loading = True
        try:
            lines, oldest_id = self.load_page(self.before_id)
            if not lines:
                self.exhausted = True
                return 0
            self.before_id = oldest_id
            return keep_view_while(
                self.text_widget, lambda: self.prepend(lines)
            )
        except Exception:
            logger.exception("Could not load older messages")
            self.exhausted = True
            return 0
        finally:
            self._loading = False

    def check_top(self):
        """Called after the user scrolled up."""
        if self.at_top():
            self.load_older()

    def load_newer(self) -> int:
        """Add the next page below an old stretch of history."""
        if self.after_id is None or self._loading:
            return 0
        self._loading = True
        try:
            lines, newest_id, reached_present = self.load_newer_page(
                self.after_id
            )
            if lines:
                self.append(lines)
                self.after_id = newest_id
            if reached_present:
                self.after_id = None
                if self.on_reached_present is not None:
                    self.on_reached_present()
            return len(lines)
        except Exception:
            logger.exception("Could not load newer messages")
            return 0
        finally:
            self._loading = False

    def check_bottom(self):
        """Called after the user scrolled down."""
        if self.after_id is not None and is_at_bottom(self.text_widget):
            self.load_newer()

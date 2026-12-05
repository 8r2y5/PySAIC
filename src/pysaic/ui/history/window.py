"""
Showing an old stretch of history (around a search result) in a chat tab
instead of the live chat, and going back to the present.
"""

from typing import Callable

from pysaic.ui.history.renderer import (
    HISTORY_WINDOW_ATTRIBUTE,
    ChatLine,
    clear_messages,
    render_messages,
)
from pysaic.ui.history.scrollback import Scrollback

TARGET_TAG = "HistoryTarget"
# lines kept above the picked message when it is scrolled into view
LINES_ABOVE_TARGET = 8


def is_showing_history_window(tab) -> bool:
    return bool(getattr(tab.messages_list, HISTORY_WINDOW_ATTRIBUTE, False))


def show_history_window(
    tab,
    lines: list[ChatLine],
    target_index: int,
    scrollback: Scrollback,
    back_to_present: Callable[[], None],
):
    """
    Replace what the tab shows with `lines`, mark lines[target_index] and
    scroll to it. Live messages are only counted until the user goes back
    with the Jump to Present button (which calls `back_to_present`) or
    scrolls down to the newest message.
    """
    widget = tab.messages_list
    setattr(widget, HISTORY_WINDOW_ATTRIBUTE, True)
    clear_messages(widget)
    hyperlinks = tab.hyperlinks
    render_messages(
        widget,
        hyperlinks,
        lines[:target_index],
        tail=False,
        divider_before_first=True,
        from_history=True,
    )
    render_messages(
        widget,
        hyperlinks,
        [lines[target_index]],
        tail=False,
        divider_before_first=target_index == 0,
        from_history=True,
    )
    target_start = widget.index("end-1c linestart")
    render_messages(
        widget,
        hyperlinks,
        lines[target_index + 1 :],
        tail=False,
        from_history=True,
    )
    # with its newline (added with the next line), so the mark fills the
    # whole width of the chat
    widget.tag_add(TARGET_TAG, target_start, f"{target_start} lineend +1c")
    widget.update_idletasks()
    widget.yview(
        widget.index(f"{target_start} -{LINES_ABOVE_TARGET} display lines")
    )

    tab.scrollback = scrollback
    button = tab.jump_button
    button.unseen = 0
    button.viewing_history_window = True
    button.on_jump = back_to_present
    button.refresh()
    tab.find_bar.text_changed()


def leave_history_window(tab):
    """The tab follows the live chat again."""
    setattr(tab.messages_list, HISTORY_WINDOW_ATTRIBUTE, False)
    button = tab.jump_button
    button.viewing_history_window = False
    button.on_jump = None
    button.unseen = 0
    button.view_changed()

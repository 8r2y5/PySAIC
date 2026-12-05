import tkinter
from datetime import datetime, timedelta
from types import SimpleNamespace

import pytest

from pysaic.ui.history.find_bar import CURRENT_TAG, MATCH_TAG, FindBar
from pysaic.ui.history.renderer import (
    ChatLine,
    clear_messages,
    is_at_bottom,
    prepend_messages,
    render_messages,
)
from pysaic.ui.history.scrollback import (
    JUMP_TEXT,
    JumpToPresentButton,
    Scrollback,
    keep_view_while,
    new_messages_text,
)
from pysaic.ui.hyper_links import HyperlinkManager

DAY1 = datetime(2026, 12, 1, 12, 0)
DAY2 = datetime(2026, 12, 2, 12, 0)


@pytest.fixture()
def root():
    try:
        root = tkinter.Tk()
    except tkinter.TclError:
        pytest.skip("no display for Tk")
    root.geometry("500x200")
    yield root
    root.destroy()


@pytest.fixture()
def text(root):
    widget = tkinter.Text(root, wrap="word", height=8)
    widget.pack(fill="both", expand=True)
    root.update()
    return widget


def _line(at, content, author="Wolf"):
    return ChatLine(at, content, author=author, author_tags=["Duty"])


def _lines(widget):
    return widget.get("1.0", "end-1c").split("\n")


def _fill(text, count, start=DAY2, prefix="new"):
    render_messages(
        text,
        HyperlinkManager(text),
        [
            _line(start + timedelta(minutes=i), f"{prefix} {i}")
            for i in range(count)
        ],
        divider_before_first=True,
    )


def test_prepend_adds_older_lines_with_dividers(text):
    _fill(text, 2)
    prepend_messages(
        text,
        HyperlinkManager(text),
        [_line(DAY1, "old a"), _line(DAY2 - timedelta(hours=1), "old b")],
    )
    assert _lines(text) == [
        "─── 2026-12-01 ───",
        "[12:00:00] Wolf: old a",
        "─── 2026-12-02 ───",
        "[11:00:00] Wolf: old b",
        "[12:00:00] Wolf: new 0",
        "[12:01:00] Wolf: new 1",
    ]


def test_prepend_adds_divider_when_top_had_none(text):
    render_messages(text, HyperlinkManager(text), [_line(DAY2, "live")])
    prepend_messages(text, HyperlinkManager(text), [_line(DAY1, "old")])
    assert _lines(text) == [
        "─── 2026-12-01 ───",
        "[12:00:00] Wolf: old",
        "─── 2026-12-02 ───",
        "[12:00:00] Wolf: live",
    ]


def test_prepend_into_empty_widget_then_append(text):
    prepend_messages(text, HyperlinkManager(text), [_line(DAY1, "old")])
    render_messages(text, HyperlinkManager(text), [_line(DAY2, "live")])
    assert _lines(text) == [
        "─── 2026-12-01 ───",
        "[12:00:00] Wolf: old",
        "─── 2026-12-02 ───",
        "[12:00:00] Wolf: live",
    ]


def test_prepended_lines_keep_tags_and_highlight(text):
    _fill(text, 1)
    line = _line(DAY1, "hi Me")
    line.highlight = True
    prepend_messages(text, HyperlinkManager(text), [line])
    assert "Duty" in text.tag_names("2.11")
    assert "Highlight" in text.tag_names("2.0")
    assert "Highlight" not in text.tag_names("4.0")


def test_keep_view_while_keeps_text_in_place(text, root):
    _fill(text, 60)
    text.yview("20.0")
    text.yview_scroll(5, "pixels")
    root.update()
    before_text = text.get("@0,0", "@0,0 lineend")
    before_y = text.dlineinfo("@0,0")[1]

    keep_view_while(
        text,
        lambda: prepend_messages(
            text,
            HyperlinkManager(text),
            [
                _line(DAY1 + timedelta(minutes=i), f"old {i}")
                for i in range(30)
            ],
        ),
    )
    root.update()

    assert text.get("@0,0", "@0,0 lineend") == before_text
    assert text.dlineinfo("@0,0")[1] == before_y


def test_scrollback_pages_until_exhausted(text, root):
    _fill(text, 30)
    stored = [_line(DAY1 + timedelta(minutes=i), f"old {i}") for i in range(7)]
    calls = []

    def load_page(before_id):
        calls.append(before_id)
        end = before_id
        start = max(0, end - 3)
        return stored[start:end], start

    scrollback = Scrollback(
        text,
        lambda lines: prepend_messages(text, HyperlinkManager(text), lines),
        load_page,
        before_id=7,
    )
    text.yview_moveto(0.0)
    root.update()
    assert scrollback.at_top()

    loaded = [scrollback.load_older() for _ in range(5)]

    assert loaded == [3, 3, 1, 0, 0]
    assert calls == [7, 4, 1, 0]
    assert scrollback.exhausted
    contents = [line for line in _lines(text) if "old" in line]
    assert [c.split(": ")[1] for c in contents] == [
        f"old {i}" for i in range(7)
    ]


def test_scrollback_without_history_does_nothing(text):
    scrollback = Scrollback(text, lambda lines: 0, lambda b: ([], None), None)
    assert scrollback.exhausted
    assert scrollback.load_older() == 0


def test_jump_button_counts_unseen_and_jumps(text, root):
    button = JumpToPresentButton(root, text)
    _fill(text, 40)
    root.update()
    button.view_changed()
    assert not button.winfo_ismapped()

    text.yview_moveto(0.0)
    root.update()
    button.view_changed()
    root.update()
    assert button.winfo_ismapped()
    assert button.cget("text") == JUMP_TEXT

    render_messages(text, HyperlinkManager(text), [_line(DAY2, "a")])
    render_messages(
        text, HyperlinkManager(text), [_line(DAY2, "b"), _line(DAY2, "c")]
    )
    assert text.yview()[0] == 0.0  # did not follow
    assert button.cget("text") == "↓ 3 new messages"

    button.invoke()
    root.update()
    button.view_changed()
    root.update()
    assert text.yview()[1] == 1.0
    assert not button.winfo_ismapped()
    assert button.cget("text") == JUMP_TEXT


def test_jump_button_history_window_calls_back(text, root):
    button = JumpToPresentButton(root, text)
    called = []
    button.on_jump = lambda: called.append(True)
    button.viewing_history_window = True
    button.refresh()
    root.update()
    assert button.winfo_ismapped()
    button.invoke()
    assert called == [True]
    assert button.viewing_history_window is False


def test_new_messages_text():
    assert new_messages_text(1) == "↓ 1 new message"
    assert new_messages_text(4) == "↓ 4 new messages"


@pytest.fixture()
def find_bar(root, text):
    colors = SimpleNamespace(
        background=SimpleNamespace(app="#212121", content="#131313"),
        content=SimpleNamespace(text="#ffffff"),
    )
    bar = FindBar(root, text, colors)
    bar.grid_remove = lambda: None
    bar.grid = lambda *a, **k: None
    render_messages(
        text,
        HyperlinkManager(text),
        [
            _line(DAY2, "Rostok is safe"),
            _line(DAY2, "nothing here"),
            _line(DAY2, "going to ROSTOK now"),
        ],
    )
    return bar


def test_find_marks_all_matches_case_insensitive(find_bar, text):
    find_bar.open()
    find_bar.entry.insert(0, "rostok")
    find_bar.refresh()

    assert len(find_bar.matches()) == 2
    assert find_bar.count_label.cget("text") == "2/2"
    current = text.tag_ranges(CURRENT_TAG)
    assert text.get(current[0], current[1]) == "ROSTOK"


def test_find_enter_goes_up_and_wraps(find_bar, text):
    find_bar.open()
    find_bar.entry.insert(0, "rostok")
    find_bar.refresh()

    find_bar.previous()
    assert find_bar.count_label.cget("text") == "1/2"
    find_bar.previous()
    assert find_bar.count_label.cget("text") == "2/2"
    find_bar.next()
    assert find_bar.count_label.cget("text") == "1/2"


def test_find_no_match_and_close(find_bar, text):
    closed = []
    find_bar.on_close = lambda: closed.append(True)
    find_bar.open()
    find_bar.entry.insert(0, "zzz")
    find_bar.refresh()
    assert find_bar.count_label.cget("text") == "no match"

    find_bar.entry.delete(0, "end")
    find_bar.entry.insert(0, "rostok")
    find_bar.refresh()
    find_bar.close()
    assert text.tag_ranges(MATCH_TAG) == ()
    assert closed == [True]
    assert not find_bar.is_open


def test_find_keeps_position_when_lines_arrive(find_bar, text):
    find_bar.open()
    find_bar.entry.insert(0, "rostok")
    find_bar.refresh()
    find_bar.previous()  # first match
    render_messages(
        text, HyperlinkManager(text), [_line(DAY2, "rostok again")]
    )
    find_bar.text_changed()
    assert find_bar.count_label.cget("text") == "1/3"


def test_clear_messages_resets_dates(text):
    _fill(text, 2)
    clear_messages(text)
    render_messages(text, HyperlinkManager(text), [_line(DAY2, "fresh")])
    assert _lines(text) == ["[12:00:00] Wolf: fresh"]


def test_bottom_allows_a_few_pixels_short(text, root):
    """The scroll fraction can stop just short of 1.0 at the bottom."""
    _fill(text, 40)
    text.yview_moveto(1.0)
    root.update()
    height = text.dlineinfo("end-1c")[3]
    text.yview_scroll(-(height // 3), "pixels")
    root.update()
    assert text.yview()[1] < 0.999
    assert is_at_bottom(text)

    text.yview_scroll(-height * 2, "pixels")
    root.update()
    assert not is_at_bottom(text)


def test_jump_button_hides_when_back_at_bottom(text, root):
    button = JumpToPresentButton(root, text)
    text.config(yscrollcommand=lambda *_: button.view_changed())
    _fill(text, 40)
    text.yview_moveto(0.5)
    root.update()
    assert button.winfo_ismapped()

    text.yview_moveto(1.0)
    height = text.dlineinfo("end-1c")[3]
    text.yview_scroll(-(height // 3), "pixels")
    root.update()
    assert not button.winfo_ismapped()

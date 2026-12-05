import tkinter
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from pysaic.history.service import ChatHistory
from pysaic.history.types import IdentityInfo, MessageType
from pysaic.ui.history.interactions import (
    ChatInteractions,
    MessageRef,
    identity_text,
    message_at,
    tooltip_text,
)
from pysaic.ui.history.renderer import (
    HISTORY_WINDOW_ATTRIBUTE,
    ChatLine,
    render_messages,
    row_to_line,
)
from pysaic.ui.history.scrollback import JumpToPresentButton, Scrollback
from pysaic.ui.history.search_panel import (
    ALL_FACTIONS,
    HistorySearchPanel,
    parse_day,
    results_text,
)
from pysaic.ui.history.window import (
    TARGET_TAG,
    is_showing_history_window,
    leave_history_window,
    show_history_window,
)
from pysaic.ui.hyper_links import HyperlinkManager

SERVER = "irc.example.org"


class _Color(str):
    """Any color the widgets ask for (colors.x.y) is this one."""

    def __getattr__(self, _name):
        return self


CONFIG = SimpleNamespace(
    colors=_Color("#cccccc"),
    font=SimpleNamespace(
        name="TkFixedFont",
        size=10,
        turn_off_bold_font_username_in_chat=False,
    ),
    use_static_nick_color=False,
)


class _User:
    def __init__(self, nick, user, host):
        self.nick, self.user, self.host = nick, user, host


WOLF = _User("Wolf", "wolf", "duty.base")
FAKE = _User("Wolf", "evil", "bad.host")
FOX = _User("Fox", "fox", "free.dom")


@pytest.fixture()
def root():
    try:
        root = tkinter.Tk()
    except tkinter.TclError:
        pytest.skip("no display for Tk")
    root.geometry("700x400")
    yield root
    root.destroy()


@pytest.fixture()
def history(tmp_path):
    history = ChatHistory.open(tmp_path / "history.db", SERVER)
    for _ in range(25):
        history.touch(WOLF)
    history.touch(FAKE)
    history.touch(FOX)
    yield history
    history.close()


@pytest.fixture()
def text(root):
    widget = tkinter.Text(root, wrap="word", height=10)
    widget.pack(fill="both", expand=True)
    root.update()
    return widget


def _at(day, hour=12, minute=0):
    return datetime(2026, 12, day, hour, minute)


# reading lines back


def test_message_at_reads_time_day_author_faction_and_identity(text):
    render_messages(
        text,
        HyperlinkManager(text),
        [
            ChatLine(_at(1), "first", author="Fox", author_tags=["Freedom"]),
            ChatLine(
                _at(2, 9, 5),
                "hi there",
                author="Wolf",
                author_tags=["Duty"],
                identity=("Wolf", "evil", "bad.host"),
                unrecognised_host=True,
            ),
            ChatLine(
                _at(2, 9, 6), "You are now AFK.", content_tags=["Information"]
            ),
        ],
        divider_before_first=True,
    )

    assert message_at(text, "1.0") is None  # date line
    ref = message_at(text, "4.3")
    assert ref.author == "Wolf"
    assert ref.faction == "Duty"
    assert ref.identity == ("Wolf", "evil", "bad.host")
    assert ref.text == "Wolf: hi there"
    assert (
        ref.with_timestamp() == "[2026-12-02 09:05:00] [Duty] Wolf: hi there"
    )

    notice = message_at(text, "end-1c")
    assert notice.author is None
    assert notice.with_timestamp() == "[2026-12-02 09:06:00] You are now AFK."


def test_message_without_date_line_is_today(text):
    now = datetime.now().replace(microsecond=0)
    render_messages(
        text,
        HyperlinkManager(text),
        [ChatLine(now, "live", author="Fox", author_tags=["Freedom"])],
    )
    ref = message_at(text, "1.0")
    assert ref.day == now.date()
    assert ref.nick == "Fox"


def test_private_message_author_is_the_sender(text):
    render_messages(
        text,
        HyperlinkManager(text),
        [
            ChatLine(
                _at(1),
                "psst",
                author="Fox",
                author_tags=["Freedom"],
                target="Me",
                target_tags=["Anonymous"],
            )
        ],
    )
    ref = message_at(text, "1.0")
    assert ref.author == "Fox"
    assert ref.text == "Fox -> Me: psst"


def test_tooltip_and_identity_texts():
    info = IdentityInfo(
        "Wolf", "evil", "bad.host", 1, "wolf", "duty.base", 1400
    )
    ref = MessageRef(
        date(2026, 12, 1),
        "10:00:00",
        "Wolf: x",
        "Wolf",
        "Duty",
        ("Wolf", "evil", "bad.host"),
    )

    assert tooltip_text(ref, info) == (
        "Wolf!evil@bad.host\n1 hit\n(!) Unrecognised address. Wolf usually "
        "writes from wolf@duty.base (1.4k hits)"
    )
    assert identity_text(ref, info) == "Wolf!evil@bad.host (hits: 1)"

    primary = IdentityInfo(
        "Wolf", "wolf", "duty.base", 30, "wolf", "duty.base", 30
    )
    own = MessageRef(date(2026, 12, 1), "10:00:00", "Wolf: x", "Wolf")
    assert (
        tooltip_text(own, primary)
        == "Wolf!wolf@duty.base (most used)\n30 hits"
    )
    assert tooltip_text(own, None) == "Wolf\nNo IRC address saved yet"
    assert identity_text(own, None) is None


def test_context_menu_items(text, root):
    render_messages(
        text,
        HyperlinkManager(text),
        [
            ChatLine(
                _at(1),
                "hello",
                author="Fox",
                author_tags=["Freedom"],
                identity=("Fox", "fox", "free.dom"),
            )
        ],
        divider_before_first=True,
    )
    filtered = []
    interactions = ChatInteractions(
        text,
        CONFIG,
        lambda nick, user, host: IdentityInfo(
            nick, user, host, 7, user, host, 7
        ),
        on_filter_author=filtered.append,
    )
    menu = interactions.build_menu(message_at(text, "2.0"))
    labels = [
        menu.entrycget(index, "label")
        for index in range(menu.index("end") + 1)
    ]
    assert labels == [
        "Copy with timestamp",
        "Copy IRC identity",
        "Filter history by this author",
    ]
    menu.invoke(1)
    assert root.clipboard_get() == "Fox!fox@free.dom (hits: 7)"
    menu.invoke(0)
    assert root.clipboard_get() == "[2026-12-01 12:00:00] [Freedom] Fox: hello"
    menu.invoke(2)
    assert filtered == ["Fox"]


# search panel


def test_parse_day_and_status():
    assert parse_day("") == (None, True)
    assert parse_day(" 2026-12-01 ") == (date(2026, 12, 1), True)
    assert parse_day("1.12.2026") == (None, False)
    assert results_text(0, False) == "Nothing found"
    assert results_text(1, False) == "1 result"
    assert results_text(200, True).startswith("Newest 200")


def _panel(root, history, shown=None, closed=None):
    panel = HistorySearchPanel(
        root,
        CONFIG,
        history_provider=lambda: history,
        current_channel=lambda: "#main",
        own_nick=lambda: "Me",
        identity_lookup=history.identity_info,
        on_show_in_chat=(
            shown.append if shown is not None else lambda row: None
        ),
        on_close=(
            (lambda: closed.append(True))
            if closed is not None
            else lambda: None
        ),
    )
    panel.pack(fill="both", expand=True)
    root.update()
    return panel


def test_panel_searches_and_maps_result_lines(root, history):
    history.record(
        "#main",
        MessageType.chat,
        "going to Rostok",
        author=WOLF,
        faction="Duty",
        created_at=_at(1),
    )
    history.record(
        "#main",
        MessageType.chat,
        "rostok again",
        author=FOX,
        faction="Freedom",
        created_at=_at(2),
    )
    history.record(
        "fox",
        MessageType.pm,
        "rostok stash",
        author=FOX,
        faction="Freedom",
        created_at=_at(2, 13),
    )
    shown = []
    panel = _panel(root, history, shown)

    panel.run_search()
    assert panel.rows_by_line == {}
    assert "Type" in panel.status.cget("text")

    panel.text_var.set("ROSTOK")
    panel.run_search()
    assert panel.status.cget("text") == "3 results"
    contents = [row.content for row in panel.rows_by_line.values()]
    assert contents == ["rostok stash", "rostok again", "going to Rostok"]
    assert len(panel.results.tag_ranges("FindMatch")) == 6

    panel.all_channels_var.set(False)
    panel.run_search()
    assert panel.status.cget("text") == "2 results"

    panel.faction_var.set("Duty")
    panel.run_search()
    ((line, row),) = panel.rows_by_line.items()
    assert row.content == "going to Rostok"
    panel.show_in_chat(f"{line}.0")
    assert shown == [row]
    assert panel.results.tag_ranges(TARGET_TAG)

    panel.faction_var.set(ALL_FACTIONS)
    assert panel.build_filter()[0].faction is None
    panel.faction_var.set("Clear Sky")
    assert panel.build_filter()[0].faction == "Clear_Sky"
    menu = panel.faction_menu["menu"]
    labels = [
        menu.entrycget(index, "label")
        for index in range(menu.index("end") + 1)
    ]
    assert "Clear Sky" in labels and "Clear_Sky" not in labels
    panel.faction_var.set(ALL_FACTIONS)
    panel.from_var.set("2026-12-02")
    panel.run_search()
    assert panel.status.cget("text") == "1 result"
    panel.from_var.set("02.12")
    panel.run_search()
    assert "left out" in panel.status.cget("text")


def test_panel_author_suggestions_and_filter(root, history):
    history.record(
        "#main",
        MessageType.chat,
        "hello",
        author=WOLF,
        faction="Duty",
        created_at=_at(1),
    )
    history.record(
        "#main",
        MessageType.chat,
        "hey",
        author=FOX,
        faction="Freedom",
        created_at=_at(1),
    )
    closed = []
    panel = _panel(root, history, closed=closed)

    panel.author_var.set("wo")
    root.update()
    assert [
        suggestion.label for suggestion in panel.autocomplete.suggestions
    ] == [
        "Wolf  wolf@duty.base · 25 hits",
        "Wolf  evil@bad.host · 1 hit",
    ]
    assert panel.suggestion_list.winfo_ismapped()
    panel.suggestion_list.selection_set(0)
    panel.autocomplete.pick()
    assert panel.author_var.get() == "Wolf"
    assert not panel.suggestion_list.winfo_ismapped()
    assert [row.content for row in panel.rows_by_line.values()] == ["hello"]

    panel.text_var.set("nothing like this")
    panel.filter_by_author("Fox")
    assert panel.text_var.get() == ""
    assert [row.content for row in panel.rows_by_line.values()] == ["hey"]

    panel.close()
    assert closed == [True]


def test_history_tags_use_theme_colors(text):
    from pysaic.ui.utils import apply_color_tags_to_text

    theme = _Color("#cccccc")
    content = SimpleNamespace(
        warning="#123456",
        find_match="#111111",
        find_current="#222222",
        selected_message="#444444",
    )
    themed = SimpleNamespace(
        content=_Themed(content, theme), factions=theme, background=theme
    )
    apply_color_tags_to_text(text, themed)
    assert text.tag_cget("UnknownHost", "foreground") == "#123456"
    assert text.tag_cget("FindMatch", "background") == "#111111"
    assert text.tag_cget("FindCurrent", "background") == "#222222"
    assert text.tag_cget("HistoryTarget", "background") == "#444444"


class _Themed:
    """A theme section with some colors set, the rest default."""

    def __init__(self, values, default):
        self._values, self._default = values, default

    def __getattr__(self, name):
        return getattr(self._values, name, self._default)


# old stretch of history in a chat


def _tab(root):
    frame = tkinter.Frame(root)
    frame.pack(fill="both", expand=True)
    widget = tkinter.Text(frame, wrap="word", height=10)
    widget.pack(fill="both", expand=True)
    root.update()
    return SimpleNamespace(
        messages_list=widget,
        hyperlinks=HyperlinkManager(widget),
        jump_button=JumpToPresentButton(frame, widget),
        find_bar=SimpleNamespace(text_changed=lambda: None),
        scrollback=None,
    )


def test_history_window_counts_live_lines_and_reaches_present(root, history):
    for i in range(30):
        history.record(
            "#main",
            MessageType.chat,
            f"m{i}",
            author=WOLF,
            faction="Duty",
            created_at=_at(1, 10, i),
        )
    rows = history.context(11, 5)  # m10 and five on each side
    lines = [row_to_line(row, "Me") for row in rows]
    tab = _tab(root)
    widget = tab.messages_list
    back = []

    def load_newer(after):
        newer = history.newer_than("#main", after, 10)
        lines = [row_to_line(row, "Me") for row in newer]
        return lines, (newer[-1].id if newer else after), len(newer) < 10

    scrollback = Scrollback(
        widget,
        lambda lines: 0,
        lambda before: ([], before),
        rows[0].id,
        append=lambda lines: render_messages(
            widget, tab.hyperlinks, lines, tail=False, from_history=True
        ),
        load_newer_page=load_newer,
        after_id=rows[-1].id,
        on_reached_present=lambda: leave_history_window(tab),
    )
    show_history_window(
        tab, lines, 5, scrollback, back_to_present=lambda: back.append(1)
    )
    root.update()

    assert is_showing_history_window(tab)
    # the whole line, newline included, so it fills the width
    assert widget.get(*widget.tag_ranges(TARGET_TAG)).endswith("Wolf: m10\n")
    body = [
        line
        for line in widget.get("1.0", "end-1c").split("\n")
        if line.startswith("[")
    ]
    assert [line.split(": ")[1] for line in body] == [
        f"m{i}" for i in range(5, 16)
    ]
    assert tab.jump_button.winfo_ismapped()

    render_messages(
        widget,
        tab.hyperlinks,
        [ChatLine(datetime.now(), "live", author="Fox")],
    )
    assert "live" not in widget.get("1.0", "end")
    assert tab.jump_button.cget("text") == "↓ 1 new message"

    assert scrollback.load_newer() == 10  # m16..m25
    assert is_showing_history_window(tab)
    assert scrollback.load_newer() == 4  # m26..m29, the newest
    assert not is_showing_history_window(tab)
    assert scrollback.after_id is None
    assert not getattr(widget, HISTORY_WINDOW_ATTRIBUTE)
    body = [
        line
        for line in widget.get("1.0", "end-1c").split("\n")
        if line.startswith("[")
    ]
    assert body[-1].endswith("m29")

    # live lines are added again
    render_messages(
        widget,
        tab.hyperlinks,
        [ChatLine(datetime.now(), "live 2", author="Fox")],
    )
    assert "live 2" in widget.get("1.0", "end")


def test_jump_button_leaves_history_window(root, history):
    history.record(
        "#main", MessageType.chat, "old", author=WOLF, created_at=_at(1)
    )
    rows = history.context(1, 5)
    tab = _tab(root)
    back = []
    scrollback = Scrollback(
        tab.messages_list,
        lambda lines: 0,
        lambda before: ([], before),
        rows[0].id,
    )
    show_history_window(
        tab,
        [row_to_line(row, "Me") for row in rows],
        0,
        scrollback,
        back_to_present=lambda: (back.append(1), leave_history_window(tab)),
    )
    tab.jump_button.invoke()
    assert back == [1]
    assert not is_showing_history_window(tab)


def test_live_lines_get_identity_and_warning(history):
    from pysaic.use_cases.ui.use_case import UiUseCase

    use_case = UiUseCase(
        SimpleNamespace(history=history, nick="Me"), None, None, None
    )
    real = ChatLine(_at(1), "hi", author="Wolf")
    fake = ChatLine(_at(1), "hi", author="Wolf")
    use_case._mark_identity(real, WOLF)
    use_case._mark_identity(fake, FAKE)

    assert real.identity == ("Wolf", "wolf", "duty.base")
    assert not real.unrecognised_host
    assert fake.identity == ("Wolf", "evil", "bad.host")
    assert fake.unrecognised_host

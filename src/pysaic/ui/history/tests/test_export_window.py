import tkinter
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pysaic.history.service import ChatHistory
from pysaic.history.types import MessageType, SearchFilter
from pysaic.ui.history.export_window import (
    SCOPE_CUSTOM,
    SCOPE_SEARCH,
    SCOPE_TAB,
    ExportWindow,
    entries_from_chat,
)
from pysaic.ui.history.interactions import ChatInteractions
from pysaic.ui.history.renderer import ChatLine, render_messages
from pysaic.ui.hyper_links import HyperlinkManager


class _Color(str):
    def __getattr__(self, _name):
        return self


CONFIG = SimpleNamespace(
    colors=_Color("#cccccc"),
    font=SimpleNamespace(
        name="TkFixedFont", size=10, turn_off_bold_font_username_in_chat=False
    ),
    use_static_nick_color=False,
)


class _User:
    def __init__(self, nick, user, host):
        self.nick, self.user, self.host = nick, user, host


WOLF = _User("Wolf", "wolf", "duty.base")
FOX = _User("Fox", "fox", "free.dom")


@pytest.fixture()
def root():
    try:
        root = tkinter.Tk()
    except tkinter.TclError:
        pytest.skip("no display for Tk")
    yield root
    root.destroy()


@pytest.fixture()
def history(tmp_path):
    history = ChatHistory.open(tmp_path / "history.db", "irc.example.org")
    history.touch(WOLF)
    history.touch(FOX)
    history.record(
        "#main",
        MessageType.chat,
        "hello",
        author=WOLF,
        faction="Duty",
        created_at=datetime(2026, 12, 1, 10, 0),
    )
    history.record(
        "#main",
        MessageType.death,
        "died",
        author=FOX,
        faction="Freedom",
        created_at=datetime(2026, 12, 2, 10, 0),
    )
    history.record(
        "#main",
        MessageType.chat,
        "bye",
        author=FOX,
        faction="Freedom",
        created_at=datetime(2026, 12, 3, 10, 0),
    )
    yield history
    history.close()


@pytest.fixture()
def chat(root):
    widget = tkinter.Text(root)
    render_messages(
        widget,
        HyperlinkManager(widget),
        [
            ChatLine(
                datetime(2026, 12, 4, 8, 0),
                "shown",
                author="Wolf",
                author_tags=["Duty"],
                identity=("Wolf", "wolf", "duty.base"),
            ),
            ChatLine(
                datetime(2026, 12, 4, 8, 1),
                "AFK",
                content_tags=["Information"],
            ),
        ],
        divider_before_first=True,
    )
    return widget


def _window(root, history, chat, tmp_path, **kwargs):
    saved = tmp_path / "export.txt"
    asked = []

    def ask_path(**options):
        asked.append(options)
        return str(saved)

    window = ExportWindow(
        root,
        CONFIG,
        history_provider=lambda: history,
        own_nick=lambda: "Me",
        tab_name="Main",
        tab_entries=lambda: entries_from_chat(chat),
        ask_path=ask_path,
        **kwargs,
    )
    return window, saved, asked


def test_entries_from_chat(chat):
    entries = entries_from_chat(chat)
    assert [(entry.author, entry.text) for entry in entries] == [
        ("Wolf", "shown"),
        (None, "AFK"),
    ]
    assert entries[0].created_at == datetime(2026, 12, 4, 8, 0)


def test_export_loaded_chat_as_text(root, history, chat, tmp_path):
    window, saved, asked = _window(root, history, chat, tmp_path)
    window.address_var.set(True)

    assert window.export() == saved
    assert saved.read_text(encoding="utf-8") == (
        "[2026-12-04 08:00:00] [Duty] Wolf (wolf@duty.base): shown\n"
        "[2026-12-04 08:01:00] AFK\n"
    )
    assert asked[0]["defaultextension"] == ".txt"
    assert window.status.cget("text") == "Saved 2 messages to export.txt"


def test_export_search_results_as_markdown(root, history, chat, tmp_path):
    window, saved, asked = _window(
        root,
        history,
        chat,
        tmp_path,
        search_filter=SearchFilter(author="fox"),
        scope=SCOPE_SEARCH,
        export_format="md",
    )
    window.export()
    text = saved.read_text(encoding="utf-8")
    assert "- Scope: history search results" in text
    assert "- Author: fox" in text
    assert "**Fox**: died" in text and "**Fox**: bye" in text
    assert "hello" not in text
    assert asked[0]["initialfile"].endswith(".md")


def test_search_scope_needs_a_search(root, history, chat, tmp_path):
    window, _, _ = _window(root, history, chat, tmp_path, scope=SCOPE_SEARCH)
    assert window.scope_var.get() == SCOPE_TAB
    assert str(window.search_radio.cget("state")) == "disabled"


def test_custom_filter(root, history, chat, tmp_path):
    window, saved, _ = _window(root, history, chat, tmp_path)
    window.from_var.set("2026-12-02")
    assert window.scope_var.get() == SCOPE_CUSTOM  # typing picks it
    window.events_var.set(False)
    window.export()
    assert saved.read_text(encoding="utf-8") == (
        "[2026-12-03 10:00:00] [Freedom] Fox: bye\n"
    )

    window.to_var.set("3.12.2026")
    assert window.export() is None
    assert "YYYY-MM-DD" in window.status.cget("text")

    window.to_var.set("2026-11-01")
    assert window.export() is None
    assert window.status.cget("text") == "Nothing to export"


def test_cancelled_save_writes_nothing(root, history, chat, tmp_path):
    window = ExportWindow(
        root,
        CONFIG,
        history_provider=lambda: history,
        own_nick=lambda: "Me",
        tab_name="Main",
        tab_entries=lambda: entries_from_chat(chat),
        ask_path=lambda **options: "",
    )
    assert window.export() is None
    assert list(tmp_path.glob("*.txt")) == []


def test_chat_menu_ends_with_export(root, chat):
    exported = []
    interactions = ChatInteractions(
        chat,
        CONFIG,
        lambda nick, user, host: None,
        more_items=[("Export chat…", lambda: exported.append(True))],
    )
    menu = interactions.build_menu(None)  # clicked below the last line
    assert menu.entrycget(menu.index("end"), "label") == "Export chat…"
    menu.invoke(menu.index("end"))
    assert exported == [True]


@pytest.mark.parametrize(
    "params, expected", [("", None), (" MD ", "md"), (".txt", "txt")]
)
def test_export_command_opens_the_window(params, expected):
    from pysaic.use_cases.command import CommandUseCase

    ui = Mock()
    command = CommandUseCase(Mock(), Mock(), ui)
    command.execute("export", params)
    ui.open_export.assert_called_once_with(export_format=expected)

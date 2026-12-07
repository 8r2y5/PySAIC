import tkinter
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pysaic.ui.history.tests.conftest import start_tk
from pysaic.ui.tooltip import UserListToolTip

USER_LIST_LINES = ["Loner (1)", "o Blyat", "Anonymous (1)", "o Popov"]


@pytest.fixture()
def user_list():
    window = start_tk()
    window.geometry("300x300")
    text_widget = tkinter.Text(window, width=30, height=15)
    text_widget.pack(fill="both", expand=True)
    text_widget.insert("1.0", "\n".join(USER_LIST_LINES))
    window.update()
    yield text_widget
    window.destroy()


def make_tooltip(text_widget):
    state = Mock()
    state.chat_users = {}
    return UserListToolTip(text_widget, state, Mock())


def pointer_at(x, y):
    return SimpleNamespace(x=x, y=y, x_root=x, y_root=y)


def line_box(text_widget, line_number):
    line_x, line_y, line_width, line_height, _baseline = text_widget.dlineinfo(
        f"{line_number}.0"
    )
    return line_x, line_y, line_width, line_height


def test_pointer_over_last_nick_counts(user_list):
    tooltip = make_tooltip(user_list)
    line_x, line_y, line_width, line_height = line_box(
        user_list, len(USER_LIST_LINES)
    )
    event = pointer_at(line_x + line_width // 2, line_y + line_height // 2)
    assert tooltip._is_pointer_over_line_text(event)


def test_empty_space_below_last_nick_does_not_count(user_list):
    tooltip = make_tooltip(user_list)
    line_x, line_y, line_width, line_height = line_box(
        user_list, len(USER_LIST_LINES)
    )
    event = pointer_at(line_x + line_width // 2, line_y + line_height * 3)
    assert not tooltip._is_pointer_over_line_text(event)


def test_empty_space_right_of_short_nick_does_not_count(user_list):
    tooltip = make_tooltip(user_list)
    line_x, line_y, line_width, line_height = line_box(user_list, 2)
    event = pointer_at(line_x + line_width + 40, line_y + line_height // 2)
    assert not tooltip._is_pointer_over_line_text(event)


def test_no_tooltip_text_below_last_nick(user_list):
    tooltip = make_tooltip(user_list)
    tooltip.state.chat_users = {
        "Popov": SimpleNamespace(
            irc_user=None, rank="unknown", reputation="neutral"
        )
    }
    tooltip._get_location_text = Mock(return_value="Cordon")
    tooltip._get_state_text = Mock(return_value="In Game")
    line_x, line_y, line_width, line_height = line_box(
        user_list, len(USER_LIST_LINES)
    )
    below_event = pointer_at(
        line_x + line_width // 2, line_y + line_height * 3
    )
    assert tooltip._get_tooltip_text(below_event) == ""

    over_event = pointer_at(
        line_x + line_width // 2, line_y + line_height // 2
    )
    assert "Nick: Popov" in tooltip._get_tooltip_text(over_event)

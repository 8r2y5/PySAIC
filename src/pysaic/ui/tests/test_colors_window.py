"""The Color Options window: one view, editing on a copy, Save and Cancel."""

from dataclasses import asdict, fields
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from pysaic.config import ColorsConfig, Config, FontConfig
from pysaic.ui.colors import COLUMNS, MAX_HEIGHT, ColorsOptions, negative
from pysaic.ui.history.tests.conftest import start_tk


def make_colors(**content) -> ColorsConfig:
    return ColorsConfig.load_from_config({"content": content})


@pytest.fixture()
def config(mock_server):
    with (
        patch("pysaic.config.random_name", return_value="test_user"),
        patch.object(Config, "save_config", return_value=None),
    ):
        values = Config.default_config()
        values["server"] = mock_server
        values["colors"] = asdict(make_colors())
        values["font"] = asdict(FontConfig())
        yield Config.create_instance_from_config(values)


@pytest.fixture()
def window(config):
    root = start_tk()
    parent = SimpleNamespace(this_window=root, icon_path="", clear=Mock())
    with patch("tkinter.Toplevel.iconbitmap"):
        colors_window = ColorsOptions(parent, config)
        colors_window.this_window.update()
        yield colors_window
    root.destroy()


def _type(window, path: str, text: str):
    entry = window.rows[path].entry
    entry.delete(0, "end")
    entry.insert(0, text)


def test_every_color_has_exactly_one_row():
    colors = make_colors()
    expected = {
        f"{group}.{field.name}"
        for group in ("content", "factions", "background")
        for field in fields(getattr(colors, group))
    } | {field.name for field in fields(colors)}
    expected -= {
        "content",
        "factions",
        "background",
        "version",
        "content.version",
        "factions.version",
        "background.version",
    }
    paths = [
        row.path
        for sections in COLUMNS
        for rows in sections.values()
        for row in rows
    ]

    assert sorted(paths) == sorted(expected)


def test_opens_with_every_color_in_sight(window):
    window.this_window.update()

    assert window._canvas.yview() == (0.0, 1.0)
    assert window.this_window.winfo_height() <= MAX_HEIGHT
    assert window._body.winfo_reqwidth() <= window._canvas.winfo_width()


def test_too_many_rows_scroll_instead_of_growing_the_window(window, config):
    with (
        patch("tkinter.Toplevel.iconbitmap"),
        patch("pysaic.ui.colors.MAX_HEIGHT", 350),
    ):
        small = ColorsOptions(window.parent, config)
    small.this_window.update()

    assert small.this_window.winfo_height() <= 350
    assert small._canvas.yview() != (0.0, 1.0)


def test_new_background_is_shown_behind_every_text_at_once(window):
    window.set_color("background.content", "#010203")

    for path in ("content.text", "content.online", "factions.duty"):
        label = window.rows[path].label
        assert label.winfo_ismapped()
        assert str(label.cget("background")) == "#010203"


def _brightness(window, color: str) -> float:
    red, green, blue = window.this_window.winfo_rgb(color)
    return (299 * red + 587 * green + 114 * blue) / 1000 / 257


@pytest.mark.parametrize(
    "color",
    ["#ffffff", "#000000", "#f8f8ff", "#808080", "#696969", "#ff0000"],
)
def test_controls_stay_readable_on_any_app_background(window, color):
    window.set_color("background.app", color)

    for widget in (
        window.rows["content.text"].entry,
        window._titles[0],
        window._save_button,
        window._cancel_button,
        window.rows["background.app"].label,
    ):
        background = str(widget.cget("background"))
        foreground = str(widget.cget("foreground"))
        assert background == color
        gap = _brightness(window, background) - _brightness(window, foreground)
        assert abs(gap) >= 90


def test_window_colors_are_shown_behind_their_negative(window):
    window.set_color("background.active_background", "#102030")

    label = window.rows["background.active_background"].label
    assert str(label.cget("background")) == "#102030"
    assert str(label.cget("foreground")) == "#efdfcf"
    assert negative(window.this_window, "#808080") == "#000000"


def test_picked_color_is_shown_but_not_used_before_save(window, config):
    before = config.colors.content.afk
    with patch(
        "pysaic.ui.colors.colorchooser.askcolor",
        return_value=((1, 2, 3), "#010203"),
    ):
        window.rows["content.afk"].button.invoke()

    row = window.rows["content.afk"]
    assert row.entry.get() == "#010203"
    assert str(row.label.cget("foreground")) == "#010203"
    assert str(row.button.cget("background")) == "#010203"
    assert config.colors.content.afk == before


def test_cancel_keeps_the_old_colors(window, config):
    before = asdict(config.colors)
    window.set_color("content.afk", "#010203")
    window._cancel_button.invoke()

    assert asdict(config.colors) == before
    config.save_config.assert_not_called()
    window.parent.clear.assert_called_once_with("colors")


@pytest.mark.parametrize("typed", ["#0A0B0C", "0A0B0C", " #0A0B0C "])
def test_save_uses_a_color_still_being_typed(
    window, config, mock_incoming_queue, typed
):
    _type(window, "factions.duty", typed)
    window._save_button.invoke()

    assert config.colors.factions.duty == "#0A0B0C"
    config.save_config.assert_called_once()
    mock_incoming_queue.put_nowait.assert_called_once()


@pytest.mark.parametrize("typed", ["", "red", "#12345", "#1234567", "#gggggg"])
def test_text_that_is_no_color_is_put_back(window, typed):
    before = window.get_color("pressed")
    _type(window, "pressed", typed)
    window._read_entry("pressed")

    assert window.get_color("pressed") == before
    assert window.rows["pressed"].entry.get() == before


def test_new_theme_replaces_the_shown_colors(window, config):
    window.set_color("content.afk", "#010203")
    config.colors = make_colors(afk="#040506")
    window.theme_changed()

    assert window.rows["content.afk"].entry.get() == "#040506"


def test_redraw_with_the_same_theme_keeps_unsaved_colors(window):
    window.set_color("content.afk", "#010203")
    window.theme_changed()

    assert window.get_color("content.afk") == "#010203"


def test_closing_while_typing_does_not_fail(window):
    errors = []
    window.parent.this_window.report_callback_exception = lambda *error: (
        errors.append(error)
    )
    entry = window.rows["content.text"].entry
    entry.focus_force()
    window.this_window.update()
    _type(window, "content.text", "#0")
    window.destroy_this_window()
    window.parent.this_window.update()

    assert errors == []

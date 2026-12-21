"""The Options window: pages on the left and the search box."""

from dataclasses import asdict
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from pysaic.config import ColorsConfig, Config, FontConfig
from pysaic.ui.history.tests.conftest import start_tk
from pysaic.ui.options.options import PAGES, Options


@pytest.fixture()
def config(mock_server):
    with (
        patch("pysaic.config.random_name", return_value="test_user"),
        patch.object(Config, "save_config", return_value=None),
    ):
        values = Config.default_config()
        values["server"] = mock_server
        values["colors"] = asdict(ColorsConfig())
        values["font"] = asdict(FontConfig())
        yield Config.create_instance_from_config(values)


@pytest.fixture()
def options(config):
    root = start_tk()
    root.icon_path = ""
    root.options_button = Mock()
    root.options_closed = Mock()
    root.pysaic_state = SimpleNamespace(history=None)
    with patch("tkinter.Toplevel.iconbitmap"):
        window = Options(config, root)
        window.main()
        window.this_window.update()
        yield window
    root.destroy()


def _shown_pages(options) -> list[str]:
    options.this_window.update()
    return [
        name for name, page in options._pages.items() if page.winfo_manager()
    ]


def _shown_texts(options) -> list[str]:
    options.this_window.update()
    return [
        str(widget.cget("text"))
        for name in _shown_pages(options)
        for widget in options._pages[name].winfo_children()
        if widget.winfo_manager() and "text" in widget.keys()
    ]


def test_opens_on_the_first_page(options):
    assert _shown_pages(options) == ["Profile"]


@pytest.mark.parametrize("name", PAGES)
def test_page_button_shows_only_its_page(options, name):
    options._page_buttons[name].invoke()

    assert _shown_pages(options) == [name]
    assert options._pages[name].winfo_height() > 1


def test_search_finds_options_on_every_page(options):
    options._search_text.set("sound")

    assert _shown_pages(options) == ["Notifications"]
    assert _shown_texts(options) == ["Play sound", "Play sound when pinged"]


def test_search_needs_every_word_in_any_order_and_case(options):
    options._search_text.set("TRADES  block")

    assert _shown_texts(options) == ["Block trades"]


def test_search_by_section_title_shows_its_options(options):
    options._search_text.set("hazards")

    assert _shown_pages(options) == ["Gameplay"]
    assert "Sync emissions and psy-storms from other players" in _shown_texts(
        options
    )


def test_search_finds_text_on_grouped_buttons(options):
    options._search_text.set("font…")

    assert _shown_texts(options) == ["Theme, colors and font"]


def test_search_without_results_says_so(options):
    options._search_text.set("[no such option")

    assert _shown_pages(options) == []
    assert options._nothing_found_label.winfo_manager() == "grid"


def test_clearing_the_search_returns_to_the_page(options):
    options._page_buttons["Players"].invoke()
    before = _shown_texts(options)
    options._search_text.set("sound")
    options._search_text.set("")

    assert _shown_pages(options) == ["Players"]
    assert _shown_texts(options) == before


def test_page_button_ends_the_search(options):
    options._search_text.set("sound")
    options._page_buttons["Gameplay"].invoke()

    assert options._search_text.get() == ""
    assert _shown_pages(options) == ["Gameplay"]


def test_theme_change_keeps_the_page_and_the_search(options):
    options._page_buttons["Players"].invoke()
    options.update_colors()
    assert _shown_pages(options) == ["Players"]

    options._search_text.set("sound")
    options.update_colors()
    assert _shown_pages(options) == ["Notifications"]


def test_save_reads_options_hidden_by_the_search(options, config):
    config.block_trades = True
    options._pages["Players"].block_trades_var.set(False)
    options._search_text.set("sound")

    options.save_options(Mock())

    assert config.block_trades is False


def test_wheel_over_a_number_does_not_change_it(options):
    options._page_buttons["Gameplay"].invoke()
    options.this_window.update()
    spinbox = options._pages["Gameplay"].travel_message_chance_spinbox
    before = spinbox.get()

    spinbox.event_generate("<MouseWheel>", delta=120)
    options.this_window.update()

    assert spinbox.get() == before


def test_window_fits_a_720p_screen(options):
    options.this_window.update()

    assert options.this_window.winfo_reqheight() <= 600

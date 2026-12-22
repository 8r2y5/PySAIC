"""The bounty prices window: preview, read-only Default, profile files."""

import time
from tkinter import TclError, Tk
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pysaic.enums import RankEnum, ReputationEnum
from pysaic.ui.bounty_prices_window import BountyPricesWindow
from pysaic.ui.bounty_rules_window import BountyRulesWindow
from pysaic.use_cases.bounty_price_profiles import (
    DEFAULT_PROFILE,
    load_profiles,
)
from pysaic.use_cases.bounty_pricing import (
    DEFAULT_TABLES,
    LocationMode,
    Standing,
    calculate_price,
)


class _Color(str):
    def __getattr__(self, _name):
        return self


def _config(active=""):
    return SimpleNamespace(
        colors=_Color("#cccccc"),
        font=SimpleNamespace(name="TkFixedFont", size=10),
        bounty_price_profile=active,
        bounty_rule_profiles={},
        bounty_rule_profile="",
    )


@pytest.fixture()
def root():
    try:
        window = Tk()
    except TclError:
        pytest.skip("no display")
    window.withdraw()
    yield window
    window.destroy()


ME = (
    RankEnum.veteran,
    ReputationEnum.st_reputation_good,
    "stalker",
    {"dolg": Standing.friendly, "army": Standing.hostile},
)


def _window(root, tmp_path, config=None, **options):
    return BountyPricesWindow(
        root,
        config or _config(),
        save_config=options.pop("save", Mock()),
        player=lambda: ME,
        folder=tmp_path,
        **options,
    )


def _expected(tables=DEFAULT_TABLES, base_price=30_000):
    # the preview starts with 4 Duty Advanced on a busy map, no Follow
    return calculate_price(
        rank=RankEnum.veteran,
        reputation=ReputationEnum.st_reputation_good,
        target_faction="stalker",
        map_id="l01_escape",
        faction="dolg",
        tier="advanced",
        size=4,
        mode=LocationMode.current_map,
        base_price=base_price,
        tables=tables,
        relation=Standing.friendly,  # dolg:f in my game
    ).total


def test_default_is_read_only(root, tmp_path):
    window = _window(root, tmp_path)
    assert window.read_only
    assert window.rename_button.cget("state") == "disabled"
    assert all(box.cget("state") == "disabled" for box, _ in window.boxes)
    assert window.cap_box.cget("state") == "disabled"
    window.multipliers_changed()
    assert list(tmp_path.iterdir()) == []


def test_preview_uses_my_game_and_the_base_price(root, tmp_path):
    window = _window(root, tmp_path, base_price=12_000)
    assert window.preview_vars["rank"].get() == "Veteran"
    assert window.preview_vars["faction"].get() == "Loners"
    assert window.result.cget("text") == (
        f"Price: {_expected(base_price=12_000):,} RU"
    )
    window.base_box.delete(0, "end")
    window.base_box.insert(0, "5000000")  # clamped to the rule limit
    window.update_preview()
    assert window.base_price == 1_000_000


def test_preview_without_a_game(root, tmp_path):
    window = BountyPricesWindow(root, _config(), folder=tmp_path)
    assert window.preview_vars["rank"].get() == "Experienced"
    assert window.result.cget("text").startswith("Price: ")


def test_new_profile_is_a_file_and_can_be_changed(root, tmp_path):
    config = _config()
    save = Mock()
    window = _window(root, tmp_path, config, save=save)
    window.new_profile()
    window.name_var.set("Gamma")
    window.confirm_edit()
    assert (tmp_path / "Gamma.yml").exists()
    assert config.bounty_price_profile == "Gamma"
    assert not window.read_only
    box = next(box for box, path in window.boxes if path == ("follow",))
    rank = next(
        box for box, path in window.boxes if path == ("rank", "veteran")
    )
    rank.delete(0, "end")
    rank.insert(0, "500")  # clamped to x100
    window.multipliers_changed()
    assert rank.get() == "100.00"
    assert box.get() == "2.50"
    saved = load_profiles(tmp_path)["Gamma"]
    assert saved.rank[RankEnum.veteran] == 100.0
    assert window.result.cget("text") == f"Price: {_expected(saved):,} RU"
    save.assert_called()


def test_rename_and_delete_move_the_file(root, tmp_path):
    config = _config()
    window = _window(root, tmp_path, config)
    window.new_profile()
    window.name_var.set("Gamma")
    window.confirm_edit()
    window.rename_profile()
    window.name_var.set("Zona")
    window.confirm_edit()
    assert [path.name for path in tmp_path.iterdir()] == ["Zona.yml"]
    assert config.bounty_price_profile == "Zona"
    window.delete_profile()
    window.confirm_edit()
    assert list(tmp_path.iterdir()) == []
    assert window.active == DEFAULT_PROFILE
    assert config.bounty_price_profile == ""


def test_unsafe_name_is_refused(root, tmp_path):
    window = _window(root, tmp_path)
    window.new_profile()
    window.name_var.set("../evil")
    window.confirm_edit()
    assert list(tmp_path.iterdir()) == []
    assert "can't be used" in window.status.cget("text")


def test_price_preview_from_a_rule(root):
    open_prices = Mock()
    window = BountyRulesWindow(
        root,
        _config(),
        open_prices=open_prices,
    )
    window.new_profile()
    window.name_var.set("Mine")
    window.confirm_edit()
    _, spinboxes, _ = window.setting_blocks[0]
    spinboxes["base_price"].delete(0, "end")
    spinboxes["base_price"].insert(0, "45000")
    window.preview_prices(spinboxes["base_price"])
    open_prices.assert_called_once_with(45_000)


def test_locked_after_sending_a_squad(root, tmp_path):
    config = _config()
    window = _window(root, tmp_path, config)
    window.new_profile()
    window.name_var.set("Gamma")
    window.confirm_edit()
    config.bounty_locked_until = time.time() + 600
    window.refresh()
    assert window.read_only
    assert window.new_button.cget("state") == "disabled"
    assert window.profile_menu.cget("state") == "disabled"
    assert all(box.cget("state") == "disabled" for box, _ in window.boxes)
    window.choose(DEFAULT_PROFILE)
    assert window.active == "Gamma"
    window.new_profile()
    assert not window.editing
    assert config.bounty_price_profile == "Gamma"
    rules = BountyRulesWindow(root, config)
    assert rules.read_only
    assert rules.new_button.cget("state") == "disabled"


def test_game_relations(root, tmp_path):
    window = _window(root, tmp_path)
    assert window.preview_vars["relation"].get() == "Friends"
    window.preview_vars["squad_faction"].set("Military")
    window._squad_faction_changed()
    assert window.preview_vars["relation"].get() == "Enemies"
    window.new_profile()
    window.name_var.set("Plain")
    window.confirm_edit()
    window.relations_var.set("No")
    window.multipliers_changed()
    saved = load_profiles(tmp_path)["Plain"]
    assert not saved.use_relations
    price = window.preview_price()
    assert ("standing", 0.8) in price.breakdown  # Military on a Loner

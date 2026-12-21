"""The bounty rules window: profiles, building rules, saving."""

from tkinter import TclError, Tk
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pysaic.ui.bounty_rules_window import (
    FIRST_PROFILE,
    NO_PROFILE,
    BountyRulesWindow,
    describe,
)
from pysaic.use_cases.bounty_rules import RuleField, active_rules


class _Color(str):
    def __getattr__(self, _name):
        return self


def _config(profiles=None, active=""):
    return SimpleNamespace(
        colors=_Color("#cccccc"),
        font=SimpleNamespace(name="TkFixedFont", size=10),
        bounty_rule_profiles=profiles or {},
        bounty_rule_profile=active,
    )


ALPHA_IN_CORDON = {
    "conditions": [
        {"field": "squad", "operator": "is", "values": ["alpha"]},
        {"field": "map", "operator": "is", "values": ["l01_escape"]},
    ]
}


@pytest.fixture()
def root():
    try:
        window = Tk()
    except TclError:
        pytest.skip("no display")
    window.withdraw()
    yield window
    window.destroy()


def _pick(row, *names):
    """Select values in a row's list by the names shown."""
    shown = row.value_list.get(0, "end")
    for name in names:
        row.value_list.selection_set(shown.index(name))


def test_shows_the_rules_in_use(root):
    config = _config({"PvE": [ALPHA_IN_CORDON]}, "PvE")
    window = BountyRulesWindow(root, config)
    assert window.profile_var.get() == "PvE"
    assert window.rules_list.get(0, "end") == (
        "Refuse when Squad is Alpha and Map is Cordon",
    )


def test_broken_profiles_are_dropped(root):
    config = _config({"": [], "Bad": ["junk"]}, "Bad")
    window = BountyRulesWindow(root, config)
    assert list(window.profiles) == ["Bad"]
    assert window.rules_list.size() == 0


def test_first_rule_makes_a_profile(root):
    config = _config()
    save = Mock()
    window = BountyRulesWindow(root, config, save_config=save)
    assert window.profile_var.get() == NO_PROFILE
    row = window.condition_rows[0]
    row.field_var.set("Squad")
    row._field_changed()
    _pick(row, "Alpha")
    window.add_condition()
    second = window.condition_rows[1]
    second.field_var.set("My rank")
    second._field_changed()
    second.operator_var.set("is below")
    second.value_var.set("Experienced")
    window.add_rule()

    save.assert_called_once()
    assert config.bounty_rule_profile == FIRST_PROFILE
    rules = active_rules(config)
    assert len(rules) == 1
    assert describe(rules[0]) == (
        "Refuse when Squad is Alpha and My rank is below Experienced"
    )


def test_empty_list_is_not_saved(root):
    config = _config()
    save = Mock()
    window = BountyRulesWindow(root, config, save_config=save)
    window.add_rule()  # nothing picked in the Squad list
    save.assert_not_called()
    assert "Pick at least one" in window.status.cget("text")


def test_rostok_is_not_offered(root):
    window = BountyRulesWindow(root, _config())
    row = window.condition_rows[0]
    row.field_var.set("Map")
    row._field_changed()
    assert row.field == RuleField.map
    shown = row.value_list.get(0, "end")
    assert "Cordon" in shown
    assert "Rostok" not in shown


def _type_name(window, name):
    window.name_var.set(name)
    window.confirm_edit()


def test_profiles_new_rename_delete(root):
    config = _config({"PvE": [ALPHA_IN_CORDON]}, "PvE")
    window = BountyRulesWindow(root, config)
    window.new_profile()
    assert window.profile_editor.winfo_manager() == "pack"
    _type_name(window, "War")
    assert window.profile_editor.winfo_manager() == ""
    assert config.bounty_rule_profile == "War"
    assert active_rules(config) == []
    window.rename_profile()
    assert window.name_var.get() == "War"
    _type_name(window, "PvE")  # taken
    assert "already exists" in window.status.cget("text")
    assert window.editing == "rename", "stays open to fix the name"
    _type_name(window, "Open war")
    assert list(config.bounty_rule_profiles) == ["PvE", "Open war"]
    window.choose("PvE")
    assert len(active_rules(config)) == 1
    window.delete_profile()
    window.cancel_edit()
    assert config.bounty_rule_profile == "PvE"
    window.delete_profile()
    window.confirm_edit()
    assert config.bounty_rule_profile == ""
    assert list(config.bounty_rule_profiles) == ["Open war"]


def test_bad_name_is_refused(root):
    config = _config()
    window = BountyRulesWindow(root, config)
    window.new_profile()
    _type_name(window, "x" * 40)
    assert config.bounty_rule_profiles == {}
    assert "can't be used" in window.status.cget("text")


def test_remove_rule(root):
    config = _config({"PvE": [ALPHA_IN_CORDON]}, "PvE")
    window = BountyRulesWindow(root, config)
    window.rules_list.selection_set(0)
    window.remove_rule()
    assert config.bounty_rule_profiles == {"PvE": []}


def test_a_rule_needs_one_condition(root):
    window = BountyRulesWindow(root, _config())
    window.remove_condition(window.condition_rows[0])
    assert len(window.condition_rows) == 1

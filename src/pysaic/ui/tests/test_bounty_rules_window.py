"""The bounty rules window: read-only Default, profiles, settings, rules."""

from tkinter import TclError, Tk
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pysaic.ui.bounty_rules_window import (
    BountyRulesWindow,
    DraftCondition,
    choices,
    describe,
)
from pysaic.use_cases.bounty_rules import (
    DEFAULT_PROFILE,
    Action,
    RuleField,
    active_name,
    active_profile,
    default_profile,
    load_profiles,
)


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
    "action": "refuse",
    "conditions": [
        {"field": "squad", "operator": "is", "values": ["alpha"]},
        {"field": "map", "operator": "is", "values": ["l01_escape"]},
    ],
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


def _mine(root, rules=(ALPHA_IN_CORDON,), save=None):
    config = _config({"Mine": {"rules": list(rules)}}, "Mine")
    window = BountyRulesWindow(root, config, save_config=save or Mock())
    return config, window


def test_default_is_read_only(root):
    config = _config()
    window = BountyRulesWindow(root, config)
    assert window.profile_var.get() == DEFAULT_PROFILE
    assert window.read_only
    assert window.rename_button.cget("state") == "disabled"
    assert window.delete_button.cget("state") == "disabled"
    # an accept rule per rank step and Everything else
    assert len(window.setting_blocks) == 5
    _, spinboxes, _ = window.setting_blocks[0]
    assert all(
        spinbox.cget("state") == "disabled" for spinbox in spinboxes.values()
    )
    window.settings_changed()
    assert config.bounty_rule_profiles == {}


def test_new_copies_the_profile_on_screen(root):
    config = _config()
    window = BountyRulesWindow(root, config)
    window.new_profile()
    assert window.profile_editor.winfo_manager() == "pack"
    window.name_var.set("Mine")
    window.confirm_edit()
    assert config.bounty_rule_profile == "Mine"
    assert active_profile(config).rules == default_profile().rules
    assert not window.read_only


def test_default_name_is_taken(root):
    config, window = _mine(root)
    window.new_profile()
    window.name_var.set("Default")
    window.confirm_edit()
    assert "can't be used" in window.status.cget("text")
    assert list(window.profiles) == [DEFAULT_PROFILE, "Mine"]


def test_rename_and_delete(root):
    config, window = _mine(root)
    window.rename_profile()
    window.name_var.set("War")
    window.confirm_edit()
    assert list(config.bounty_rule_profiles) == ["War"]
    window.delete_profile()
    window.cancel_edit()
    assert config.bounty_rule_profile == "War"
    window.delete_profile()
    window.confirm_edit()
    assert config.bounty_rule_profiles == {}
    assert active_name(config, load_profiles(config)) == DEFAULT_PROFILE
    assert window.read_only


def test_everything_else_settings_are_saved(root):
    config, window = _mine(root)
    draft, spinboxes, how_var = window.setting_blocks[-1]
    assert draft is None
    spinboxes["max_hunters"].delete(0, "end")
    spinboxes["max_hunters"].insert(0, "99")  # kept within 4-60
    how_var.set("One after another")
    window.settings_changed()
    settings = active_profile(config).settings
    assert settings.max_hunters == 60
    assert not settings.all_at_once
    assert spinboxes["max_hunters"].get() == "60"
    assert spinboxes["next_squad_seconds"].cget("state") == "normal"


def test_accept_rule_has_its_own_settings(root):
    config, window = _mine(root)
    draft = window.drafts[0]
    window._set_action(draft, "Accept")
    assert len(window.setting_blocks) == 2
    rule_draft, spinboxes, _ = window.setting_blocks[0]
    assert rule_draft is window.drafts[0]
    spinboxes["ttl_minutes"].delete(0, "end")
    spinboxes["ttl_minutes"].insert(0, "20")
    window.settings_changed()
    profile = active_profile(config)
    assert profile.rules[0].settings.ttl_minutes == 20
    assert profile.settings.ttl_minutes == 15
    window._set_action(window.drafts[0], "Refuse")
    assert len(window.setting_blocks) == 1


def test_everything_else_can_refuse(root):
    config, window = _mine(root)
    window._set_otherwise("Refuse")
    assert active_profile(config).otherwise == Action.refuse
    assert window.setting_blocks == []


def test_or_between_lines(root):
    config, window = _mine(root)
    draft = window.drafts[0]  # Squad is Alpha and Area is Cordon
    window._set_join(draft.conditions[1], "or")
    rule = active_profile(config).rules[0]
    assert describe(rule) == "Refuse when Squad is Alpha or Area is Cordon"
    assert len(rule.groups) == 2


def test_no_scrolling_when_everything_fits(root, monkeypatch):
    # sizes are faked: a hidden test window has no real height
    config, window = _mine(root, rules=())
    monkeypatch.setattr(window.canvas, "winfo_height", lambda: 900)
    monkeypatch.setattr(window.body, "winfo_reqheight", lambda: 300)
    window._fit_scroll()
    assert window.canvas.cget("scrollregion").split()[-1] == "900"
    window._scroll(5)
    assert window.canvas.yview()[0] == 0.0
    # too long: it scrolls, but only as far as the content goes
    monkeypatch.setattr(window.body, "winfo_reqheight", lambda: 2000)
    window._fit_scroll()
    assert window.canvas.cget("scrollregion").split()[-1] == "2000"


def test_add_rule_waits_for_a_pick(root):
    config, window = _mine(root)
    window.add_rule()
    assert len(window.drafts) == 2
    assert len(active_profile(config).rules) == 1, "empty map list"
    assert "Rule 2" in window.status.cget("text")
    window._set_values(window.drafts[1].conditions[0], ["l08_yantar"])
    assert len(active_profile(config).rules) == 2


def test_accept_rule_and_order(root):
    config, window = _mine(root)
    window.add_rule()
    second = window.drafts[1]
    window._set_field(second.conditions[0], "Squad")
    window._set_operator(second.conditions[0], "is not")
    window._set_values(second.conditions[0], ["alpha"])
    window._set_action(second, "Accept")
    window.move_rule(1, -1)
    rules = active_profile(config).rules
    assert rules[0].action == Action.accept
    assert describe(rules[0]) == "Accept when Squad is not Alpha"
    window.move_rule(0, -1)  # already at the top
    assert active_profile(config).rules == rules


def test_conditions_in_a_rule(root):
    config, window = _mine(root)
    draft = window.drafts[0]
    window.add_condition(draft)
    assert draft.conditions[2].field == RuleField.faction
    window.remove_condition(draft, draft.conditions[2])
    window.remove_condition(draft, draft.conditions[1])
    window.remove_condition(draft, draft.conditions[0])  # the last stays
    assert len(active_profile(config).rules[0].conditions) == 1


def test_operator_switch_between_list_and_single(root):
    config, window = _mine(root)
    condition = window.drafts[0].conditions[0]  # Squad is Alpha (list)
    window._set_operator(condition, "is at least")
    assert condition.values == ["novice"]
    window._set_operator(condition, "is below")
    assert condition.values == ["novice"], "single value kept"
    window._set_operator(condition, "is")
    assert condition.values == []


def test_remove_rule(root):
    config, window = _mine(root, rules=(ALPHA_IN_CORDON, ALPHA_IN_CORDON))
    window.remove_rule(1)
    assert len(active_profile(config).rules) == 1


def test_full_lists():
    assert choices(RuleField.my_rank)[0] == "novice"
    assert len(choices(RuleField.size)) == 20
    assert DraftCondition.new(RuleField.map).values == []
    assert DraftCondition.new(RuleField.follow).values == ["on"]


def test_window_does_not_grow_with_rules(root):
    config, window = _mine(root, rules=[ALPHA_IN_CORDON] * 12)
    window.window.update_idletasks()
    assert window.window.winfo_reqheight() < 700
    assert window.window.minsize() == (430, 330)


@pytest.mark.parametrize("kind", ["blocked", "allowed"])
def test_add_and_remove_players(root, kind):
    config, window = _mine(root)

    def add(text):
        window.player_lists[kind][1].set(text)
        window.add_player(kind)

    add("Wolf*")
    add("wolf*")
    assert "already" in window.status.cget("text")
    add("two words")
    assert getattr(active_profile(config), kind) == {"Wolf*": []}
    window.player_lists[kind][0].selection_set(0)
    window.remove_player(kind)
    assert getattr(active_profile(config), kind) == {}


def test_default_lists_nobody(root):
    window = BountyRulesWindow(root, _config())
    assert window.player_lists == {}


def test_players_come_with_their_history_addresses(root):
    config = _config({"Mine": {"rules": []}}, "Mine")
    window = BountyRulesWindow(
        root,
        config,
        known_identities=lambda: [
            ("Wolf", "wolfpc", "1.1.1.1", 9),
            ("wolf", "laptop", "2.2.2.2", 1),
            ("Fox", "foxpc", "3.3.3.3", 4),
        ],
    )
    window.player_lists["blocked"][1].set("Wolf")
    window.add_player("blocked")
    assert active_profile(config).blocked == {
        "Wolf": ["u:wolfpc", "h:1.1.1.1", "u:laptop", "h:2.2.2.2"]
    }
    window.player_lists["allowed"][1].set("Fo*")
    window.add_player("allowed")
    assert active_profile(config).allowed == {"Fo*": []}

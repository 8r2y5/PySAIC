"""Bounty rules: drop-down conditions, profiles, map rules for the game."""

from types import SimpleNamespace

import pytest

from pysaic.enums import RankEnum, ReputationEnum
from pysaic.use_cases.bounty_pricing import LocationMode
from pysaic.use_cases.bounty_rules import (
    MAX_PROFILES,
    NO_MAP_RULES,
    Condition,
    ContractFacts,
    Rule,
    active_rules,
    first_blocking,
    load_profiles,
    map_rules_for_game,
    parse_profile,
    save_profiles,
)


def facts(**changes):
    values = dict(
        map_id="l01_escape",
        squad="veteran",
        faction="dolg",
        size=8,
        follow=False,
        where=LocationMode.current_map,
        my_rank=RankEnum.experienced,
        my_reputation=ReputationEnum.st_reputation_neutral,
    )
    return ContractFacts(**{**values, **changes})


def rule(*conditions):
    return Rule.from_dict(
        {
            "conditions": [
                {"field": field, "operator": operator, "values": values}
                for field, operator, values in conditions
            ]
        }
    )


@pytest.mark.parametrize(
    "conditions, blocked",
    [
        ([("map", "is", ["l01_escape"])], True),
        ([("map", "is", ["l08_yantar"])], False),
        ([("map", "is_not", ["l08_yantar"])], True),
        ([("squad", "at_least", ["veteran"])], True),
        ([("squad", "at_least", ["alpha"])], False),
        ([("squad", "is", ["novice", "veteran"])], True),
        ([("faction", "is", ["monolith"])], False),
        ([("faction", "is_not", ["monolith"])], True),
        ([("size", "more_than", ["8"])], False),
        ([("size", "more_than", ["7"])], True),
        ([("size", "more_than", ["0"])], True),
        ([("follow", "is", ["on"])], False),
        ([("follow", "is", ["off"])], True),
        ([("where", "is", ["next"])], False),
        ([("my_rank", "below", ["experienced"])], False),
        ([("my_rank", "below", ["veteran"])], True),
        ([("my_rank", "at_least", ["experienced"])], True),
        ([("my_reputation", "at_least", ["st_reputation_good"])], False),
        ([("my_reputation", "below", ["st_reputation_good"])], True),
        # all conditions must hold
        (
            [
                ("squad", "at_least", ["veteran"]),
                ("map", "is", ["l01_escape", "l02_garbage"]),
            ],
            True,
        ),
        (
            [
                ("squad", "at_least", ["alpha"]),
                ("map", "is", ["l01_escape"]),
            ],
            False,
        ),
    ],
)
def test_conditions(conditions, blocked):
    assert rule(*conditions).blocks(facts()) is blocked


def test_unknown_map_never_blocks_before_the_game_knows_it():
    next_map = facts(map_id=None, where=LocationMode.next_map)
    assert not rule(("map", "is_not", ["l08_yantar"])).blocks(next_map)
    assert rule(("where", "is", ["next"])).blocks(next_map)


def test_unknown_rank_never_matches_an_ordered_condition():
    unknown = facts(my_rank=RankEnum.unknown)
    assert not rule(("my_rank", "below", ["legend"])).blocks(unknown)
    assert not rule(("my_rank", "at_least", ["novice"])).blocks(unknown)


@pytest.mark.parametrize(
    "data",
    [
        None,
        "block",
        {},
        {"conditions": []},
        {"conditions": "map"},
        {"conditions": [{"field": "map", "operator": "is", "values": []}]},
        {"conditions": [{"field": "map", "operator": "is", "values": "x"}]},
        {"conditions": [{"field": "map", "operator": "is", "values": ["x"]}]},
        {
            "conditions": [
                {"field": "map", "operator": "below", "values": ["l01_escape"]}
            ]
        },
        {
            "conditions": [
                {"field": "exos", "operator": "is", "values": ["on"]}
            ]
        },
        {
            "conditions": [
                {
                    "field": "size",
                    "operator": "more_than",
                    "values": ["3", "4"],
                }
            ]
        },
        {
            "conditions": [
                {"field": "size", "operator": "more_than", "values": [3]}
            ]
        },
        {
            "conditions": [
                {"field": "squad", "operator": "is", "values": ["alpha"]}
            ]
            * 9
        },
        {
            "conditions": [
                {
                    "field": "map",
                    "operator": "is",
                    "values": ["l01_escape"] * 41,
                }
            ]
        },
    ],
)
def test_broken_rules_are_dropped(data):
    assert Rule.from_dict(data) is None
    assert parse_profile([data]) == []


def test_rules_round_trip_and_duplicates_collapse():
    data = {
        "conditions": [
            {
                "field": "map",
                "operator": "is",
                "values": ["l01_escape", "l01_escape", "zaton"],
            }
        ]
    }
    parsed = Rule.from_dict(data)
    assert parsed.conditions[0].values == ("l01_escape", "zaton")
    assert Rule.from_dict(parsed.to_dict()) == parsed


def test_profiles_from_a_broken_config():
    no_alpha = {
        "conditions": [
            {"field": "squad", "operator": "is", "values": ["alpha"]}
        ]
    }
    config = SimpleNamespace(
        bounty_rule_profiles={
            "No alpha": [no_alpha, "junk"],
            "": [no_alpha],
            " padded": [no_alpha],
            "x" * 33: [no_alpha],
            "Bad list": "junk",
        },
        bounty_rule_profile="No alpha",
    )
    profiles = load_profiles(config)
    assert set(profiles) == {"No alpha", "Bad list"}
    assert profiles["Bad list"] == []
    assert len(active_rules(config)) == 1
    config.bounty_rule_profile = "Missing"
    assert active_rules(config) == []
    config.bounty_rule_profiles = "junk"
    assert load_profiles(config) == {}


def test_too_many_profiles_are_cut():
    config = SimpleNamespace(
        bounty_rule_profiles={f"P{index}": [] for index in range(50)},
        bounty_rule_profile="",
    )
    assert len(load_profiles(config)) == MAX_PROFILES


def test_save_profiles():
    config = SimpleNamespace()
    no_alpha = rule(("squad", "is", ["alpha"]))
    save_profiles(config, {"No alpha": [no_alpha]}, "No alpha")
    assert config.bounty_rule_profile == "No alpha"
    assert active_rules(config) == [no_alpha]
    save_profiles(config, {"No alpha": [no_alpha]}, "Gone")
    assert config.bounty_rule_profile == ""


def test_first_blocking():
    allowed = rule(("map", "is", ["zaton"]))
    blocking = rule(("faction", "is", ["dolg"]))
    assert first_blocking([allowed, blocking], facts()) is blocking
    assert first_blocking([allowed], facts()) is None


def test_map_rules_for_the_game():
    rules = [
        # other conditions hold: the game must check the maps
        rule(
            ("squad", "at_least", ["veteran"]),
            ("map", "is", ["l01_escape", "l02_garbage"]),
        ),
        rule(("map", "is_not", ["l08_yantar"]), ("map", "is", ["zaton"])),
        # other conditions don't hold for this contract: left out
        rule(("faction", "is", ["monolith"]), ("map", "is", ["zaton"])),
        # no map condition: decided already, left out
        rule(("size", "more_than", ["10"])),
    ]
    assert (
        map_rules_for_game(rules, facts(map_id=None))
        == "is:l01_escape,l02_garbage;not:l08_yantar&is:zaton"
    )
    assert map_rules_for_game([], facts()) == NO_MAP_RULES


def test_condition_from_dict_is_strict_about_types():
    assert Condition.from_dict({"field": "map"}) is None
    assert Condition.from_dict([]) is None

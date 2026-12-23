"""Bounty rules: conditions, ordered Accept/Refuse, profiles, game rules."""

from types import SimpleNamespace

import pytest

from pysaic.enums import RankEnum, ReputationEnum
from pysaic.use_cases.bounty import TIERS
from pysaic.use_cases.bounty_rules import (
    DEFAULT_PROFILE,
    MAX_PROFILES,
    NO_MAP_RULES,
    ROSTOK_RULE,
    Action,
    Condition,
    ContractFacts,
    Profile,
    ProfileSettings,
    Rule,
    active_name,
    active_profile,
    allowing_entry,
    blocking_entry,
    decide,
    deciding_rule,
    default_profile,
    learn_address,
    load_profiles,
    map_rules_for_game,
    parse_rules,
    penalty_profile,
    refuses,
    save_profiles,
    valid_profile_name,
)


def facts(**changes):
    values = dict(
        map_id="l01_escape",
        squad="veteran",
        faction="dolg",
        size=8,
        follow=False,
        my_rank=RankEnum.experienced,
        my_reputation=ReputationEnum.st_reputation_neutral,
    )
    return ContractFacts(**{**values, **changes})


def rule(*conditions, action="refuse"):
    """Lines are (field, operator, values), "or" between two lines starts
    a new part."""
    lines = []
    join = "and"
    for item in conditions:
        if item == "or":
            join = "or"
            continue
        field, operator, values = item
        lines.append(
            {
                "field": field,
                "operator": operator,
                "values": values,
                "join": join,
            }
        )
        join = "and"
    return Rule.from_dict({"action": action, "conditions": lines})


@pytest.mark.parametrize(
    "conditions, matched",
    [
        ([("map", "is", ["l01_escape"])], True),
        ([("map", "is", ["l08_yantar"])], False),
        ([("map", "is_not", ["l08_yantar"])], True),
        ([("squad", "at_least", ["veteran"])], True),
        ([("squad", "at_least", ["alpha"])], False),
        ([("squad", "below", ["alpha"])], True),
        ([("squad", "is", ["novice", "veteran"])], True),
        ([("squad", "is_not", ["alpha"])], True),
        ([("squad", "is_not", ["veteran", "alpha"])], False),
        ([("faction", "is", ["monolith"])], False),
        ([("faction", "is_not", ["monolith"])], True),
        ([("size", "more_than", ["8"])], False),
        ([("size", "more_than", ["7"])], True),
        ([("size", "less_than", ["8"])], False),
        ([("size", "less_than", ["9"])], True),
        ([("follow", "is", ["on"])], False),
        ([("follow", "is", ["off"])], True),
        ([("my_rank", "below", ["experienced"])], False),
        ([("my_rank", "below", ["veteran"])], True),
        ([("my_rank", "below", ["novice"])], False),
        ([("my_rank", "at_least", ["experienced"])], True),
        ([("my_reputation", "at_least", ["st_reputation_good"])], False),
        ([("my_reputation", "below", ["st_reputation_good"])], True),
        # every line must hold
        (
            [
                ("squad", "at_least", ["veteran"]),
                ("map", "is", ["l01_escape", "l02_garbage"]),
            ],
            True,
        ),
        (
            [("squad", "at_least", ["alpha"]), ("map", "is", ["l01_escape"])],
            False,
        ),
    ],
)
def test_conditions(conditions, matched):
    assert rule(*conditions).matches(facts()) is matched


def test_map_rules_never_match_before_the_map_is_known():
    next_map = facts(map_id=None)
    assert not rule(("map", "is_not", ["l08_yantar"])).matches(next_map)
    assert rule(("squad", "is", ["veteran"])).matches(next_map)


def test_unknown_rank_never_matches_an_ordered_condition():
    unknown = facts(my_rank=RankEnum.unknown)
    assert not rule(("my_rank", "below", ["legend"])).matches(unknown)
    assert not rule(("my_rank", "at_least", ["novice"])).matches(unknown)


@pytest.mark.parametrize(
    "data",
    [
        None,
        "block",
        {},
        {"conditions": []},
        {"conditions": "map"},
        {"action": "maybe", "conditions": [ROSTOK_RULE.to_dict()]},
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
                {"field": "where", "operator": "is", "values": ["next"]}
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
                {
                    "field": "squad",
                    "operator": "at_least",
                    "values": ["novice", "alpha"],
                }
            ]
        },
        {
            "conditions": [
                {"field": "follow", "operator": "is", "values": ["on", "off"]}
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
    assert parse_rules([data]) == []


def test_rules_round_trip_and_duplicates_collapse():
    data = {
        "action": "accept",
        "conditions": [
            {
                "field": "map",
                "operator": "is",
                "values": ["l01_escape", "l01_escape", "zaton"],
            }
        ],
    }
    parsed = Rule.from_dict(data)
    assert parsed.action == Action.accept
    assert parsed.conditions[0].values == ("l01_escape", "zaton")
    assert Rule.from_dict(parsed.to_dict()) == parsed


def test_old_rules_without_action_refuse():
    data = {
        "conditions": [
            {"field": "squad", "operator": "is", "values": ["alpha"]}
        ]
    }
    assert Rule.from_dict(data).action == Action.refuse


def test_first_matching_rule_decides():
    accept_alpha = rule(("squad", "is", ["alpha"]), action="accept")
    refuse_cordon = rule(("map", "is", ["l01_escape"]))
    profile = Profile([accept_alpha, refuse_cordon])
    assert refuses(profile, facts(squad="veteran"))
    assert not refuses(profile, facts(squad="alpha"))
    assert not refuses(profile, facts(map_id="l08_yantar"))
    assert deciding_rule(profile.rules, facts(squad="alpha")) == accept_alpha
    assert deciding_rule([], facts()) is None


def test_and_is_read_before_or():
    # alpha in Cordon, or any Monolith squad
    alpha_cordon_or_monolith = rule(
        ("squad", "is", ["alpha"]),
        ("map", "is", ["l01_escape"]),
        "or",
        ("faction", "is", ["monolith"]),
    )
    assert alpha_cordon_or_monolith.matches(facts(squad="alpha"))
    assert alpha_cordon_or_monolith.matches(facts(faction="monolith"))
    assert not alpha_cordon_or_monolith.matches(facts())
    assert not alpha_cordon_or_monolith.matches(
        facts(squad="alpha", map_id="l08_yantar")
    )
    assert len(alpha_cordon_or_monolith.groups) == 2
    again = Rule.from_dict(alpha_cordon_or_monolith.to_dict())
    assert again == alpha_cordon_or_monolith


def test_or_on_the_first_line_is_ignored():
    first = rule("or", ("squad", "is", ["alpha"]))
    assert not first.conditions[0].or_before
    assert len(first.groups) == 1


def test_a_bad_join_drops_the_rule():
    data = rule(("squad", "is", ["alpha"])).to_dict()
    data["conditions"][0]["join"] = "xor"
    assert Rule.from_dict(data) is None


def test_accept_rules_bring_their_settings():
    slow = ProfileSettings(max_hunters=4, all_at_once=False)
    accept_alpha = Rule(
        rule(("squad", "is", ["alpha"])).conditions, Action.accept, slow
    )
    profile = Profile([accept_alpha])
    assert decide(profile, facts(squad="alpha")) == slow
    assert decide(profile, facts()) == ProfileSettings()
    assert Rule.from_dict(accept_alpha.to_dict()).settings == slow
    # refuse rules carry none
    assert rule(("squad", "is", ["alpha"])).settings is None
    assert "settings" not in rule(("squad", "is", ["alpha"])).to_dict()


def test_everything_else_can_refuse():
    accept_cordon = rule(("map", "is", ["l01_escape"]), action="accept")
    only_cordon = Profile([accept_cordon], Action.refuse)
    assert not refuses(only_cordon, facts())
    assert refuses(only_cordon, facts(map_id="l08_yantar"))
    assert map_rules_for_game(only_cordon, facts()) == "a&is:l01_escape;r"


def test_old_biggest_squad_setting_becomes_a_rule():
    config = SimpleNamespace(
        bounty_rule_profiles={
            "Small": {"rules": [], "settings": {"max_size": 7}},
            "Any": {"rules": [], "settings": {"max_size": 20}},
        },
        bounty_rule_profile="Small",
    )
    small = active_profile(config)
    assert refuses(small, facts(size=8))
    assert not refuses(small, facts(size=7))
    config.bounty_rule_profile = "Any"
    assert active_profile(config).rules == []


def test_old_accept_rules_take_the_profile_settings():
    accept = rule(("squad", "is", ["alpha"]), action="accept").to_dict()
    del accept["settings"]
    config = SimpleNamespace(
        bounty_rule_profiles={
            "Old": {"rules": [accept], "settings": {"max_hunters": 5}}
        },
        bounty_rule_profile="Old",
    )
    profile = active_profile(config)
    assert profile.rules[0].settings.max_hunters == 5


def test_default_profile_is_built_in_and_refuses_rostok():
    config = SimpleNamespace(bounty_rule_profiles={}, bounty_rule_profile="")
    profiles = load_profiles(config)
    assert list(profiles) == [DEFAULT_PROFILE]
    assert active_profile(config) == default_profile()
    assert active_profile(config).otherwise == Action.accept
    assert refuses(active_profile(config), facts(map_id="l05_bar"))


@pytest.mark.parametrize(
    ("rank", "strongest", "hunters"),
    [
        ("novice", "advanced", 4),
        ("trainee", "advanced", 4),
        ("experienced", "veteran", 8),
        ("professional", "veteran", 8),
        ("veteran", "alpha", 12),
        ("expert", "alpha", 12),
        ("master", "alpha", 16),
        ("legend", "alpha", 20),
    ],
)
def test_default_is_a_fair_fight_for_every_rank(rank, strongest, hunters):
    taken = {
        squad: decide(
            default_profile(), facts(my_rank=RankEnum[rank], squad=squad)
        )
        for squad in TIERS
    }
    allowed = TIERS[: TIERS.index(strongest) + 1]
    assert [squad for squad in TIERS if taken[squad]] == list(allowed)
    assert {taken[squad].max_hunters for squad in allowed} == {hunters}
    # changed settings after sending a squad: rank protects no more
    assert decide(
        penalty_profile(), facts(my_rank=RankEnum[rank], squad="alpha")
    ) == ProfileSettings(max_hunters=20)


def test_default_can_not_be_stored_or_overwritten():
    assert not valid_profile_name("Default")
    assert not valid_profile_name("default")
    config = SimpleNamespace(
        bounty_rule_profiles={"Default": {"rules": [], "settings": {}}},
        bounty_rule_profile="Default",
    )
    assert active_profile(config) == default_profile()
    save_profiles(config, load_profiles(config), DEFAULT_PROFILE)
    assert config.bounty_rule_profiles == {}
    assert config.bounty_rule_profile == DEFAULT_PROFILE


def test_profiles_from_a_broken_config():
    no_alpha = {
        "conditions": [
            {"field": "squad", "operator": "is", "values": ["alpha"]}
        ]
    }
    config = SimpleNamespace(
        bounty_rule_profiles={
            "No alpha": {"rules": [no_alpha, "junk"], "settings": "junk"},
            "": {"rules": [no_alpha]},
            " padded": {"rules": [no_alpha]},
            "x" * 33: {"rules": [no_alpha]},
            "Old list": [no_alpha],
            "Bad": "junk",
        },
        bounty_rule_profile="No alpha",
    )
    profiles = load_profiles(config)
    assert list(profiles) == [DEFAULT_PROFILE, "No alpha"]
    assert len(active_profile(config).rules) == 1
    assert active_profile(config).settings == ProfileSettings()
    config.bounty_rule_profile = "Missing"
    assert active_name(config, profiles) == DEFAULT_PROFILE
    config.bounty_rule_profiles = "junk"
    assert list(load_profiles(config)) == [DEFAULT_PROFILE]


def test_too_many_profiles_are_cut():
    config = SimpleNamespace(
        bounty_rule_profiles={
            f"P{index}": {"rules": []} for index in range(50)
        },
        bounty_rule_profile="",
    )
    assert len(load_profiles(config)) == MAX_PROFILES + 1  # + Default


def test_save_profiles():
    config = SimpleNamespace()
    no_alpha = rule(("squad", "is", ["alpha"]))
    settings = ProfileSettings(max_hunters=5, all_at_once=False)
    profiles = {
        DEFAULT_PROFILE: Profile([ROSTOK_RULE]),
        "No alpha": Profile([no_alpha], Action.refuse, settings),
    }
    save_profiles(config, profiles, "No alpha")
    assert list(config.bounty_rule_profiles) == ["No alpha"]
    assert config.bounty_rule_profile == "No alpha"
    assert active_profile(config).rules == [no_alpha]
    assert active_profile(config).settings == settings
    assert active_profile(config).otherwise == Action.refuse
    save_profiles(config, profiles, "Gone")
    assert config.bounty_rule_profile == ""


def test_settings_are_validated():
    settings = ProfileSettings.from_dict(
        {
            "max_hunters": 99,
            "all_at_once": "yes",
            "next_squad_seconds": -5,
            "cooldown_minutes": True,
            "ttl_minutes": "10",
        }
    )
    assert settings == ProfileSettings(
        max_hunters=60,
        all_at_once=True,
        next_squad_seconds=0,
        cooldown_minutes=60,
        ttl_minutes=60,
    )
    assert ProfileSettings.from_dict("junk") == ProfileSettings()


def test_old_gap_in_minutes_becomes_seconds():
    old = ProfileSettings.from_dict({"next_squad_minutes": 2})
    assert old.next_squad_seconds == 120
    new = {"next_squad_minutes": 2, "next_squad_seconds": 15}
    assert ProfileSettings.from_dict(new).next_squad_seconds == 15


def test_map_rules_for_the_game():
    rules = [
        rule(("squad", "at_least", ["veteran"]), ("map", "is", ["zaton"])),
        rule(("faction", "is", ["monolith"]), ("map", "is", ["jupiter"])),
        rule(("map", "is_not", ["l08_yantar", "pripyat"])),
        rule(("size", "more_than", ["10"])),
    ]
    assert (
        map_rules_for_game(Profile(rules), facts())
        == "r&is:zaton;r&not:l08_yantar,pripyat"
    )
    assert map_rules_for_game(Profile(), facts()) == NO_MAP_RULES


def test_map_rules_send_each_or_part():
    rules = [
        rule(
            ("map", "is", ["zaton"]),
            "or",
            ("faction", "is", ["monolith"]),  # not this squad: left out
            "or",
            ("map", "is", ["jupiter"]),
            ("squad", "is", ["veteran"]),
        )
    ]
    assert (
        map_rules_for_game(Profile(rules), facts())
        == "r&is:zaton;r&is:jupiter"
    )


def test_map_rules_keep_order_and_accepts():
    rules = [
        rule(("map", "is", ["jupiter"]), action="accept"),
        rule(("squad", "is", ["veteran"])),  # every other map
        rule(("map", "is", ["zaton"])),  # never read after a catch-all
    ]
    assert map_rules_for_game(Profile(rules), facts()) == "a&is:jupiter;r"


def test_only_accepts_send_nothing():
    rules = [rule(("map", "is", ["jupiter"]), action="accept")]
    assert map_rules_for_game(Profile(rules), facts()) == NO_MAP_RULES


def test_condition_from_dict_is_strict_about_types():
    assert Condition.from_dict({"field": "map"}) is None
    assert (
        Condition.from_dict(
            {"field": "size", "operator": "less_than", "values": ["21"]}
        )
        is None
    )


def test_blocked_players_by_nick_user_and_host():
    config = SimpleNamespace(
        bounty_rule_profiles={
            "Mine": {
                "rules": [],
                "blocked": {
                    "Wolf*": ["u:known", "h:1.2.3.4"],
                    "bad entry": [],
                    "Fox": "junk",
                    "Old": ["plainuser"],
                },
            }
        },
        bounty_rule_profile="Mine",
    )
    profile = active_profile(config)
    assert profile.blocked == {
        "Wolf*": ["u:known", "h:1.2.3.4"],
        "Fox": [],
        "Old": ["u:plainuser"],
    }
    assert blocking_entry(profile, "wolf_2", "x", "y") == "Wolf*"
    assert blocking_entry(profile, "Sheep", "Known", "y") == "Wolf*"
    assert blocking_entry(profile, "Sheep", "x", "1.2.3.4") == "Wolf*"
    assert blocking_entry(profile, "BigWolf", "x", "y") is None
    assert learn_address(profile, "Fox", "fox-pc", "5.5.5.5")
    assert not learn_address(profile, "Fox", "fox-pc", "5.5.5.5")
    assert profile.blocked["Fox"] == ["u:fox-pc", "h:5.5.5.5"]
    assert blocking_entry(profile, "NewNick", "other", "5.5.5.5") == "Fox"
    copied = profile.copy()
    copied.blocked["Fox"].append("x")
    assert len(profile.blocked["Fox"]) == 2


def test_who_can_attack_ties_a_nick_to_its_first_address():
    profile = Profile(allowed={"Bear": [], "Wolf*": []})
    assert allowing_entry(profile, "bear", "bear-pc", "1.1.1.1") == "Bear"
    assert learn_address(profile, "Bear", "bear-pc", "1.1.1.1", allowed=True)
    assert not learn_address(profile, "Bear", "x", "2.2.2.2", allowed=True)
    assert allowing_entry(profile, "Bear", "x", "2.2.2.2") is None
    assert allowing_entry(profile, "NewNick", "bear-pc", "3.3.3.3") == "Bear"
    # a pattern lets anyone matching in and learns nothing
    assert not learn_address(profile, "Wolf*", "a", "b", allowed=True)
    assert allowing_entry(profile, "Wolf_2", "b", "c") == "Wolf*"
    assert allowing_entry(profile, "Fox", "c", "d") is None


def test_wave_size_limits():
    assert ProfileSettings().wave_size == 4
    assert ProfileSettings.from_dict({"wave_size": 1}).wave_size == 3
    assert ProfileSettings.from_dict({"wave_size": 99}).wave_size == 20

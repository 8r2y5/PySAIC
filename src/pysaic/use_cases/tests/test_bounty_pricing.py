import pytest

from pysaic.enums import RankEnum, ReputationEnum
from pysaic.use_cases.bounty_pricing import (
    FACTION_ATTITUDES,
    FACTION_MULTIPLIERS,
    PRICE_CAP,
    REPUTATION_MULTIPLIERS,
    LocationMode,
    Standing,
    calculate_price,
    map_multiplier,
    reputation_multiplier,
)

CHEAPEST = dict(
    rank=RankEnum.novice,
    reputation=ReputationEnum.st_reputation_very_bad,
    standing=Standing.hostile,
    map_id="l01_escape",
    faction="stalker",
    tier="novice",
    size=4,
    mode=LocationMode.current_map,
)


def price(**changes):
    return calculate_price(**{**CHEAPEST, **changes})


def test_base_price():
    # 50,000 x 1 x 1 (neutral faction, Very Bad) x 1 x 1 x 1.25 (Cordon)
    result = price()
    assert result.total == 62_500
    assert not result.capped
    assert [what for what, _ in result.breakdown] == [
        "rank",
        "reputation",
        "faction",
        "tier",
        "map",
        "standing",
        "size",
        "follow",
    ]


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({"rank": RankEnum.legend}, 62_500 * 74.1),
        ({"size": 20}, 62_500 * 5),
        ({"size": 1}, 62_500 / 4),
        ({"follow": True}, 62_500 * 2.5),
        ({"mode": LocationMode.specific_map}, 62_500),
        ({"tier": "alpha"}, 62_500 * 2.6),
        ({"faction": "isg"}, 62_500 * 3.5),
        ({"standing": Standing.neutral}, 62_500 * 1.35),
        ({"standing": Standing.own}, 62_500 * 2),
        ({"map_id": "l04u_labx18"}, 50_000 * 0.7),
        ({"map_id": "l12_stancia"}, 50_000 * 0.75),
        ({"map_id": "zaton"}, 50_000 * 0.9),
    ],
)
def test_single_multiplier(changes, expected):
    assert price(**changes).total == round(expected)


def test_reputation_depends_on_hired_faction():
    excellent = ReputationEnum.st_reputation_excellent
    assert reputation_multiplier(excellent, "dolg") == 2.60
    assert reputation_multiplier(excellent, "freedom") == 2.00
    assert reputation_multiplier(excellent, "monolith") == 1.25
    terrible = ReputationEnum.st_reputation_terrible
    assert reputation_multiplier(terrible, "army") == 0.70


def test_cap():
    result = price(
        rank=RankEnum.legend,
        reputation=ReputationEnum.st_reputation_excellent,
        faction="isg",
        tier="alpha",
        size=20,
        follow=True,
        standing=Standing.own,
    )
    assert result.total == PRICE_CAP
    assert result.capped


@pytest.mark.parametrize(
    "changes",
    [
        {"map_id": "l05_bar"},  # Rostok: never
        {"rank": RankEnum.unknown},
        {"reputation": ReputationEnum.unknown},
        {"faction": "zombied"},
        {"faction": "../stalker"},
        {"tier": "experienced"},
        {"size": 0},
        {"size": 21},
        {"size": 4.0},
        {"size": "4"},
        {"standing": "x"},
        {"mode": "teleport"},
        {"mode": "follow"},
        {"follow": 1},
    ],
)
def test_refused(changes):
    assert price(**changes) is None


def test_tables_cover_every_faction_and_reputation():
    assert FACTION_ATTITUDES.keys() == FACTION_MULTIPLIERS.keys()
    known = set(ReputationEnum) - {ReputationEnum.unknown}
    assert set(REPUTATION_MULTIPLIERS) == known


@pytest.mark.parametrize(
    "map_id, expected",
    [
        ("l09_deadcity", 1.25),
        ("pripyat", 1.25),
        ("l11_pripyat", 0.85),  # Outskirts
        ("l13_generators", 0.85),
        ("grimwood", 0.85),
        ("some_modded_map", 0.85),
        ("l12_stancia_2", 0.75),
        ("zaton", 0.90),
        ("labx8", 0.70),
        ("l05_bar", None),
    ],
)
def test_map_multiplier(map_id, expected):
    assert map_multiplier(map_id) == expected

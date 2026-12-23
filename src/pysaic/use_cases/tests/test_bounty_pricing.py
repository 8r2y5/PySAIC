import pytest

from pysaic.enums import RankEnum, ReputationEnum
from pysaic.use_cases.bounty_pricing import (
    DEFAULT_TABLES,
    FACTION_ATTITUDES,
    FACTION_MULTIPLIERS,
    FEELING_ROWS,
    PRICE_CAP,
    REPUTATION_MULTIPLIERS,
    TARGET_ORDER,
    LocationMode,
    PriceTables,
    Standing,
    calculate_price,
    feeling_multiplier,
    map_multiplier,
    overkill_multiplier,
    reputation_multiplier,
    size_multiplier,
)

CHEAPEST = dict(
    rank=RankEnum.novice,
    reputation=ReputationEnum.st_reputation_very_bad,
    target_faction="bandit",  # Loners: enemy, x1
    map_id="l01_escape",
    faction="stalker",
    tier="novice",
    size=4,
    mode=LocationMode.current_map,
)


# CHEAPEST in Cordon
CORDON = 40_000 * 0.5 * 0.85 * 0.9 * 0.8 * 1.1 * 0.85


def price(**changes):
    return calculate_price(**{**CHEAPEST, **changes})


def test_base_price():
    # Novice, Very Bad (neutral faction), Loners, Novice squad, Cordon, enemy
    result = price()
    assert result.total == round(CORDON)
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
        "overkill",
    ]


@pytest.mark.parametrize(
    "changes, expected",
    [
        ({"rank": RankEnum.legend}, CORDON / 0.5 * 1.8),
        ({"size": 20}, CORDON * 9.52),
        ({"size": 1}, CORDON / 4),
        ({"follow": True}, CORDON * 1.6),
        ({"mode": LocationMode.specific_map}, CORDON),
        ({"tier": "alpha"}, CORDON / 0.8 * 1.5 * 2),  # overkill on a Novice
        # Unknown Faction is criminal: x0.95 for Very Bad, not x0.85
        ({"faction": "isg"}, CORDON / 0.85 * 0.95 / 0.9 * 2),
        ({"target_faction": "dolg"}, CORDON / 0.85),
        ({"target_faction": "stalker"}, CORDON / 0.85 * 1.8),
        ({"map_id": "l04u_labx18"}, CORDON / 1.1 * 0.85),
        ({"map_id": "l12_stancia"}, CORDON / 1.1 * 0.9),
        ({"map_id": "zaton"}, CORDON / 1.1 * 0.95),
    ],
)
def test_single_multiplier(changes, expected):
    assert price(**changes).total == round(expected)


@pytest.mark.parametrize(
    "rank, tier, expected",
    [
        (RankEnum.novice, "novice", 1.0),
        (RankEnum.novice, "advanced", 1.25),
        (RankEnum.trainee, "veteran", 1.5),
        (RankEnum.novice, "alpha", 2.0),
        (RankEnum.experienced, "alpha", 1.5),
        (RankEnum.veteran, "alpha", 1.25),
        (RankEnum.legend, "alpha", 1.0),
        (RankEnum.legend, "novice", 1.0),  # under the target: no discount
        (RankEnum.unknown, "alpha", None),
    ],
)
def test_overkill(rank, tier, expected):
    assert overkill_multiplier(rank, tier) == expected


def test_reputation_depends_on_hired_faction():
    excellent = ReputationEnum.st_reputation_excellent
    assert reputation_multiplier(excellent, "dolg") == 2.00
    assert reputation_multiplier(excellent, "freedom") == 1.70
    assert reputation_multiplier(excellent, "monolith") == 1.20
    terrible = ReputationEnum.st_reputation_terrible
    assert reputation_multiplier(terrible, "army") == 0.70


def test_a_price_below_one_ruble_is_refused():
    tiny = PriceTables(
        rank={rank: 0.1 for rank in DEFAULT_TABLES.rank},
        cap=1_000,
    )
    result = price(base_price=1, tables=tiny, size=1)
    assert result is None


DEAREST = dict(
    rank=RankEnum.legend,
    reputation=ReputationEnum.st_reputation_excellent,
    faction="isg",
    tier="alpha",
    size=20,
    follow=True,
    target_faction="isg",
)


def test_the_balance():
    # about 10,000 RU a man for an ordinary squad...
    ordinary = price(
        rank=RankEnum.professional,
        reputation=ReputationEnum.st_reputation_neutral,
        faction="killer",
        tier="advanced",
        target_faction="stalker",
    )
    assert ordinary.total == 41_140
    # ...and about 10 million for the dearest one
    dearest = price(**DEAREST)
    assert dearest.total == 9_554_485
    assert not dearest.capped


def test_numbers_cost_more_and_more():
    assert [size_multiplier(men) for men in (1, 4, 8, 12, 16, 20)] == [
        0.25,
        1.0,
        2.64,
        4.66,
        6.96,
        9.52,
    ]


def test_small_squads_cost_as_much_as_one_big_one():
    one_big = price(size=20).total
    in_parts = (
        price(size=7).total
        + price(size=7, already=7).total
        + price(size=6, already=14).total
    )
    assert in_parts == pytest.approx(one_big, rel=0.005)


def test_cap():
    result = price(**DEAREST, relation=Standing.friendly)
    assert result.total == PRICE_CAP
    assert result.capped


@pytest.mark.parametrize(
    "changes",
    [
        {"rank": RankEnum.unknown},
        {"reputation": ReputationEnum.unknown},
        {"faction": "zombied"},
        {"faction": "../stalker"},
        {"tier": "experienced"},
        {"size": 0},
        {"size": 21},
        {"size": 4.0},
        {"size": "4"},
        {"target_faction": "zombied"},
        {"mode": "teleport"},
        {"mode": "follow"},
        {"follow": 1},
    ],
)
def test_refused(changes):
    assert price(**changes) is None


def test_tables_cover_every_faction_and_reputation():
    assert FACTION_ATTITUDES.keys() == FACTION_MULTIPLIERS.keys()
    assert FEELING_ROWS.keys() == FACTION_MULTIPLIERS.keys()
    assert set(TARGET_ORDER) == FACTION_MULTIPLIERS.keys()
    assert all(len(row) == len(TARGET_ORDER) for row in FEELING_ROWS.values())
    known = set(ReputationEnum) - {ReputationEnum.unknown}
    assert set(REPUTATION_MULTIPLIERS) == known


@pytest.mark.parametrize(
    "map_id, expected",
    [
        ("l09_deadcity", 1.10),
        ("pripyat", 1.10),
        ("l11_pripyat", 0.95),  # Outskirts
        ("l13_generators", 0.95),
        ("grimwood", 0.95),
        ("some_modded_map", 0.95),
        ("l12_stancia_2", 0.90),
        ("zaton", 0.95),
        ("labx8", 0.85),
        ("l05_bar", 1.10),  # Rostok, if the target allows it
    ],
)
def test_map_multiplier(map_id, expected):
    assert map_multiplier(map_id) == expected


@pytest.mark.parametrize(
    "faction, target_faction, expected",
    [
        ("dolg", "freedom", 0.70),
        ("dolg", "csky", 0.70),
        ("dolg", "army", 1.80),
        ("army", "ecolog", 1.80),
        ("killer", "isg", 1.00),
        ("isg", "isg", 2.20),
        ("isg", "ecolog", 1.40),
        ("ecolog", "isg", 1.40),
        ("bandit", "renegade", 1.80),
        ("freedom", "renegade", 0.70),
        ("stalker", "monolith", 0.85),
        ("greh", "monolith", 1.40),
        ("monolith", "greh", 1.40),
        ("dolg", "zombied", None),
        ("zombied", "dolg", None),
    ],
)
def test_feeling_multiplier(faction, target_faction, expected):
    assert feeling_multiplier(faction, target_faction) == expected

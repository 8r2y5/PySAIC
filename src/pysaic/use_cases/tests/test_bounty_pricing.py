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
    calculate_price,
    feeling_multiplier,
    map_multiplier,
    overkill_multiplier,
    reputation_multiplier,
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
CORDON = 33_750


def price(**changes):
    return calculate_price(**{**CHEAPEST, **changes})


def test_base_price():
    # 30,000 x 1 x 0.9 (neutral faction, Very Bad) x 1 x 1 x 1.25 (Cordon)
    result = price()
    assert result.total == CORDON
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
        ({"rank": RankEnum.legend}, CORDON * 74.1),
        ({"size": 20}, CORDON * 5),
        ({"size": 1}, CORDON / 4),
        ({"follow": True}, CORDON * 2.5),
        ({"mode": LocationMode.specific_map}, CORDON),
        ({"tier": "alpha"}, CORDON * 2.6 * 2),  # overkill on a Novice
        # Unknown Faction is criminal: x0.95 for Very Bad, not x0.9
        ({"faction": "isg"}, CORDON / 0.9 * 0.95 * 3.5),
        ({"target_faction": "dolg"}, CORDON * 1.35),
        ({"target_faction": "stalker"}, CORDON * 2),
        ({"map_id": "l04u_labx18"}, 30_000 * 0.9 * 0.7),
        ({"map_id": "l12_stancia"}, 30_000 * 0.9 * 0.75),
        ({"map_id": "zaton"}, 30_000 * 0.9 * 0.9),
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
    assert reputation_multiplier(excellent, "dolg") == 2.60
    assert reputation_multiplier(excellent, "freedom") == 2.00
    assert reputation_multiplier(excellent, "monolith") == 1.25
    terrible = ReputationEnum.st_reputation_terrible
    assert reputation_multiplier(terrible, "army") == 0.75


def test_a_price_below_one_ruble_is_refused():
    tiny = PriceTables(
        rank={rank: 0.1 for rank in DEFAULT_TABLES.rank},
        cap=1_000,
    )
    result = price(base_price=1, tables=tiny, size=1)
    assert result is None


def test_cap():
    result = price(
        rank=RankEnum.legend,
        reputation=ReputationEnum.st_reputation_excellent,
        faction="isg",
        tier="alpha",
        size=20,
        follow=True,
        target_faction="isg",
    )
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
        ("l09_deadcity", 1.25),
        ("pripyat", 1.25),
        ("l11_pripyat", 0.85),  # Outskirts
        ("l13_generators", 0.85),
        ("grimwood", 0.85),
        ("some_modded_map", 0.85),
        ("l12_stancia_2", 0.75),
        ("zaton", 0.90),
        ("labx8", 0.70),
        ("l05_bar", 1.25),  # Rostok, if the target allows it
    ],
)
def test_map_multiplier(map_id, expected):
    assert map_multiplier(map_id) == expected


@pytest.mark.parametrize(
    "faction, target_faction, expected",
    [
        ("dolg", "freedom", 0.80),
        ("dolg", "csky", 0.80),
        ("dolg", "army", 2.00),
        ("army", "ecolog", 2.00),
        ("killer", "isg", 1.10),
        ("isg", "isg", 3.50),
        ("isg", "ecolog", 1.50),
        ("ecolog", "isg", 1.50),
        ("bandit", "renegade", 2.00),
        ("freedom", "renegade", 0.80),
        ("stalker", "monolith", 1.00),
        ("greh", "monolith", 1.50),
        ("monolith", "greh", 1.50),
        ("dolg", "zombied", None),
        ("zombied", "dolg", None),
    ],
)
def test_feeling_multiplier(faction, target_faction, expected):
    assert feeling_multiplier(faction, target_faction) == expected

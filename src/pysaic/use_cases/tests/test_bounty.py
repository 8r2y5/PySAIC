import pytest

from pysaic.enums import RankEnum, ReputationEnum
from pysaic.use_cases.bounty import (
    BountyPriceRequest,
    BountyTestRequest,
    describe_price,
    describe_status,
    parse_bounty_price,
    parse_bounty_test,
    remember_contract,
    sent_contracts,
)
from pysaic.use_cases.bounty_pricing import (
    LocationMode,
    Standing,
    calculate_price,
)


@pytest.mark.parametrize(
    "params, faction, tier, size",
    [
        ("duty alpha", "dolg", "alpha", 4),
        ("Sin veteran 20", "greh", "veteran", 20),
        ("unknown novice 1", "isg", "novice", 1),
        ("merc advanced 7", "killer", "advanced", 7),
    ],
)
def test_parse_ok(params, faction, tier, size):
    request = parse_bounty_test(params)
    assert isinstance(request, BountyTestRequest)
    assert (request.faction, request.tier, request.size) == (
        faction,
        tier,
        size,
    )
    assert request.to_game_line() == (
        f"Bounty/Spawn/{request.contract_id}/{faction}/{tier}/{size}"
    )
    assert request.contract_id.isalnum()


@pytest.mark.parametrize(
    "params",
    [
        None,
        "",
        "duty",
        "zombie novice",
        "duty legend",
        "duty alpha 0",
        "duty alpha 21",
        "duty alpha x",
        "duty alpha 4 extra",
        "duty alpha -1",
    ],
)
def test_parse_errors(params):
    assert isinstance(parse_bounty_test(params), str)


@pytest.fixture(autouse=True)
def known_contract():
    remember_contract(BountyTestRequest("abcd1234", "isg", "alpha", 4))
    yield
    sent_contracts.clear()


@pytest.mark.parametrize(
    "line, expected",
    [
        (
            "Spawned/abcd1234/1/4",
            "Unknown Faction squad #abcd: wave 1 arrived (4 members).",
        ),
        ("Alive/abcd1234/2/8", "Unknown Faction squad #abcd: 2 of 8 left."),
        ("Wiped/abcd1234", "Unknown Faction squad #abcd wiped out."),
        (
            "Despawned/abcd1234",
            "Unknown Faction squad #abcd gave up and left.",
        ),
        (
            "Failed/abcd1234/too_many",
            "Unknown Faction squad #abcd failed: "
            "too many bounty contracts at once.",
        ),
        ("Alive/zzzz9999/1/4", "Bounty squad #zzzz: 1 of 4 left."),
        (
            "Died/abcd1234/4011/isg_alpha_1/actor/online",
            "Unknown Faction squad #abcd: isg_alpha_1 (id 4011) "
            "killed by you, online.",
        ),
        (
            "Died/abcd1234/4011/isg_alpha_1/monolith:mono_sniper/offline",
            "Unknown Faction squad #abcd: isg_alpha_1 (id 4011) "
            "killed by Monolith (mono_sniper), offline.",
        ),
        (
            "Died/abcd1234/4011/isg_alpha_1/self/storm",
            "Unknown Faction squad #abcd: isg_alpha_1 (id 4011) "
            "killed by nobody (the Zone), storm.",
        ),
    ],
)
def test_describe_status(line, expected):
    assert describe_status(line) == expected


@pytest.mark.parametrize("line", ["Spawned/abc", "Nope/abc", "Alive", ""])
def test_describe_status_garbage(line):
    assert describe_status(line) is None


@pytest.mark.parametrize(
    "params, expected",
    [
        ("duty alpha", ("dolg", "alpha", 4, "current", False)),
        ("isg novice 12 follow", ("isg", "novice", 12, "current", True)),
        ("merc veteran FOLLOW", ("killer", "veteran", 4, "current", True)),
    ],
)
def test_parse_bounty_price(params, expected):
    request = parse_bounty_price(params)
    assert isinstance(request, BountyPriceRequest)
    assert tuple(request) == expected


@pytest.mark.parametrize("params", [None, "follow", "duty", "duty boss"])
def test_parse_bounty_price_errors(params):
    assert isinstance(parse_bounty_price(params), str)


def test_describe_price():
    price = calculate_price(
        rank=RankEnum.novice,
        reputation=ReputationEnum.st_reputation_bad,
        standing=Standing.hostile,
        map_id="l01_escape",
        faction="stalker",
        tier="novice",
        size=8,
        mode=LocationMode.current_map,
    )
    text = describe_price(price)
    assert text.startswith("Bounty price: 71,250 RU. 30,000 x")
    assert "size x2" in text
    assert describe_price(None).startswith("No price")

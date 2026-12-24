import dataclasses
import json

import pytest

from pysaic.enums import RankEnum, ReputationEnum
from pysaic.use_cases import bounty_state
from pysaic.use_cases.bounty_pricing import (
    DEFAULT_TABLES,
    LocationMode,
    Standing,
)
from pysaic.use_cases.bounty_state import (
    BountyContract,
    BountyContractStore,
    ContractStatus,
    parse_info,
    price_for_target,
)

GOOD_INFO = (
    "stalker/army:e,bandit:e,csky:n,dolg:n,ecolog:f,freedom:n,greh:n,"
    "isg:n,killer:n,monolith:e,renegade:e,stalker:o"
)


def test_parse_info():
    info = parse_info(GOOD_INFO, now=5.0)
    assert info.base_faction == "stalker"
    assert info.received_at == 5.0


@pytest.mark.parametrize(
    "line",
    [
        "",
        "stalker",
        "zombied/" + GOOD_INFO.partition("/")[2],
        GOOD_INFO + "," * 500,  # too long
    ],
)
def test_parse_info_refuses(line):
    assert parse_info(line) is None


def target_price(info, **changes):
    values = dict(
        rank=RankEnum.novice,
        reputation=ReputationEnum.st_reputation_very_bad,
        map_id="l01_escape",
        faction="army",
        tier="novice",
        size=4,
        mode=LocationMode.current_map,
    )
    return price_for_target(info, **{**values, **changes})


def test_price_uses_target_faction_and_game_relation():
    info = parse_info(GOOD_INFO)
    # army on a Loner: lawful, Very Bad 0.80, strength 1.25, hated 0.70
    # x the game's relation (army:e) 0.85, Novice 0.5 and 0.8, Cordon 1.1
    assert target_price(info).total == pytest.approx(
        40_000 * 0.8 * 1.25 * 0.7 * 0.85 * 0.5 * 0.8 * 1.1, abs=1
    )
    friendly = target_price(info, faction="ecolog")  # ecolog:f
    assert ("standing", 1.8 * 1.25) in friendly.breakdown
    off = dataclasses.replace(DEFAULT_TABLES, use_relations=False)
    friendly = target_price(info, faction="ecolog", tables=off)
    assert ("standing", 1.8) in friendly.breakdown


def test_bad_standings_are_priced_from_the_table_alone():
    info = parse_info("stalker/army:x,zombied:e,dolg:f,dolg:e,,ecolog")
    assert dict(info.standings) == {"dolg": Standing.friendly}
    plain = target_price(info, faction="army")
    assert ("standing", 0.7) in plain.breakdown


def test_no_price_while_stale():
    assert target_price(None) is None


def contract(**changes):
    values = dict(
        contract_id="abc123",
        sender_nick="Wolf",
        sender_user="user-1",
        faction="dolg",
        tier="veteran",
        size=8,
        mode=LocationMode.next_map,
        follow=True,
        map_id="l01_escape",
        price=123_456,
    )
    return BountyContract(**{**values, **changes})


def test_store_round_trip(tmp_path):
    path = tmp_path / "bounty_contracts.json"
    store = BountyContractStore(path)
    assert store.add(contract())
    assert not store.add(contract())  # same id never twice
    assert store.set_status("abc123", ContractStatus.active)

    loaded = BountyContractStore(path)
    loaded.load()
    again = loaded.get("abc123")
    assert again.status == ContractStatus.active
    assert again.mode == LocationMode.next_map
    assert again.follow
    assert again.price == 123_456
    assert [item.contract_id for item in loaded.open_contracts()] == ["abc123"]


def test_mark_spawned(tmp_path):
    store = BountyContractStore(tmp_path / "contracts.json")
    store.add(contract())
    store.mark_spawned("abc123")
    assert store.get("abc123").spawned
    store.set_status("abc123", ContractStatus.finished)
    store.mark_spawned("missing")  # no error


def test_closed_contract_stays_closed(tmp_path):
    store = BountyContractStore(tmp_path / "contracts.json")
    store.add(contract())
    assert store.set_status("abc123", ContractStatus.finished)
    assert not store.set_status("abc123", ContractStatus.active)
    assert not store.set_status("missing", ContractStatus.active)
    assert list(store.open_contracts()) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"contract_id": "../x"},
        {"contract_id": "x" * 33},
        {"sender_nick": ""},
        {"faction": "zombied"},
        {"tier": "boss"},
        {"size": 0},
        {"size": 21},
        {"price": 0},
        {"price": 1.5},
    ],
)
def test_invalid_contract_refused(tmp_path, changes):
    store = BountyContractStore(tmp_path / "contracts.json")
    assert not store.add(contract(**changes))


def test_load_drops_edited_entries(tmp_path):
    path = tmp_path / "contracts.json"
    good = contract().to_json()
    path.write_text(
        json.dumps(
            [
                good,
                {**good, "contract_id": "b", "price": -5},
                {**good, "contract_id": "c", "status": "hacked"},
                {**good, "contract_id": "d", "extra": 1},
                {**good, "contract_id": "e", "spawned": "yes"},
                {key: value for key, value in good.items() if key != "price"},
                # written before a field with a default existed: still fine
                {
                    key: value
                    for key, value in {**good, "contract_id": "f"}.items()
                    if key != "spawned"
                },
                "junk",
            ]
        ),
        encoding="utf-8",
    )
    store = BountyContractStore(path)
    store.load()
    assert [item.contract_id for item in store.open_contracts()] == [
        "abc123",
        "f",
    ]


@pytest.mark.parametrize("text", ["not json", "{}", "null"])
def test_load_bad_file(tmp_path, text):
    path = tmp_path / "contracts.json"
    path.write_text(text, encoding="utf-8")
    store = BountyContractStore(path)
    store.load()
    assert list(store.open_contracts()) == []


def test_load_missing_file(tmp_path):
    store = BountyContractStore(tmp_path / "nothing.json")
    store.load()
    assert store.get("abc123") is None


def test_prune_keeps_open_contracts(tmp_path, monkeypatch):
    monkeypatch.setattr(bounty_state, "MAX_STORED_CONTRACTS", 3)
    store = BountyContractStore(tmp_path / "contracts.json")
    store.add(contract(contract_id="open1"))
    store.add(contract(contract_id="open2"))
    for index in range(3):
        store.add(contract(contract_id=f"done{index}"))
        store.set_status(f"done{index}", ContractStatus.finished)
    kept = {item["contract_id"] for item in json.loads(store.path.read_text())}
    assert {"open1", "open2"} <= kept
    assert len(kept) == 3


def test_a_contract_saved_with_the_old_limit_still_loads():
    contract = BountyContract(
        contract_id="abc",
        sender_nick="Wolf",
        sender_user="wolfpc",
        faction="dolg",
        tier="veteran",
        size=4,
        mode=LocationMode.current_map,
        map_id="l01_escape",
        price=1000,
        paid=True,
    )
    saved = {**contract.to_json(), "max_contracts": 3}
    assert BountyContract.from_json(saved) == contract


def test_prune_drops_money_still_owed_last(tmp_path, monkeypatch):
    # room for the two and the one being added
    monkeypatch.setattr(bounty_state, "MAX_STORED_CONTRACTS", 3)
    store = BountyContractStore(tmp_path / "contracts.json")
    store.add(contract(contract_id="refund", paid=True))
    store.set_status("refund", ContractStatus.cancelled, refund_due=True)
    store.add(contract(contract_id="reward", paid=True))
    store.get("reward").reward_at = 5.0
    store.set_status("reward", ContractStatus.finished)
    for index in range(3):  # confirmed, never paid
        store.add(contract(contract_id=f"unpaid{index}", paid=False))
        store.set_status(
            f"unpaid{index}", ContractStatus.cancelled, refund_due=True
        )
    assert store.get("refund") and store.get("reward")

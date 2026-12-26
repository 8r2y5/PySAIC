"""Bounty price profiles: files, clamping, and the price they give."""

import pytest

from pysaic.enums import RankEnum, ReputationEnum
from pysaic.use_cases.bounty_price_profiles import (
    DEFAULT_PROFILE,
    MAX_FILE_SIZE,
    active_tables,
    clamp_multiplier,
    delete_profile,
    load_profiles,
    rename_profile,
    save_profile,
    tables_from_dict,
    tables_to_dict,
    valid_profile_name,
)
from pysaic.use_cases.bounty_pricing import (
    DEFAULT_TABLES,
    PRICE_CAP,
    LocationMode,
    MapGroup,
    Standing,
    calculate_price,
)


def price(tables=DEFAULT_TABLES, **changes):
    values = dict(
        rank=RankEnum.novice,
        reputation=ReputationEnum.st_reputation_very_bad,
        target_faction="bandit",
        map_id="l01_escape",
        faction="stalker",
        tier="novice",
        size=4,
        mode=LocationMode.current_map,
        tables=tables,
    )
    return calculate_price(**{**values, **changes})


def test_round_trip_keeps_every_value():
    assert tables_from_dict(tables_to_dict(DEFAULT_TABLES)) == DEFAULT_TABLES


def test_broken_file_takes_the_defaults():
    for data in (None, [], "x", {"rank": "x", "reputation": [1, 2]}):
        assert tables_from_dict(data) == DEFAULT_TABLES


@pytest.mark.parametrize(
    "value, expected",
    [
        (2, 2.0),
        (1.234, 1.23),
        (0.01, 0.10),
        (-5, 0.10),
        (50, 10.0),
        (float("inf"), 10.0),
        pytest.param(10**400, 10.0, id="huge"),
        (float("nan"), 1.5),
        (True, 1.5),
        ("3", 1.5),
        (None, 1.5),
    ],
)
def test_multipliers_are_clamped(value, expected):
    assert clamp_multiplier(value, 1.5) == expected


def test_profile_changes_the_price():
    data = tables_to_dict(DEFAULT_TABLES)
    data["rank"]["novice"] = 2
    data["map"]["populated"] = 1
    data["feeling"]["enemy"] = 0.5
    tables = tables_from_dict(data)
    # rank 2, Very Bad 0.85, Loners 0.9, Novice squad 0.8, enemy 0.5
    assert price(tables).total == round(40_000 * 2 * 0.85 * 0.9 * 0.8 * 0.5)
    assert (
        tables_from_dict({"rank": {"legend": 500}}).rank[RankEnum.legend]
        == 100.0
    )
    assert tables_from_dict({"faction": {"isg": 500}}).faction["isg"] == 10
    assert tables.maps[MapGroup.populated] == 1.0


def test_cap_from_the_profile_never_above_the_protocol_cap():
    assert tables_from_dict({"cap": 10**12}).cap == PRICE_CAP
    assert tables_from_dict({"cap": 5}).cap == 1_000
    tables = tables_from_dict({"cap": 2_000})
    result = price(tables)
    assert result.total == 2_000
    assert result.capped


@pytest.mark.parametrize(
    "name, valid",
    [
        ("Gamma", True),
        ("My pack (v2)", True),
        ("default", False),
        ("../evil", False),
        ("a/b", False),
        ("a\\b", False),
        (" padded", False),
        ("", False),
        ("x" * 33, False),
        (None, False),
    ],
)
def test_profile_names_are_safe_file_names(name, valid):
    assert valid_profile_name(name) == valid


def test_files(tmp_path):
    data = tables_to_dict(DEFAULT_TABLES)
    data["follow"] = 3
    tables = tables_from_dict(data)
    assert save_profile("Gamma", tables, tmp_path)
    assert (tmp_path / "Gamma.yml").exists()
    profiles = load_profiles(tmp_path)
    assert list(profiles) == [DEFAULT_PROFILE, "Gamma"]
    assert profiles["Gamma"].follow == 3.0
    assert rename_profile("Gamma", "Zona", tmp_path)
    assert list(load_profiles(tmp_path)) == [DEFAULT_PROFILE, "Zona"]
    assert delete_profile("Zona", tmp_path)
    assert list(load_profiles(tmp_path)) == [DEFAULT_PROFILE]
    assert not save_profile("../x", tables, tmp_path)


def test_bad_files_are_skipped(tmp_path):
    (tmp_path / "Broken.yml").write_text("rank: [", encoding="utf-8")
    (tmp_path / "Date.yml").write_text("cap: 2026-13-45")
    (tmp_path / "Deep.yml").write_text("[" * 8000)
    (tmp_path / "Huge.yml").write_text("#" * (MAX_FILE_SIZE + 1))
    (tmp_path / "bad name!.yml").write_text("follow: 3")
    (tmp_path / "Default.yml").write_text("follow: 3")
    (tmp_path / "Odd.yml").write_text("follow: 99\nrank: {novice: x}")
    profiles = load_profiles(tmp_path)
    assert list(profiles) == [DEFAULT_PROFILE, "Odd"]
    assert profiles["Odd"].follow == 10.0
    assert profiles["Odd"].rank == DEFAULT_TABLES.rank
    assert profiles[DEFAULT_PROFILE] is DEFAULT_TABLES


class _Config:
    def __init__(self, name):
        self.bounty_price_profile = name


def test_active_tables(tmp_path):
    tables = tables_from_dict({"follow": 4})
    save_profile("Gamma", tables, tmp_path)
    assert active_tables(_Config("Gamma"), tmp_path) == tables
    assert active_tables(_Config(""), tmp_path) is DEFAULT_TABLES
    assert active_tables(_Config("Gone"), tmp_path) is DEFAULT_TABLES
    assert active_tables(_Config("../Gamma"), tmp_path) is DEFAULT_TABLES


def test_game_relations_can_be_switched_off():
    assert DEFAULT_TABLES.use_relations
    tables = tables_from_dict({"game_relations": False})
    assert not tables.use_relations
    assert tables_from_dict({"game_relations": "no"}).use_relations
    assert (
        tables_from_dict({"relation": {"friendly": 99}}).relations[
            Standing.friendly
        ]
        == 10.0
    )
    liked = price(tables=DEFAULT_TABLES, relation=Standing.friendly).total
    assert liked == pytest.approx(price().total * 1.25, abs=1)
    assert price(tables=tables, relation=Standing.friendly) == price(tables)

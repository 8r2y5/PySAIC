import shutil
from unittest.mock import Mock

import inject
import pytest

from pysaic.crc_strings import use_case
from pysaic.crc_strings.use_case import (
    CUSTOM_REGIONS_FILE,
    REGIONS_FILE,
    DeathMessageUseCase,
    region_name,
)
from pysaic.script_reader.entities import Death

CUSTOM_REGIONS = """<?xml version="1.0" encoding="UTF-8"?>
<root>
    <eng>
        <esc_smart_terrain_2_12><string>Noob Town</string></esc_smart_terrain_2_12>
        <my_modded_camp><string>Hidden Camp</string></my_modded_camp>
    </eng>
</root>
"""


@pytest.fixture(autouse=True)
def strings_dir(tmp_path, monkeypatch):
    """Load the bundled strings from a copy, with no injected State."""
    inject.clear()
    for xml in use_case.PATH.glob("*.xml"):
        shutil.copy(xml, tmp_path / xml.name)
    monkeypatch.setattr(use_case, "PATH", tmp_path)
    yield tmp_path
    inject.clear()


def _death(location="l01_escape", region=""):
    return Death(
        user_actor="actor_stalker",
        location=location,
        death_by="STALKER",
        meta="sim_default_stalker_1",
        region=region,
    )


def _level_phrase(death):
    return DeathMessageUseCase(
        Mock(), Mock(), "nick", death
    )._load_random_level()


def test_death_line_with_region():
    death = Death.from_line(
        "actor_stalker/l01_escape/STALKER/sim_default_stalker_1/esc_smart_terrain_2_12"
    )
    assert death.meta == "sim_default_stalker_1"
    assert death.region == "esc_smart_terrain_2_12"


def test_death_line_with_no_region_in_range():
    death = Death.from_line(
        "actor_stalker/l01_escape/STALKER/sim_default_stalker_1/"
    )
    assert death.meta == "sim_default_stalker_1"
    assert death.region == ""


def test_death_line_from_older_script_has_no_region():
    death = Death.from_line(
        "actor_stalker/l01_escape/STALKER/sim_default_stalker_1"
    )
    assert death.meta == "sim_default_stalker_1"
    assert death.region == ""


def test_known_region_has_english_name():
    assert region_name("esc_smart_terrain_2_12") == "Rookie Village"


@pytest.mark.parametrize("region_id", ["", "some_unnamed_smart"])
def test_region_without_name(region_id):
    assert region_name(region_id) is None


def test_bundled_regions_are_plain_latin():
    names = use_case._load_region_names(REGIONS_FILE)
    assert len(names) > 400
    for texts in names.values():
        for text in texts:
            assert text.isascii() or text == "Canteen №14", text


def test_custom_regions_add_and_override(strings_dir):
    (strings_dir / CUSTOM_REGIONS_FILE).write_text(
        CUSTOM_REGIONS, encoding="utf-8"
    )
    assert region_name("esc_smart_terrain_2_12") == "Noob Town"
    assert region_name("my_modded_camp") == "Hidden Camp"
    assert region_name("esc_smart_terrain_5_9") == "Grain Elevator"


def test_broken_custom_file_keeps_bundled_names(strings_dir):
    (strings_dir / CUSTOM_REGIONS_FILE).write_text(
        "<root><eng>", encoding="utf-8"
    )
    assert region_name("esc_smart_terrain_2_12") == "Rookie Village"


def test_report_names_map_and_region():
    phrase = _level_phrase(_death(region="esc_smart_terrain_2_12"))
    assert phrase.endswith(" near Rookie Village")
    assert "Cordon" in phrase


def test_report_without_region_names_only_the_map():
    phrase = _level_phrase(_death(region="some_unnamed_smart"))
    assert "near" not in phrase
    assert "Cordon" in phrase


def test_grimwood_uses_its_phrases(monkeypatch):
    monkeypatch.setattr(use_case, "choice", lambda sequence: sequence[0])
    assert _level_phrase(_death(location="grimwood")) == "around Grimwood"


def test_unknown_map_falls_back_to_its_id():
    phrase = _level_phrase(_death(location="my_modded_map"))
    assert phrase == "somewhere in the Zone (my_modded_map)"


def test_full_message_mentions_region(monkeypatch):
    config = Mock()
    config.death_report_type = "Random"
    monkeypatch.setattr(use_case, "choice", lambda seq: seq[0])
    message = DeathMessageUseCase(
        Mock(), config, "nick", _death(region="esc_smart_terrain_2_12")
    ).execute()
    assert "near Rookie Village" in message


@pytest.mark.parametrize("death_by", ["UNKNOWN", "SM_MODDED_MUTANT"])
def test_unknown_killer_gets_general_death(monkeypatch, death_by):
    config = Mock()
    config.death_report_type = "Random"
    generic = use_case.load_simple("death_generic.xml")
    death = Death(
        user_actor="actor_stalker",
        location="l01_escape",
        death_by=death_by,
        meta="x",
    )
    phrase = DeathMessageUseCase(
        Mock(), config, "nick", death
    )._load_random_death()
    assert phrase in generic
    assert DeathMessageUseCase(Mock(), config, "nick", death).execute()


def _message_from_format(monkeypatch, format_text):
    config = Mock()
    config.death_report_type = "Random"
    monkeypatch.setattr(
        DeathMessageUseCase,
        "_load_formats",
        classmethod(lambda cls: [use_case.tags_regexp.findall(format_text)]),
    )
    monkeypatch.setattr(use_case, "choice", lambda sequence: sequence[0])
    monkeypatch.setattr(use_case, "randint", lambda low, high: 1)
    return DeathMessageUseCase(
        Mock(), config, "brzys", _death(location="grimwood")
    ).execute()


def test_nick_at_start_keeps_its_case(monkeypatch):
    message = _message_from_format(monkeypatch, "$name $death $level.")
    assert "brzys " in message
    assert "Brzys" not in message


def test_other_sentence_start_is_capitalised(monkeypatch):
    message = _message_from_format(monkeypatch, "$level $name $death.")
    assert "Around Grimwood brzys " in message

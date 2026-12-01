"""
Travel messages: a chat line when a player changes maps, built from a random
travel_formats.xml template with the maps and (when known) the regions.
"""

from unittest.mock import Mock, patch

import pytest

from pysaic.crc_strings.use_case import (
    FALLBACK_TRAVEL_FORMAT,
    TRAVEL_TAG_REGEX,
    TravelMessageUseCase,
)
from pysaic.entities import TravelInfo
from pysaic.enums import DeathReportTypeEnum, LocationEnum
from pysaic.settings import END_OF_ACTOR_CHARACTER

ROOKIE_VILLAGE = "esc_smart_terrain_2_12"
VEHICLE_GRAVEYARD = "gar_smart_terrain_3_7"


@pytest.fixture(autouse=True)
def bundled_strings(mock_state):
    # read the strings shipped next to the code, not the player's copy
    mock_state.is_game_running = False


@pytest.fixture
def config():
    config = Mock()
    config.death_report_type = DeathReportTypeEnum.Random
    return config


def _message(mock_state, config, travel, template=None):
    use_case = TravelMessageUseCase(mock_state, config, "Balon", travel)
    if template is not None:
        with patch.object(
            TravelMessageUseCase, "_load_formats", return_value=[template]
        ):
            text = use_case.execute()
    else:
        text = use_case.execute()
    if text is None:
        return None
    return text.split(END_OF_ACTOR_CHARACTER, 1)[1]


def _templates():
    return TravelMessageUseCase._load_formats()


def test_there_are_many_templates():
    templates = _templates()
    assert len(templates) >= 10
    assert any("$region" in t for t in templates)
    assert any("$region" not in t and "$left" not in t for t in templates)


@pytest.mark.parametrize("template", _templates())
@patch("pysaic.crc_strings.use_case.randint", return_value=1)  # no remark
def test_every_template_fills_every_tag(
    _randint, mock_state, config, template
):
    travel = TravelInfo(
        "l01_escape", "l02_garbage", ROOKIE_VILLAGE, VEHICLE_GRAVEYARD
    )
    message = _message(mock_state, config, travel, template)
    assert "$" not in message
    assert "Balon" in message
    assert message[0].isupper()
    if "$region" in template:
        assert "Vehicle Graveyard" in message
    if "$left" in template:
        assert "Rookie Village" in message


@patch("pysaic.crc_strings.use_case.randint", return_value=1)
def test_nick_keeps_its_case(_randint, mock_state, config):
    travel = TravelInfo("l01_escape", "l02_garbage")
    use_case = TravelMessageUseCase(mock_state, config, "balon", travel)
    with patch.object(
        TravelMessageUseCase,
        "_load_formats",
        return_value=["$name $arrived $to."],
    ):
        message = use_case.execute().split(END_OF_ACTOR_CHARACTER, 1)[1]
    assert message.startswith("balon ")


@patch("pysaic.crc_strings.use_case.randint", return_value=1)
def test_region_templates_skipped_when_region_unknown(
    _randint, mock_state, config
):
    travel = TravelInfo("l01_escape", "l02_garbage")
    for _ in range(60):
        message = _message(mock_state, config, travel)
        assert "$" not in message
        assert "near Vehicle Graveyard" not in message


@patch("pysaic.crc_strings.use_case.randint", return_value=1)
def test_unnamed_region_counts_as_unknown(_randint, mock_state, config):
    travel = TravelInfo("l01_escape", "l02_garbage", "", "no_such_smart")
    message = _message(mock_state, config, travel, "$name near $region.")
    # the only template needs a region, so the plain fallback is used
    assert TRAVEL_TAG_REGEX.findall(FALLBACK_TRAVEL_FORMAT)
    assert message.startswith("Balon ")
    assert "no_such_smart" not in message


@patch("pysaic.crc_strings.use_case.randint", return_value=1)
def test_from_templates_skipped_when_old_map_unknown(
    _randint, mock_state, config
):
    travel = TravelInfo("unknown", "l02_garbage", ROOKIE_VILLAGE)
    message = _message(
        mock_state, config, travel, "$name came from $from, left $left."
    )
    assert "came from" not in message
    assert "Rookie Village" not in message


@pytest.mark.parametrize("location", ["unknown", "some_modded_map", ""])
def test_unknown_new_map_sends_nothing(mock_state, config, location):
    travel = TravelInfo("l01_escape", location)
    assert _message(mock_state, config, travel) is None


@patch("pysaic.crc_strings.use_case.randint", return_value=1)
def test_map_without_phrases_uses_its_name(_randint, mock_state, config):
    travel = TravelInfo("l01_escape", "l02_garbage")
    use_case = TravelMessageUseCase(mock_state, config, "Balon", travel)
    with patch.object(TravelMessageUseCase, "_load_phrases", return_value=[]):
        assert use_case._load_location() == "in Garbage"
        assert use_case._load_map_name(LocationEnum.l01_escape) == "Cordon"


def test_bare_map_name_drops_the_leading_word(mock_state, config):
    travel = TravelInfo("l01_escape", "l02_garbage")
    use_case = TravelMessageUseCase(mock_state, config, "Balon", travel)
    with patch.object(
        TravelMessageUseCase,
        "_load_phrases",
        return_value=["in the Garbage", "South of the CNPP"],
    ):
        for _ in range(20):
            assert (
                use_case._load_map_name(LocationEnum.l02_garbage)
                == "the Garbage"
            )


@patch("pysaic.crc_strings.use_case.randint", return_value=0)
def test_remark_is_added_sometimes(_randint, mock_state, config):
    travel = TravelInfo("l01_escape", "l02_garbage")
    message = _message(mock_state, config, travel, "$name $arrived $to.")
    assert message.count(".") >= 2


@patch("pysaic.crc_strings.use_case.randint", return_value=1)
def test_typo_in_player_template_is_skipped(_randint, mock_state, config):
    travel = TravelInfo("l01_escape", "l02_garbage")
    message = _message(mock_state, config, travel, "$name $arived $to.")
    assert "$" not in message

from unittest.mock import patch

import pytest

from pysaic.config import Config, Server
from pysaic.enums import FactionsEnum


@pytest.mark.parametrize(
    "name,faction,expected_avatar",
    (
        (
            "Dean_Sharp",
            FactionsEnum.Loner.name,
            "pysaic_icon_actor_stalker_51",
        ),
        ("Dima_Bolt", FactionsEnum.Loner.name, "crc_icon_actor_stalker_12"),
        (
            "Tomas_Loner",
            FactionsEnum.Loner.name,
            "pysaic_icon_actor_stalker_12",
        ),
        (
            "Dean_Sharp",
            FactionsEnum.Bandit.name,
            "pysaic_icon_actor_bandit_18",
        ),
        ("Dima_Bolt", FactionsEnum.Bandit.name, "crc_icon_actor_bandit_6"),
        (
            "Tomas_Loner",
            FactionsEnum.Bandit.name,
            "pysaic_icon_actor_bandit_35",
        ),
        (
            "Dean_Sharp",
            FactionsEnum.Mercenary.name,
            "pysaic_icon_actor_killer_22",
        ),
        ("Dima_Bolt", FactionsEnum.Mercenary.name, "crc_icon_actor_killer_6"),
        (
            "Tomas_Loner",
            FactionsEnum.Mercenary.name,
            "pysaic_icon_actor_killer_39",
        ),
    ),
)
def test_avatar_based_on_name(name, faction, expected_avatar, mock_server):
    # given
    config = Config.create_instance_from_config(
        {"nick": name, "current_faction": faction, "server": mock_server}
    )

    # when
    with patch.object(
        Config, "save_config", return_value=None
    ) as mock_save_config:
        config.recalculate_avatar()

    # then
    assert config.current_avatar == expected_avatar
    mock_save_config.assert_called_once_with()


SERVER_VERSION_1_CONFIG = {
    "host": "irc.slashnet.org",
    "port": 6697,
    "password": "",
    "channels": [{"name": "#crcr_english", "description": "English"}],
    "previous_channel": "#crcr_english",
    "commands": [],
    "version": 1,
}


@pytest.mark.parametrize(
    "version_1_config",
    (
        SERVER_VERSION_1_CONFIG,
        {
            key: value
            for key, value in SERVER_VERSION_1_CONFIG.items()
            if key != "version"
        },
    ),
)
def test_server_version_1_migrates_to_version_2_with_ssl_off(version_1_config):
    # when
    migrated_config = Server._migrate_to_current_version(version_1_config)

    # then
    assert migrated_config["version"] == 2
    assert migrated_config["ssl"] is False
    assert migrated_config["port"] == 6697
    assert "ssl" not in version_1_config


def test_server_version_2_keeps_ssl():
    # given
    version_2_config = {**SERVER_VERSION_1_CONFIG, "version": 2, "ssl": True}

    # when
    server = Server._create_instance_from_config(
        Server._migrate_to_current_version(version_2_config)
    )

    # then
    assert server.version == 2
    assert server.ssl is True


def test_server_load_config_saves_migrated_file():
    # given
    with (
        patch("builtins.open"),
        patch(
            "pysaic.config.yaml.safe_load",
            return_value=SERVER_VERSION_1_CONFIG,
        ),
        patch.object(Server, "save_config") as mock_save_config,
    ):
        # when
        server = Server.load_config()

    # then
    assert server.version == 2
    assert server.ssl is False
    mock_save_config.assert_called_once_with()


def test_server_new_config_uses_ssl_on_ssl_port():
    # when
    server = Server._create_instance_from_config(Server.create_default())

    # then
    assert server.version == 2
    assert server.ssl is True
    assert server.port == 6697

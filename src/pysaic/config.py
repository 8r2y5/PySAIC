import logging
from dataclasses import asdict, dataclass, field
from enum import Enum, StrEnum, auto
from pathlib import Path
from typing import Any, Callable, Optional, Self, Type

import yaml

from pysaic.constants import PYSAIC_ICON_PLAYER
from pysaic.crc_strings.use_case import random_name
from pysaic.enums import (
    AvatarEnum,
    DeathReportTypeEnum,
    DisconnectOnNetworkDestructionSetting,
    FactionsEnum,
)
from pysaic.history.types import (
    DEFAULT_RETENTION_DAYS,
    INITIAL_MESSAGES_DEFAULT,
    clamp_initial_messages,
    clamp_retention_days,
)
from pysaic.settings import (
    BOUNTY_RULES_PATH,
    PROJECT_PATH,
    THEMES_PATH,
    WORKDIR,
)
from pysaic.use_cases.avatar import (
    calculate_icon_based_on_faction_and_name,
    is_icon_valid,
)
from pysaic.use_cases.themes import create_default_themes

CONFIG_FILE = PROJECT_PATH / "config.yml"
PRIO_CONFIG_FILE = WORKDIR / "config.yml"

SERVER_FILE = PROJECT_PATH / "server.yml"
PRIO_SERVER_FILE = WORKDIR / "server.yml"

logger = logging.getLogger(__name__)

NOT_SET = object()

# Travel messages are sent on 1 in N map changes. With many players online a
# small N would flood the chat, so N can't go below this.
TRAVEL_MESSAGE_MIN_CHANCE = 20
TRAVEL_MESSAGE_DEFAULT_CHANCE = 40


def clamp_travel_message_chance(value) -> int:
    try:
        value = int(value)
    except (TypeError, ValueError):
        return TRAVEL_MESSAGE_DEFAULT_CHANCE
    return max(TRAVEL_MESSAGE_MIN_CHANCE, value)


class ConfigFileNames(Enum):
    config = auto()
    server = auto()


def get_config_location(name: ConfigFileNames):
    if name == ConfigFileNames.config:
        return PRIO_CONFIG_FILE if PRIO_CONFIG_FILE.exists() else CONFIG_FILE
    elif name == ConfigFileNames.server:
        return PRIO_SERVER_FILE if PRIO_SERVER_FILE.exists() else SERVER_FILE


class InGameUserDisplayEnum(StrEnum):
    CRCR = "CRCR"
    PySAIC_Compact = "PySAIC Compact"
    PySAIC_Card = "PySAIC Card"


class FactionSetting(StrEnum):
    GameSynced = "Game Synced"
    Static = "Static"


class InGameUserDisplayOrderEnum(StrEnum):
    Faction = "Faction"
    Faction_Counter = "Faction Counter"
    Nick = "Nick"
    OnlineStatus = "Online Status"


@dataclass
class Channel:
    version: int = 1
    name: str = "#crcr_english"
    description: str = "English Moderated"
    password: str = ""


def _create_default_channels() -> list[Channel]:
    return [
        Channel(name="#crcr_english", description="English Moderated"),
        Channel(name="#crcr_english_rp", description="English Roleplay"),
        Channel(
            name="#crcr_english_shitposting", description="English Unmoderated"
        ),
    ]


@dataclass
class Server:
    version: int = 2
    host: str = "irc.slashnet.org"
    port: int = 6697
    channels: list[Channel] = field(default_factory=_create_default_channels)
    previous_channel: str = Channel.name
    password: str = ""
    commands: list[str] = field(default_factory=lambda: ["MODE {nick} +x"])
    ssl: bool = True

    @classmethod
    def create_default(cls):
        return asdict(cls())

    @classmethod
    def load_config(cls):
        should_save = False
        try:
            with open(get_config_location(ConfigFileNames.server)) as file:
                config = yaml.safe_load(file)
        except Exception:
            logger.exception("Error loading config file")
            config = cls.create_default()
            should_save = True
        else:
            if not config:
                config = cls.create_default()
                should_save = True
            elif config.get("version", 1) < cls.version:
                config = cls._migrate_to_current_version(config)
                should_save = True

        instance = cls._create_instance_from_config(config)
        if should_save is True:
            instance.save_config()
        return instance

    def save_config(self):
        with open(get_config_location(ConfigFileNames.server), "w") as file:
            yaml.dump(asdict(self), file)

    @classmethod
    def _migrate_to_current_version(cls, config: dict) -> dict:
        migrated_config = dict(config)
        while (
            config_version := migrated_config.get("version", 1)
        ) < cls.version:
            match config_version:
                case 1:
                    migrated_config = cls._migrate_from_version_1(
                        migrated_config
                    )
                case _:
                    logger.warning(
                        "Unknown server.yml version %s, not migrating",
                        config_version,
                    )
                    break
        return migrated_config

    @staticmethod
    def _migrate_from_version_1(config: dict) -> dict:
        # Version 2 added "ssl" (encrypted connection), off for older files.
        return {**config, "ssl": False, "version": 2}

    @classmethod
    def _create_instance_from_config(cls, config: dict):
        return cls(
            version=config.get("version", cls.version),
            host=config["host"],
            port=config["port"],
            channels=[
                Channel(
                    name=channel["name"],
                    description=channel["description"],
                    password=channel.get("password") or "",
                )
                for channel in config["channels"]
            ],
            previous_channel=config["previous_channel"],
            password=config.get("password", ""),
            commands=config.get("commands", []),
            ssl=bool(config.get("ssl", cls.ssl)),
        )


def load_and_sanitize_nick(nick):
    from pysaic.use_cases.nick import sanitize_nick

    return sanitize_nick(nick or random_name().replace(" ", "_"))


class ConfigField:
    def __init__(
        self,
        default: Any = None,
        default_factory: Optional[Callable] = None,
        loading: Optional[Callable] = None,
        dumping: Optional[Callable] = None,
    ):
        self.default = default
        self.default_factory = default_factory
        self.loading = loading
        self.dumping = dumping
        self.name: Optional[str] = None

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, instance, owner):
        if instance is None:
            return self

        return instance.__dict__.get(self.name)

    def __set__(self, instance, value):
        instance.__dict__[self.name] = value

    def load_value(self, config: dict) -> Any:
        value = config.get(self.name, NOT_SET)
        if value is NOT_SET:
            if self.default_factory:
                value = self.default_factory()
            else:
                value = self.default
        if self.loading and value is not None:
            return self.loading(value)
        return value

    def dump_value(self, instance) -> Any:
        return getattr(instance, self.name)


class BoolField(ConfigField):
    def load_value(self, config: dict) -> bool:
        value = config.get(self.name, self.default)
        if isinstance(value, bool):
            return value
        try:
            return value.lower() == "true"
        except AttributeError:
            return self.default


class EnumField(ConfigField):
    def __init__(self, default: Enum, reverse=False):
        super().__init__(default=default)
        self.enum_cls = default.__class__
        self.reverse = reverse

    def load_value(self, config: dict) -> Any | None:
        name = config.get(self.name)
        try:
            return (
                (
                    self.enum_cls(name)
                    if not self.reverse
                    else self.enum_cls[name]
                )
                if name
                else self.default
            )
        except (ValueError, KeyError, TypeError):
            return self.default

    def dump_value(self, instance) -> Enum | str:
        value = getattr(instance, self.name)
        return (
            (value.value if not self.reverse else value.name)
            if isinstance(value, Enum)
            else str(value)
        )


class NestedFileField(ConfigField):
    def __init__(self, klass: Type):
        super().__init__(default_factory=klass)
        self.klass = klass

    def load_value(self, raw_data: dict) -> Any:
        return self.klass.load_config()

    def save_value(self, instance) -> None:
        obj = getattr(instance, self.name)
        obj.save_config()

    def config_data(self, instance) -> dict:
        """What of it still goes to config.yml."""
        return {}


# the player's own lists inside bounty rule profiles: private (nicks, IRC
# users, IPs), so they stay in config.yml, out of the shared rules file
PLAYER_LISTS = ("blocked", "allowed")
MAX_BOUNTY_RULES_FILE = 256_000


class BountyRulesField(NestedFileField):
    """Bounty rule profiles ({name: profile dict}, checked when used in
    use_cases/bounty_rules.py). On the Config object like any setting,
    but stored in their own file (settings.BOUNTY_RULES_PATH) so they can
    be shared or shipped by a mod pack without the player's config; only
    the blocked/allowed lists stay in config.yml, under bounty_players."""

    def __init__(self, path: Path = BOUNTY_RULES_PATH):
        ConfigField.__init__(self, default_factory=dict)
        self.path = path

    def load_value(self, raw_data: dict) -> dict:
        profiles = self._read_file()
        if profiles is None:
            # kept in config.yml before: moved to the file on next save
            old = raw_data.get(self.name)
            profiles = old if isinstance(old, dict) else {}
        players = raw_data.get("bounty_players")
        if not isinstance(players, dict):
            players = {}
        loaded = {}
        for name, profile in profiles.items():
            if not isinstance(profile, dict):
                continue
            profile = dict(profile)
            lists = players.get(name)
            for kind in PLAYER_LISTS:
                if isinstance(lists, dict):
                    profile[kind] = lists.get(kind)
                elif players:
                    profile.pop(kind, None)
            loaded[name] = profile
        return loaded

    def _read_file(self) -> Optional[dict]:
        try:
            if self.path.stat().st_size > MAX_BOUNTY_RULES_FILE:
                logger.warning("%s is too big, not read", self.path)
                return {}
            with open(self.path, encoding="utf-8") as file:
                data = yaml.safe_load(file)
        except FileNotFoundError:
            return None
        except Exception:
            logger.exception("Error loading %s", self.path)
            return {}
        profiles = data.get("profiles") if isinstance(data, dict) else None
        return profiles if isinstance(profiles, dict) else {}

    def save_value(self, instance) -> None:
        profiles = getattr(instance, self.name) or {}
        shared = {
            name: {
                key: value
                for key, value in profile.items()
                if key not in PLAYER_LISTS
            }
            for name, profile in profiles.items()
            if isinstance(profile, dict)
        }
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as file:
                yaml.dump({"profiles": shared}, file, allow_unicode=True)
        except OSError:
            # e.g. a mod pack's read-only folder: the rest still saves
            logger.exception("Could not save %s", self.path)

    def config_data(self, instance) -> dict:
        profiles = getattr(instance, self.name) or {}
        return {
            "bounty_players": {
                name: {kind: profile.get(kind) or {} for kind in PLAYER_LISTS}
                for name, profile in profiles.items()
                if isinstance(profile, dict)
            }
        }


class NestedObjectFiled(ConfigField):
    def __init__(self, klass: Type):
        super().__init__(default_factory=klass)
        self.klass = klass

    def load_value(self, raw_data: dict) -> Any:
        return self.klass.load_from_config(raw_data.get(self.name))

    def dump_value(self, instance) -> dict:
        return asdict(getattr(instance, self.name))


@dataclass
class FontConfig:
    version: int = 1
    name: str = "JetBrains Mono"
    size: int = 10
    turn_off_bold_font_username_in_list: bool = False
    turn_off_bold_font_username_in_chat: bool = False

    @classmethod
    def load_from_config(cls, config: None | dict[str, int | str] = None):
        try:
            return cls(
                version=config.get("version") or cls.version,
                name=config.get("name") or cls.name,
                size=config.get("size") or cls.size,
                turn_off_bold_font_username_in_list=config.get(
                    "turn_off_bold_font_username_in_list"
                )
                or cls.turn_off_bold_font_username_in_list,
                turn_off_bold_font_username_in_chat=config.get(
                    "turn_off_bold_font_username_in_chat"
                )
                or cls.turn_off_bold_font_username_in_chat,
            )
        except Exception:
            logger.exception("Could not read font config, creating default")
            return cls()


class Colors:
    @classmethod
    def load_from_config(cls, config: None | dict[str, str] = None):
        try:
            return cls(
                **{
                    field: cls._load_field(field, value, config)
                    for field, value in cls.__dataclass_fields__.items()
                }
            )
        except Exception:
            logger.exception("Cannot load config for colors, creating default")
            return cls.load_from_config({})

    @classmethod
    def _load_field(cls, field, value, config):
        field_value = cls.__dict__[field]
        if isinstance(field_value, NestedObjectFiled):
            return field_value.load_value(config)
        return config.get(field) or value.default


@dataclass
class BackgroundColors(Colors):
    version: int = 1
    app: str = "#212121"
    in_between: str = "#282a2c"
    content: str = "#131313"
    active_background: str = "#696969"
    active_foreground: str = "#000000"


@dataclass()
class ContentColors(Colors):
    version: int = 1
    time: str = "#fffaf0"
    text: str = "#f8f8ff"
    highlight: str = "#7f7f7f"
    hyper_link: str = "#3b8ed0"
    information: str = "#add8e6"
    warning: str = "#ff9900"
    error: str = "#cd0000"
    # backgrounds of Ctrl+F matches and of the selected one; their text
    # keeps its own color, so these must stay readable under it
    find_match: str = "#6b5a00"
    find_current: str = "#a05a00"
    # background of the message picked in the history search
    selected_message: str = "#2f4a66"
    direct_message: str = "#ff69b4"
    online: str = "#008000"
    offline: str = "#ff0000"
    surge: str = "#5b5bff"
    underground: str = "#5b5bff"
    afk: str = "#ffff00"
    static_nick: str = "#808080"


@dataclass
class FactionColors(Colors):
    version: int = 1
    clear_sky: str = "#00bfff"
    loner: str = "#eedd82"
    ecologist: str = "#ff8c00"
    bandit: str = "#cd6839"
    monolith: str = "#9a32cd"
    duty: str = "#ff3030"
    freedom: str = "#00ff7f"
    mercenary: str = "#1e90ff"
    military: str = "#7ccd7c"
    renegade: str = "#adff2f"
    zombie: str = "#573613"
    anonymous: str = "#573613"
    unisg: str = "#fa8072"
    sin: str = "#8b1c62"


@dataclass
class ColorsConfig(Colors):
    version: int = 1
    content: ContentColors = NestedObjectFiled(ContentColors)
    factions: FactionColors = NestedObjectFiled(FactionColors)
    background: BackgroundColors = NestedObjectFiled(BackgroundColors)
    pressed: str = "#737373"
    slider_arrow: str = "#fffaf0"
    slider_arrow_disabled: str = "#696969"


@dataclass
class Config:
    version: int = ConfigField(default=1)
    nick: str = ConfigField(
        default_factory=lambda: random_name().replace(" ", "_"),
        loading=load_and_sanitize_nick,
    )
    password: str = ConfigField(default="")
    server: Server = NestedFileField(Server)
    faction_setting: FactionSetting = EnumField(
        default=FactionSetting.GameSynced
    )
    current_faction: FactionsEnum = EnumField(
        default=FactionsEnum.Loner, reverse=True
    )
    news_duration: int = ConfigField(default=12250)
    chat_key: str = ConfigField(default="DIK_RETURN")
    nick_auto_complete_key: str = ConfigField(default="DIK_TAB")
    news_sound: bool = BoolField(default=True)
    close_chat: bool = BoolField(default=True)
    disconnect_when_emission: DisconnectOnNetworkDestructionSetting = (
        EnumField(
            default=DisconnectOnNetworkDestructionSetting.Weights,
        )
    )
    disconnect_when_underground: DisconnectOnNetworkDestructionSetting = (
        EnumField(
            default=DisconnectOnNetworkDestructionSetting.Weights,
        )
    )
    block_money_transfer: bool = BoolField(default=True)
    block_trades: bool = BoolField(default=True)
    accept_dms_from_not_in_the_channel: bool = BoolField(default=False)
    avatar: str = EnumField(AvatarEnum.faction_and_name_based)
    current_avatar: str = ConfigField(f"crc_icon_{FactionsEnum.Loner.value}_1")
    blocked_users: dict[str, set[str]] = ConfigField(default_factory=dict)
    blocked_words: list[str] = ConfigField(default_factory=list)
    in_game_users_display: InGameUserDisplayEnum = EnumField(
        default=InGameUserDisplayEnum.PySAIC_Card,
    )
    in_game_users_display_order: InGameUserDisplayOrderEnum = EnumField(
        default=InGameUserDisplayOrderEnum.Faction
    )
    faction_colored_nicks: bool = BoolField(default=True)
    death_report_type: DeathReportTypeEnum = EnumField(
        default=DeathReportTypeEnum.OnlineFactions,
    )
    death_reports: bool = BoolField(default=True)
    # tell the chat about my map changes on 1 in N of them
    travel_message_chance: int = ConfigField(
        default=TRAVEL_MESSAGE_DEFAULT_CHANCE,
        loading=clamp_travel_message_chance,
    )
    pop_up_on_ping: bool = BoolField(default=False)
    pop_up_sound: bool = BoolField(default=True)
    font: FontConfig = NestedObjectFiled(FontConfig)
    theme_name: str = ConfigField(default="pysaic")
    colors: ColorsConfig = NestedObjectFiled(ColorsConfig)
    enable_irc_user_display: bool = BoolField(default=True)
    show_less_information: bool = BoolField(default=False)
    use_static_nick_color: bool = BoolField(default=False)
    sync_hazards: bool = BoolField(default=False)
    sync_hazards_cooldown: int = ConfigField(default=45)
    # local chat history: days to keep (0 = forever) and how many messages
    # show up when the app starts or a private chat opens
    history_retention_days: int = ConfigField(
        default=DEFAULT_RETENTION_DAYS, loading=clamp_retention_days
    )
    history_initial_messages: int = ConfigField(
        default=INITIAL_MESSAGES_DEFAULT, loading=clamp_initial_messages
    )
    # bounty squads other players can send after me (opt-in)
    bounty_enabled: bool = BoolField(default=False)
    # dev only, not in Options: /bounty on yourself (ignored in the exe)
    bounty_self_test: bool = BoolField(default=False)
    # my own bounty profiles: settings (how many squads, pauses...) and
    # rules, validated when read (use_cases/bounty_rules.py); stored in
    # bounty_rules.yml, only their blocked/allowed lists stay here
    bounty_rule_profiles: dict = BountyRulesField()
    # the profile in use, "" = the built-in Default
    bounty_rule_profile: str = ConfigField(default="")
    # the price profile in use (a file in bounty_prices), "" = Default
    bounty_price_profile: str = ConfigField(default="")
    # after I send a squad my own bounty settings are watched until then
    # (time.time()); changing them meanwhile = Default rules and prices
    # for any squad sent after me (use_cases/bounty_penalty.py)
    bounty_watch_until: float = ConfigField(default=0.0)
    bounty_settings_when_sent: str = ConfigField(default="")

    @classmethod
    def load_config(cls):
        should_save = False
        try:
            with open(get_config_location(ConfigFileNames.config)) as file:
                config = yaml.safe_load(file)
        except Exception:
            logger.exception("Error loading config file")
            config = cls.default_config()
            should_save = True
        else:
            if not config:
                config = cls.default_config()
                should_save = True

        # Load theme
        theme_name = config.get("theme_name", "pysaic")
        theme_path = THEMES_PATH / f"{theme_name}.yml"
        should_create_theme = False
        if theme_path.exists():
            try:
                with open(theme_path) as file:
                    theme_data = yaml.safe_load(file)
                    if theme_data:
                        config["colors"] = theme_data
            except Exception:
                logger.exception(f"Error loading theme {theme_name}")
                should_create_theme = True
        else:
            should_create_theme = True

        if should_create_theme:
            create_default_themes(config)

        instance = cls.create_instance_from_config(config)
        changed_avatar = instance.recalculate_avatar()
        if any((should_save, changed_avatar)):
            instance.save_config()

        return instance

    def save_config(self):
        data = {}
        separate_save: list[NestedFileField] = []
        for name, attr in self.__class__.__dict__.items():
            if not isinstance(attr, ConfigField):
                continue

            if isinstance(attr, NestedFileField):
                separate_save.append(attr)
                data.update(attr.config_data(self))
                continue

            if name == "colors":
                continue

            value = attr.dump_value(self)
            if value is not None:
                data[name] = value

        with open(get_config_location(ConfigFileNames.config), "w") as file:
            yaml.dump(data, file)
            for attr in separate_save:
                attr.save_value(self)

        theme_path = THEMES_PATH / f"{self.theme_name}.yml"
        with open(theme_path, "w") as file:
            yaml.dump(asdict(self.colors), file)

    @classmethod
    def default_config(cls) -> dict:
        # TODO:
        #  try to pull data from CRCR first
        return {}

    @classmethod
    def create_instance_from_config(cls, config: dict) -> Self:
        data = {}
        for name, attr in cls.__dict__.items():
            if isinstance(attr, ConfigField):
                data[name] = attr.load_value(config)

        return cls(**data)

    @classmethod
    def _parse_static_avatar(cls, value: Optional[str]) -> str:
        if not value:
            return cls.current_avatar

        if is_icon_valid(value):
            logger.debug("Using provided static avatar: %s", value)
            return value
        else:
            logger.warning(
                "Invalid static avatar: %s, defaulting to default",
                value,
            )
            return cls.current_avatar

    @classmethod
    def _parse_avatar(cls, value: Optional[str]) -> str:
        if not value:
            return AvatarEnum.faction_and_name_based.value

        try:
            return AvatarEnum(value).value
        except ValueError:
            logger.warning(
                "Invalid avatar type: %s, defaulting to faction_and_name_based",
                value,
            )
            return AvatarEnum.faction_and_name_based.value

    def recalculate_avatar(self) -> bool:
        if self.avatar == AvatarEnum.static:
            logger.debug(
                "Validating static_avatar value: %r",
                self.current_avatar,
            )
            if not is_icon_valid(self.current_avatar):
                logger.warning(
                    "Invalid static avatar: %s, defaulting to faction_and_name_based",
                    self.current_avatar,
                )
                self.current_avatar = calculate_icon_based_on_faction_and_name(
                    self.current_faction.value, self.nick
                )
                return True
            logger.debug("Static avatar is valid: %s", self.current_avatar)
            return False
        elif self.avatar == AvatarEnum.faction_and_name_based:
            logger.debug(
                "Recalculating faction and name based avatar for faction: %s",
                self.current_faction,
            )
            value = calculate_icon_based_on_faction_and_name(
                self.current_faction.value, self.nick
            )
            if value != self.current_avatar:
                logger.debug(
                    "Avatar changed from %s to %s",
                    self.current_avatar,
                    value,
                )
                self.current_avatar = value
                self.save_config()
                return True
            return False
        elif self.avatar == AvatarEnum.player:
            logger.debug("Setting static_avatar to player avatar")
            if self.current_avatar != PYSAIC_ICON_PLAYER:
                self.current_avatar = PYSAIC_ICON_PLAYER
                return True
            return False
        else:
            logger.warning(
                "Unknown avatar type: %s, defaulting to faction_and_name_based",
                self.avatar,
            )
            self.avatar = AvatarEnum.faction_and_name_based.value
            self.current_avatar = f"crc_icon_{self.current_faction.value}_1"
            return True


if __name__ == "__main__":
    logging.basicConfig(level=logging.DEBUG)
    config = Config.load_config()
    print(config)
    config.save_config()

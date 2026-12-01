import logging
from contextlib import suppress
from enum import Enum, EnumMeta, StrEnum, auto

import yaml

from pysaic.settings import FACTIONS_FOR_ENUM_PATH, LOCATIONS_FOR_ENUM_PATH

logger = logging.getLogger(__name__)


class StateEnum(Enum):
    DISCONNECTED = auto()
    NICK_WAS_FREE = auto()
    RECOVERED_NICK = auto()
    RELEASING_NICK = auto()
    IDENTIFIED = auto()
    IDENTIFYING = auto()
    RECOVERING_NICK = auto()
    INITIALIZING = auto()
    NICK_IN_USE = auto()


class IrcEvents(StrEnum):
    ERR_CHANOPRIVSNEEDED = "482"
    ERR_NOTONCHANNEL = "442"
    # I love democracy
    RPL_WHOISHOST = "378"  # Unreal
    RPL_BANEXPIRED = "378"  # aircd
    RPL_MOTD = "378"  # AustHex
    # different codes for different servers engines

    RPL_USERIP = "307"
    RPL_ENDOFBANLIST = "368"
    RPL_BANLIST = "367"
    ERR_BADCHANMASK = "476"
    ERR_UMODEUNKNOWNFLAG = "501"
    RPL_CREATIONTIME = "329"
    RPL_UMODEIS = "221"
    RPL_ENDOFMODE = "324"
    ERR_WASNOSUCHNICK = "406"
    RPL_WHOREPLY = "352"
    RPL_ENDOFWHO = "315"
    RPL_ENDOFWHOWAS = "369"
    RPL_WHOWASUSER = "314"
    WHOWAS = "WHOWAS"
    WHO = "WHO"
    ERR_NOSUCHNICK = "401"
    WHOIS = "WHOIS"
    USER = "USER"
    TOPIC = "TOPIC"
    KICK = "KICK"
    NICK = "NICK"
    PART = "PART"
    QUIT = "QUIT"
    JOIN = "JOIN"
    PRIVMSG = "PRIVMSG"
    MODE = "MODE"
    NOTICE = "NOTICE"
    END_OF_NAMES = "366"
    NAMES = "353"
    PONG = "PONG"
    PING = "PING"
    Message_of_the_Day_Start = "375"
    Message_of_the_Day_Content = "372"
    Message_of_the_Day_End = "376"
    WELCOME = "001"
    ERROR_NICKNAME_IN_USE = "433"
    RPL_WHOISUSER = "311"
    RPL_WHOISSERVER = "312"
    RPL_WHOISOPERATOR = "313"
    RPL_WHOISIDLE = "317"
    RPL_ENDOFWHOIS = "318"
    RPL_WHOISCHANNELS = "319"
    RPL_LISTSTART = "321"
    CHANNEL_TOPIC = "332"
    NO_SUCH_USER = "401"
    BANNED_FROM_CHANNEL = "474"
    NOT_IN_THE_CHANNEL = "404"
    ERROR_IN_NICKNAME = "432"
    ERROR_NICK_CHANGE_TOO_FAST = "438"


class RankEnum(StrEnum):
    unknown = "unknown"
    novice = "novice"
    trainee = "trainee"
    experienced = "experienced"
    professional = "professional"
    veteran = "veteran"
    expert = "expert"
    master = "master"
    legend = "legend"


class ReputationEnum(StrEnum):
    unknown = "Unknown"
    st_reputation_terrible = "Terrible"
    st_reputation_really_bad = "Dreary"
    st_reputation_very_bad = "Awful"
    st_reputation_bad = "Bad"
    st_reputation_neutral = "Neutral"
    st_reputation_good = "Good"
    st_reputation_very_good = "Great"
    st_reputation_really_good = "Brilliant"
    st_reputation_excellent = "Excellent"


class InformationType(StrEnum):
    info = auto()
    debug = auto()


BASE_FACTIONS = {
    "Clear_Sky": "actor_csky",
    "Loner": "actor_stalker",
    "Ecologist": "actor_ecolog",
    "Bandit": "actor_bandit",
    "Monolith": "actor_monolith",
    "Duty": "actor_dolg",
    "Freedom": "actor_freedom",
    "Mercenary": "actor_killer",
    "Military": "actor_army",
    "Renegade": "actor_renegade",
    "Zombie": "actor_zombied",
    "Anonymous": "actor_anonymous",  # appears in yellow color in-game
    "UNISG": "actor_isg",
    "SIN": "actor_greh",
}


def _load_factions():
    factions = BASE_FACTIONS.copy()
    try:
        with open(FACTIONS_FOR_ENUM_PATH, encoding="utf-8") as file:
            user_factions = yaml.safe_load(file) or {}
    except FileNotFoundError:
        with suppress(FileNotFoundError):
            with open(
                FACTIONS_FOR_ENUM_PATH, mode="w", encoding="utf-8"
            ) as file:
                yaml.safe_dump({}, file)
        user_factions = {}
    except Exception:
        logger.exception(
            "Could not load factions from %s", FACTIONS_FOR_ENUM_PATH
        )
        user_factions = {}

    for name, actor in user_factions.items():
        if name in factions:
            logger.warning(
                "%r:%r already present in factions, skipping override",
                name,
                actor,
            )
            continue
        factions[name] = actor

    return factions


FactionsEnum: Enum = Enum("FactionsEnum", _load_factions())
# Monkey-patch __str__ to return the value, matching previous behavior
FactionsEnum.__str__ = lambda self: self.value


class AvatarEnum(StrEnum):
    faction_and_name_based = "faction and name based"
    static = "static"
    player = "player"


class DeathReportTypeEnum(StrEnum):
    Faction = "Player Faction"
    Random = "Random"
    OnlineFactions = "Online Factions"


class DisconnectOnNetworkDestructionSetting(StrEnum):
    Weights = "Weights"
    Never = "Never"
    Always = "Always"
    MalformSignalOnly = "Malform Signal Only"
    Random = "Random"


def _recreate_locations_yaml(locations_data):
    locations_data.update(
        {
            "grimwood": "Grimwood",
            "jupiter": "Jupiter",
            "jupiter_underground": "Jupiter Underground",
            "k00_marsh": "Great Swamp",
            "k01_darkscape": "Darkscape",
            "k02_trucks_cemetery": "Truck Cemetery",
            "l01_escape": "Cordon",
            "l02_garbage": "Garbage",
            "l03_agroprom": "Agroprom",
            "l03u_agr_underground": "Agroprom Underground",
            "l04_darkvalley": "Dark Valley",
            "l04u_labx18": "Lab X-18",
            "l05_bar": "Rostok",
            "l06_rostok": "Wild Territory",
            "l07_military": "Army Warehouses",
            "l08_yantar": "Yantar",
            "l08u_brainlab": "Lab X-16",
            "l09_deadcity": "Dead City",
            "l10_limansk": "Limansk",
            "l10_radar": "Radar",
            "l10_red_forest": "Red Forest",
            "l10u_bunker": "Brain Scorcher",
            "l11_hospital": "Deserted Hospital",
            "l11_pripyat": "Outskirts",
            "l12_stancia": "South of the CNPP",
            "l12_stancia_2": "North of the CNPP",
            "l12u_control_monolith": "Mono Control Center",
            "l12u_sarcofag": "CNPP",
            "l13_generators": "Generators",
            "l13u_warlab": "Warlab",
            "labx8": "Lab X-8",
            "poselok_ug": "Town Yuzhniy",
            "pripyat": "Pripyat",
            "promzona": "Promzone",
            "unknown": "Unknown",
            "y04_pole": "Meadow",
            "zaton": "Zaton",
        }
    )
    try:
        with open(LOCATIONS_FOR_ENUM_PATH, "w", encoding="utf-8") as file:
            yaml.safe_dump(locations_data, file)
    except FileNotFoundError:
        logger.error("Welp, i guess no locations will be set.")


try:
    with open(LOCATIONS_FOR_ENUM_PATH, "r", encoding="utf-8") as file:
        locations_data = yaml.safe_load(file)
except FileNotFoundError:
    locations_data = {}
    _recreate_locations_yaml(locations_data)

if not locations_data or not isinstance(locations_data, dict):
    locations_data = {}
    _recreate_locations_yaml(locations_data)
# Ensure 'unknown' is always present as a default value
locations_data["unknown"] = "Unknown"
LocationEnum = Enum(
    "LocationEnum",
    locations_data.items(),
)
logger.debug("Loaded locations: %s", list(LocationEnum.__members__.keys()))


class HistoryMessageEnum(StrEnum):
    info = auto()
    error = auto()
    dm_from = auto()
    dm_to = auto()
    money_recv = auto()
    money_sent = auto()
    channel = auto()


class SAICStateEnum(StrEnum):
    ok = "0"
    emission = "1"
    underground = "2"
    psy_storm = "3"


class NetworkDestroyReasonEnum(StrEnum):
    """Why our PDA network is down. The single source of truth for it.

    Every other representation (PART reason on IRC, SAICSTATE value,
    chat text) is derived from it via the tables below, never built
    from strings by hand.
    """

    psy_storm = auto()
    none = auto()
    surge = auto()
    underground = auto()

    @property
    def is_active(self) -> bool:
        return self is not NetworkDestroyReasonEnum.none

    @property
    def is_hazard(self) -> bool:
        """Emission-like event (uses the "disconnect when emission"
        setting, and can be synced to other players)."""
        return self in (
            NetworkDestroyReasonEnum.surge,
            NetworkDestroyReasonEnum.psy_storm,
        )

    @property
    def part_reason(self) -> str:
        """Text sent as the IRC PART reason."""
        return _PART_REASONS[self]

    @classmethod
    def from_part_reason(cls, text: str | None) -> "NetworkDestroyReasonEnum":
        """Parse a PART reason; anything unknown means a normal leave."""
        if not text:
            return cls.none
        text = text.strip()
        for reason, part_reason in _PART_REASONS.items():
            if part_reason and part_reason == text:
                return reason
        return _LEGACY_PART_REASONS.get(text, cls.none)

    @property
    def left_message(self) -> str:
        """Chat text shown when someone parts with this reason."""
        return _LEFT_MESSAGES[self]

    @property
    def saic_state(self) -> "SAICStateEnum":
        return _SAIC_STATES[self]

    @classmethod
    def from_saic_state(
        cls, state: "SAICStateEnum"
    ) -> "NetworkDestroyReasonEnum":
        for reason, saic_state in _SAIC_STATES.items():
            if saic_state == state:
                return reason
        return cls.none


_PART_REASONS: dict[NetworkDestroyReasonEnum, str] = {
    NetworkDestroyReasonEnum.none: "",
    NetworkDestroyReasonEnum.surge: "Surge",
    NetworkDestroyReasonEnum.psy_storm: "PsyStorm",
    NetworkDestroyReasonEnum.underground: "Underground",
}

# sent by older clients when typing during a fake disconnect
_LEGACY_PART_REASONS: dict[str, NetworkDestroyReasonEnum] = {
    "Psy_Storm": NetworkDestroyReasonEnum.psy_storm,
}

_LEFT_MESSAGES: dict[NetworkDestroyReasonEnum, str] = {
    NetworkDestroyReasonEnum.none: "has left the channel.",
    NetworkDestroyReasonEnum.surge: "caught in emission.",
    NetworkDestroyReasonEnum.psy_storm: "caught in psy storm.",
    NetworkDestroyReasonEnum.underground: "went underground.",
}

_SAIC_STATES: dict[NetworkDestroyReasonEnum, SAICStateEnum] = {
    NetworkDestroyReasonEnum.none: SAICStateEnum.ok,
    NetworkDestroyReasonEnum.surge: SAICStateEnum.emission,
    NetworkDestroyReasonEnum.psy_storm: SAICStateEnum.psy_storm,
    NetworkDestroyReasonEnum.underground: SAICStateEnum.underground,
}


class UserListDisplayModeEnum(StrEnum):
    NamesInAlphabeticalOrder = "Names in alphabetical order"
    NamesInReverseAlphabeticalOrder = "Names in reverse alphabetical order"
    OnlineFirstInAlphabeticalOrder = "Online first in alphabetical order"
    GroupByFactionAndName = "Group by faction and name"
    GroupByFactionWithCounter = "Group by faction with counter"


class NestedEnum(Enum):
    def __new__(cls, *args):
        obj = object.__new__(cls)
        obj._value_ = args[0]
        return obj

    def __init__(self, value, nested=None):
        if nested and isinstance(nested, EnumMeta):
            for enm in nested:
                # combine parent enum value with child enum value
                setattr(self, enm.name, f"{self.value}.{enm.value}")


class NestedStrEnum(NestedEnum, StrEnum):
    def __new__(cls, *args):
        value = args[0]
        # must pass value to str.__new__ since str instances are immutable
        obj = str.__new__(cls, value)
        obj._value_ = value
        return obj


class SAICTrade(NestedStrEnum):
    REQ = "REQ"
    ACCEPT_REQ = "ACCEPT_REQ"
    REJECT_REQ = "REJECT_REQ"
    CHECK = "CHECK"
    CHECK_RESP = "CHECK_RESP"
    ADD = "ADD"
    ADDCOMPLEX = "ADDCOMPLEX"
    MODIFY = "MODIFY"
    ITEMDONE = "ITEMDONE"
    DEL = "DEL"
    LOCK = "LOCK"
    UNLOCK = "UNLOCK"
    ACCEPT = "ACCEPT"
    COMMIT = "COMMIT"
    CANCEL = "CANCEL"


class SAICCTCPEnum(NestedStrEnum):
    VERSION = "VERSION"
    CLIENTINFO = "CLIENTINFO"
    PING = "PING"
    USERDATA = "USERDATA"
    AMOGUS = "AMOGUS"
    SAICSYNC = "SAICSYNC"
    SAICREP = "SAICREP"
    SAICRANK = "SAICRANK"
    SAICLOC = "SAICLOC"
    SAICREGION = "SAICREGION"
    SAICAFK = "SAICAFK"
    SAICAVATAR = "SAICAVATAR"
    SAICSTATE = "SAICSTATE"

    SAICTrade = "SAICTRADE", SAICTrade


class GameEvents(Enum):
    NEW_ITEM = auto()
    AFK = auto()
    RANK = auto()
    REPUTATION = auto()
    ACHIEVEMENT = auto()
    PLAYER_LOCATION = auto()
    PLAYER_REGION = auto()
    MONEY_CHANGE = auto()
    DEATH = auto()
    HANDSHAKE = auto()
    CHAT_MESSAGE = auto()
    MESSAGE = auto()
    CONNECTED_TO_PDA_NETWORK = auto()
    ACTOR_UPDATE = auto()
    IN_GAME = auto()
    UPDATE_USERS = auto()
    DISCONNECTED_FROM_PDA_NETWORK = auto()


class UIEvents(Enum):
    NEW_CHANNEL_MESSAGE = auto()
    NEW_DIRECT_MESSAGE = auto()

    USER_LEFT = auto()
    USER_JOINED = auto()
    USER_UPDATE = auto()
    USER_BANNED = auto()
    USER_KICKED = auto()

    CHANNEL_TOPIC = auto()
    CHANNEL_UPDATE = auto()
    CHANNEL_JOIN = auto()
    CHANNEL_PART = auto()


class MessageEvents(Enum):
    ERROR = auto()
    INFORMATION = auto()
    MESSAGE = auto()
    QUERY = auto()
    PAY = auto()


class AppEventEnum(Enum):
    GAME_TRANSPORT_DELETED = auto()
    GAME_TRANSPORT_CREATED = auto()
    COLORS_UPDATED = auto()
    FOCUS = auto()
    RAW_IRC_MESSAGE = auto()
    SET_NOT_AFK = auto()
    SET_AFK = auto()
    TOGGLE_AFK = auto()
    CHECK_AFK = auto()
    GAME_CHANNEL_CHANGE = auto()
    CHANGE_CHANNEL = auto()
    NEW_VERSION = auto()
    EXIT = auto()
    CONNECTION_TO_SERVER_ISSUE = auto()
    NICKNAME_CHANGED = auto()
    OUR_MESSAGE = auto()
    COMMAND = auto()
    OPTIONS_UPDATED = auto()
    UPDATE_UI_USERS_LIST = auto()
    DISCONNECTED_FROM_PDA_NETWORK = auto()
    ACTOR_UPDATE = auto()
    IN_GAME = auto()
    UPDATE_USERS = auto()

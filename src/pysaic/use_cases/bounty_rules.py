"""
Bounty rules: which squads the hunted player accepts, built from drop-downs.

A profile is an ordered list of rules and a last "Everything else" rule.
Each rule is "Refuse when" or "Accept when" plus lines joined by "and" or
"or" ("and" binds tighter: a and b or c = (a and b) or c). Rules are read
from the top: the first one that holds decides; if none does, Everything
else decides. Accepting carries the settings for that squad: how many
hunters in all, all at once or one after another, the pause after a squad
is gone and when an unspawned squad is refunded.

"Default" is built in and read-only, a fair fight out of the box: nobody
comes to Rostok, squads are at most one level above my rank, and my rank
sets how many hunters can be after me (see default_profile). Players make
their own profiles
(config.bounty_rule_profiles, stored in bounty_rules.yml so they can be
shared; the chosen one is config.bounty_rule_profile).
Everything read from the config is validated here: a broken entry is
dropped, never trusted.

When a contract is accepted, the rules that could still decide it on another
map (Next map, Follow) are sent to the game with it, in order. Changing
rules or profiles later never touches it.
"""

import dataclasses
import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Iterable, Optional

from pysaic.enums import LocationEnum, RankEnum, ReputationEnum
from pysaic.use_cases.block_patterns import STAR, matches_whole
from pysaic.use_cases.bounty import FACTION_NAMES, TIERS
from pysaic.use_cases.bounty_pricing import BASE_PRICE, MAX_SIZE

logger = logging.getLogger(__name__)

MAX_PROFILES = 20
MAX_PROFILE_NAME = 32
MAX_RULES = 30
MAX_CONDITIONS = 8
MAX_VALUES = 40
NO_MAP_RULES = "-"
# men after me in all: what a profile may choose
MIN_HUNTERS = 4
MAX_HUNTERS = 60
MAX_BLOCKED = 50
MAX_BLOCKED_PATTERN = 32
MAX_ADDRESSES = 20  # per blocked / allowed entry
MAX_ADDRESS = 80
USER_TOKEN = "u:"
HOST_TOKEN = "h:"


class RuleField(StrEnum):
    map = "map"
    squad = "squad"
    faction = "faction"
    size = "size"
    follow = "follow"
    my_rank = "my_rank"
    my_reputation = "my_reputation"


class Operator(StrEnum):
    is_ = "is"
    is_not = "is_not"
    at_least = "at_least"
    below = "below"
    more_than = "more_than"
    less_than = "less_than"


class Action(StrEnum):
    refuse = "refuse"
    accept = "accept"


RANKS = tuple(rank.name for rank in RankEnum if rank != RankEnum.unknown)
REPUTATIONS = tuple(
    reputation.name
    for reputation in ReputationEnum
    if reputation != ReputationEnum.unknown
)
SIZES = tuple(str(size) for size in range(1, MAX_SIZE + 1))
LISTS = (Operator.is_, Operator.is_not)
ORDERS = (Operator.at_least, Operator.below)


def map_ids() -> tuple[str, ...]:
    return tuple(
        location.name
        for location in LocationEnum
        if location != LocationEnum.unknown
    )


# field -> (operators, allowed values (callable: maps load late))
FIELDS = {
    RuleField.map: (LISTS, map_ids),
    RuleField.squad: (LISTS + ORDERS, lambda: TIERS),
    RuleField.faction: (LISTS, lambda: tuple(FACTION_NAMES)),
    RuleField.size: ((Operator.more_than, Operator.less_than), lambda: SIZES),
    RuleField.follow: ((Operator.is_,), lambda: ("on", "off")),
    RuleField.my_rank: (ORDERS, lambda: RANKS),
    RuleField.my_reputation: (ORDERS, lambda: REPUTATIONS),
}
ORDERED = {
    RuleField.squad: TIERS,
    RuleField.my_rank: RANKS,
    RuleField.my_reputation: REPUTATIONS,
}


def takes_many(field: RuleField, operator: Operator) -> bool:
    """Lists ("is Cordon, Garbage") for is / is not; one value otherwise.
    Follow is on or off."""
    return field != RuleField.follow and operator in LISTS


# setting -> (lowest, highest); all_at_once is the only flag
SETTING_LIMITS = {
    "max_hunters": (MIN_HUNTERS, MAX_HUNTERS),
    "next_squad_seconds": (0, 3600),
    "cooldown_minutes": (0, 1440),
    "ttl_minutes": (1, 1440),
    "wave_size": (3, MAX_SIZE),
    "base_price": (1_000, 1_000_000),
}


@dataclass(frozen=True)
class ProfileSettings:
    max_hunters: int = MAX_SIZE  # men after me in all, whoever sent them
    all_at_once: bool = True
    next_squad_seconds: int = 60
    cooldown_minutes: int = 60
    ttl_minutes: int = 60
    wave_size: int = 4  # members per wave; the squad comes in waves
    base_price: int = BASE_PRICE  # RU, before the multipliers

    @classmethod
    def from_dict(cls, data) -> "ProfileSettings":
        """Missing or broken values take the default; numbers are kept
        within SETTING_LIMITS."""
        defaults = cls()
        if not isinstance(data, dict):
            return defaults
        old_gap = data.get("next_squad_minutes")  # saved before seconds
        if "next_squad_seconds" not in data and type(old_gap) is int:
            data = {**data, "next_squad_seconds": old_gap * 60}
        values = {}
        for name, (low, high) in SETTING_LIMITS.items():
            value = data.get(name)
            if isinstance(value, bool) or not isinstance(value, int):
                value = getattr(defaults, name)
            values[name] = min(max(value, low), high)
        all_at_once = data.get("all_at_once")
        values["all_at_once"] = (
            all_at_once
            if isinstance(all_at_once, bool)
            else defaults.all_at_once
        )
        return cls(**values)

    def to_dict(self) -> dict:
        return dataclasses.asdict(self)


@dataclass(frozen=True)
class Condition:
    field: RuleField
    operator: Operator
    values: tuple[str, ...]
    # joined to the line above by "or" (else "and"; the first line: neither)
    or_before: bool = False

    @classmethod
    def from_dict(cls, data) -> Optional["Condition"]:
        if not isinstance(data, dict):
            return None
        try:
            field = RuleField(data.get("field"))
            operator = Operator(data.get("operator"))
        except ValueError:
            return None
        values = data.get("values")
        join = data.get("join", "and")
        if join not in ("and", "or"):
            return None
        operators, allowed = FIELDS[field]
        most = MAX_VALUES if takes_many(field, operator) else 1
        if (
            operator not in operators
            or not isinstance(values, list)
            or not 1 <= len(values) <= most
        ):
            return None
        known = set(allowed())
        if not all(
            isinstance(value, str) and value in known for value in values
        ):
            return None
        return cls(field, operator, tuple(dict.fromkeys(values)), join == "or")

    def to_dict(self) -> dict:
        data = {
            "field": str(self.field),
            "operator": str(self.operator),
            "values": list(self.values),
        }
        if self.or_before:
            data["join"] = "or"
        return data

    def holds(self, facts: "ContractFacts") -> bool:
        value = facts.value(self.field)
        match self.operator:
            case Operator.is_:
                return value in self.values
            case Operator.is_not:
                return value not in self.values
            case Operator.more_than:
                return int(value) > int(self.values[0])
            case Operator.less_than:
                return int(value) < int(self.values[0])
            case Operator.at_least | Operator.below:
                order = ORDERED[self.field]
                if value not in order:
                    return False  # unknown rank/reputation: never matches
                at_least = order.index(value) >= order.index(self.values[0])
                return (
                    at_least
                    if self.operator == Operator.at_least
                    else (not at_least)
                )
        return False


Group = tuple[Condition, ...]


def _group_holds(group: Group, facts: "ContractFacts") -> bool:
    """Every line holds. Lines about maps never hold while the map isn't
    known (Next map): the game checks them there."""
    if facts.map_id is None and any(
        item.field == RuleField.map for item in group
    ):
        return False
    return all(condition.holds(facts) for condition in group)


@dataclass(frozen=True)
class Rule:
    conditions: tuple[Condition, ...]
    action: Action = Action.refuse
    # what an accepted squad brings along; None for Refuse
    settings: Optional[ProfileSettings] = None

    def __post_init__(self):
        if self.action == Action.accept and self.settings is None:
            object.__setattr__(self, "settings", ProfileSettings())
        elif self.action == Action.refuse:
            object.__setattr__(self, "settings", None)
        if self.conditions and self.conditions[0].or_before:
            first = dataclasses.replace(self.conditions[0], or_before=False)
            object.__setattr__(
                self, "conditions", (first,) + self.conditions[1:]
            )

    @classmethod
    def from_dict(
        cls, data, fallback: Optional[ProfileSettings] = None
    ) -> Optional["Rule"]:
        """fallback: settings for an Accept rule saved without its own."""
        if not isinstance(data, dict):
            return None
        try:
            action = Action(data.get("action", Action.refuse))
        except ValueError:
            return None
        raw = data.get("conditions")
        if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_CONDITIONS:
            return None
        conditions = [Condition.from_dict(item) for item in raw]
        if any(condition is None for condition in conditions):
            return None
        settings = None
        if action == Action.accept:
            raw_settings = data.get("settings")
            settings = (
                ProfileSettings.from_dict(raw_settings)
                if isinstance(raw_settings, dict)
                else fallback or ProfileSettings()
            )
        return cls(tuple(conditions), action, settings)

    def to_dict(self) -> dict:
        data = {
            "action": str(self.action),
            "conditions": [item.to_dict() for item in self.conditions],
        }
        if self.settings is not None:
            data["settings"] = self.settings.to_dict()
        return data

    @property
    def groups(self) -> list[Group]:
        """The lines split at each "or"."""
        groups: list[list[Condition]] = []
        for condition in self.conditions:
            if condition.or_before or not groups:
                groups.append([])
            groups[-1].append(condition)
        return [tuple(group) for group in groups]

    def matches(self, facts: "ContractFacts") -> bool:
        return any(_group_holds(group, facts) for group in self.groups)


@dataclass(frozen=True)
class ContractFacts:
    map_id: Optional[str]  # None: not known yet (Next map)
    squad: str
    faction: str
    size: int
    follow: bool
    my_rank: RankEnum
    my_reputation: ReputationEnum

    def value(self, field: RuleField) -> str:
        match field:
            case RuleField.map:
                return self.map_id or ""
            case RuleField.follow:
                return "on" if self.follow else "off"
            case RuleField.my_rank:
                return self.my_rank.name
            case RuleField.my_reputation:
                return self.my_reputation.name
        return str(getattr(self, field.value))


def parse_rules(
    data, fallback: Optional[ProfileSettings] = None
) -> list[Rule]:
    """Config list -> rules; broken rules are dropped and logged."""
    if not isinstance(data, list):
        return []
    rules = []
    for item in data[:MAX_RULES]:
        rule = Rule.from_dict(item, fallback)
        if rule is None:
            logger.warning("Dropping a broken bounty rule: %r", item)
            continue
        rules.append(rule)
    return rules


@dataclass
class Profile:
    rules: list[Rule] = dataclasses.field(default_factory=list)
    # Everything else: what happens when no rule holds, and its settings
    otherwise: Action = Action.accept
    settings: ProfileSettings = dataclasses.field(
        default_factory=ProfileSettings
    )
    # nick or nick pattern ("Wolf*") -> addresses (IRC users) seen using
    # it, so a blocked player stays blocked under a new nick
    blocked: dict[str, list[str]] = dataclasses.field(default_factory=dict)
    # "Who can attack": empty = anyone; same form as blocked
    allowed: dict[str, list[str]] = dataclasses.field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "rules": [rule.to_dict() for rule in self.rules],
            "otherwise": str(self.otherwise),
            "settings": self.settings.to_dict(),
            "blocked": {
                entry: list(addresses)
                for entry, addresses in self.blocked.items()
            },
            "allowed": {
                entry: list(addresses)
                for entry, addresses in self.allowed.items()
            },
        }

    def copy(self) -> "Profile":
        return Profile(
            list(self.rules),
            self.otherwise,
            self.settings,
            {entry: list(found) for entry, found in self.blocked.items()},
            {entry: list(found) for entry, found in self.allowed.items()},
        )


DEFAULT_PROFILE = "Default"
ROSTOK_RULE = Rule((Condition(RuleField.map, Operator.is_, ("l05_bar",)),))


def _rank_below(rank: RankEnum, or_before: bool = False) -> Condition:
    return Condition(
        RuleField.my_rank, Operator.below, (rank.name,), or_before
    )


def _squad_at_least(tier: str) -> Condition:
    return Condition(RuleField.squad, Operator.at_least, (tier,))


# at most one level above me: Veterans don't come for a Novice or Trainee,
# Alphas not for anyone below Veteran
TOO_STRONG_RULE = Rule(
    (
        _rank_below(RankEnum.experienced),
        _squad_at_least("veteran"),
        _rank_below(RankEnum.veteran, or_before=True),
        _squad_at_least("alpha"),
    )
)
# my rank is below this -> hunters after me in all; a Legend takes 20
HUNTERS_BELOW_RANK = (
    (RankEnum.experienced, 4),
    (RankEnum.veteran, 8),
    (RankEnum.master, 12),
    (RankEnum.legend, 16),
)


def default_profile() -> Profile:
    """Built in, never stored or edited."""
    return Profile(
        [ROSTOK_RULE, TOO_STRONG_RULE]
        + [
            Rule(
                (_rank_below(rank),),
                Action.accept,
                ProfileSettings(max_hunters=hunters),
            )
            for rank, hunters in HUNTERS_BELOW_RANK
        ]
    )


def penalty_profile() -> Profile:
    """For a sender who changed their settings after sending a squad: no
    protection by rank, or they could send 20 Alphas and hide behind
    Default."""
    return Profile([ROSTOK_RULE])


def valid_profile_name(name) -> bool:
    return (
        isinstance(name, str)
        and 0 < len(name.strip()) <= MAX_PROFILE_NAME
        and name == name.strip()
        and name.isprintable()
        and name.casefold() != DEFAULT_PROFILE.casefold()
    )


def load_profiles(config) -> dict[str, Profile]:
    """Default first, then the player's own profiles."""
    profiles = {DEFAULT_PROFILE: default_profile()}
    raw = getattr(config, "bounty_rule_profiles", None)
    if not isinstance(raw, dict):
        return profiles
    for name, data in list(raw.items())[:MAX_PROFILES]:
        if not valid_profile_name(name) or not isinstance(data, dict):
            continue
        profiles[name] = _parse_profile(data)
    return profiles


def _parse_profile(data: dict) -> Profile:
    settings = ProfileSettings.from_dict(data.get("settings"))
    rules = parse_rules(data.get("rules"), settings)
    try:
        otherwise = Action(data.get("otherwise", Action.accept))
    except ValueError:
        otherwise = Action.accept
    # profiles saved before round 4 had "Biggest squad I accept"
    raw_settings = data.get("settings")
    biggest = (
        raw_settings.get("max_size")
        if isinstance(raw_settings, dict)
        else None
    )
    if type(biggest) is int and 1 <= biggest < MAX_SIZE:
        rules.insert(
            0,
            Rule(
                (
                    Condition(
                        RuleField.size, Operator.more_than, (str(biggest),)
                    ),
                )
            ),
        )
    return Profile(
        rules[:MAX_RULES],
        otherwise,
        settings,
        parse_blocked(data.get("blocked")),
        parse_blocked(data.get("allowed")),
    )


def valid_blocked_entry(entry) -> bool:
    return (
        isinstance(entry, str)
        and 0 < len(entry) <= MAX_BLOCKED_PATTERN
        and entry.isprintable()
        and not any(character.isspace() for character in entry)
    )


def address_tokens(user: str, host: str) -> list[str]:
    """How a player's address is kept: "u:<IRC user>" (one per PC) and
    "h:<host>" (the IP or its name), lower case."""
    tokens = []
    if user:
        tokens.append(USER_TOKEN + user.lower())
    if host:
        tokens.append(HOST_TOKEN + host.lower())
    return [token for token in tokens if len(token) <= MAX_ADDRESS]


def parse_blocked(data) -> dict[str, list[str]]:
    """Config -> blocked (or allowed) players; anything malformed is
    dropped."""
    if not isinstance(data, dict):
        return {}
    blocked = {}
    for entry, addresses in list(data.items())[:MAX_BLOCKED]:
        if not valid_blocked_entry(entry):
            continue
        if not isinstance(addresses, list):
            addresses = []
        tokens = []
        for address in addresses:
            if not isinstance(address, str) or not address:
                continue
            if not address.startswith((USER_TOKEN, HOST_TOKEN)):
                address = USER_TOKEN + address  # kept before hosts were
            if len(address) <= MAX_ADDRESS and address not in tokens:
                tokens.append(address.lower())
        blocked[entry] = tokens[:MAX_ADDRESSES]
    return blocked


def _known(addresses: list[str], user: str, host: str) -> bool:
    return any(token in addresses for token in address_tokens(user, host))


def blocking_entry(
    profile: Profile, nick: str, user: str, host: str
) -> Optional[str]:
    """The blocked entry that covers this player, by nick, IRC user or
    host, or None."""
    for entry, addresses in profile.blocked.items():
        if matches_whole(entry, nick) or _known(addresses, user, host):
            return entry
    return None


def allowing_entry(
    profile: Profile, nick: str, user: str, host: str
) -> Optional[str]:
    """The "Who can attack" entry that lets this player in, or None. A
    known address lets them in under any nick. A plain nick with
    addresses only lets in someone from one of them, so another player
    taking that nick isn't let in; a pattern ("Wolf*") lets anyone in."""
    for entry, addresses in profile.allowed.items():
        if _known(addresses, user, host):
            return entry
        if matches_whole(entry, nick) and (not addresses or STAR in entry):
            return entry
    return None


def learn_address(
    profile: Profile,
    entry: str,
    user: str,
    host: str,
    allowed: bool = False,
) -> bool:
    """Remember the address an entry's nick came from; True if anything
    is new. A "Who can attack" nick keeps only its first address."""
    lists = profile.allowed if allowed else profile.blocked
    addresses = lists.get(entry)
    if addresses is None or (allowed and (addresses or STAR in entry)):
        return False
    new = [
        token for token in address_tokens(user, host) if token not in addresses
    ][: MAX_ADDRESSES - len(addresses)]
    addresses.extend(new)
    return bool(new)


def active_name(config, profiles: dict[str, Profile]) -> str:
    name = getattr(config, "bounty_rule_profile", "")
    return name if name in profiles else DEFAULT_PROFILE


def active_profile(config) -> Profile:
    profiles = load_profiles(config)
    return profiles[active_name(config, profiles)]


def save_profiles(config, profiles: dict[str, Profile], active: str):
    """Stores the player's own profiles (never Default)."""
    config.bounty_rule_profiles = {
        name: profile.to_dict()
        for name, profile in list(profiles.items())
        if valid_profile_name(name)
    }
    config.bounty_rule_profile = active if active in profiles else ""


def deciding_rule(
    rules: Iterable[Rule], facts: ContractFacts
) -> Optional[Rule]:
    """The first rule that matches, or None (Everything else decides)."""
    return next((rule for rule in rules if rule.matches(facts)), None)


def decide(
    profile: Profile, facts: ContractFacts
) -> Optional[ProfileSettings]:
    """The settings the squad comes with, or None when it is refused."""
    rule = deciding_rule(profile.rules, facts)
    if rule is not None:
        return rule.settings  # None for Refuse
    return profile.settings if profile.otherwise == Action.accept else None


def refuses(profile: Profile, facts: ContractFacts) -> bool:
    return decide(profile, facts) is None


def map_rules_for_game(profile: Profile, facts: ContractFacts) -> str:
    """
    The rules the game must still read, in order, to decide a map later:
    "<rule>;<rule>", each rule "r" (refuse) or "a" (accept) followed by
    its map conditions "&is:id,id" / "&not:id". A rule with "or" is sent
    as one rule per "or" part. Parts whose other lines don't hold for this
    contract can never match and are left out; Everything else ends the
    list. "-" when nothing would ever refuse.
    """
    encoded = []
    catch_all = False
    for rule in profile.rules:
        letter = "r" if rule.action == Action.refuse else "a"
        for group in rule.groups:
            if not all(
                item.holds(facts)
                for item in group
                if item.field != RuleField.map
            ):
                continue
            map_lines = [item for item in group if item.field == RuleField.map]
            encoded.append(
                letter
                + "".join(
                    ("&is:" if item.operator == Operator.is_ else "&not:")
                    + ",".join(item.values)
                    for item in map_lines
                )
            )
            if not map_lines:
                catch_all = True  # holds on every map: nothing after it
                break
        if catch_all:
            break
    if not catch_all and profile.otherwise == Action.refuse:
        encoded.append("r")
    if not any(text.startswith("r") for text in encoded):
        return NO_MAP_RULES
    return ";".join(encoded)

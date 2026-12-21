"""
Bounty rules: what the hunted player refuses, built from drop-downs.

A rule blocks a contract when all its conditions are true. Rules live in
named profiles (config.bounty_rule_profiles); the active one is
config.bounty_rule_profile. Everything read from the config is validated
here: a broken entry is dropped, never trusted.

When a contract is accepted, the rules that could still block it on another
map (Next map, Follow, carry-over) are saved with it as map conditions and
sent to the game. Changing rules or profiles later never touches it.
"""

import logging
from dataclasses import dataclass
from enum import StrEnum
from typing import Iterable, Optional

from pysaic.enums import LocationEnum, RankEnum, ReputationEnum
from pysaic.use_cases.bounty import FACTION_NAMES, TIERS
from pysaic.use_cases.bounty_pricing import MAX_SIZE, LocationMode

logger = logging.getLogger(__name__)

MAX_PROFILES = 20
MAX_PROFILE_NAME = 32
MAX_RULES = 30
MAX_CONDITIONS = 8
MAX_VALUES = 40
NO_MAP_RULES = "-"


class RuleField(StrEnum):
    map = "map"
    squad = "squad"
    faction = "faction"
    size = "size"
    follow = "follow"
    where = "where"
    my_rank = "my_rank"
    my_reputation = "my_reputation"


class Operator(StrEnum):
    is_ = "is"
    is_not = "is_not"
    at_least = "at_least"
    below = "below"
    more_than = "more_than"


RANKS = tuple(rank.name for rank in RankEnum if rank != RankEnum.unknown)
REPUTATIONS = tuple(
    reputation.name
    for reputation in ReputationEnum
    if reputation != ReputationEnum.unknown
)
SIZES = tuple(str(size) for size in range(0, MAX_SIZE))
MODES = tuple(mode.value for mode in LocationMode)


def map_ids() -> tuple[str, ...]:
    return tuple(
        location.name
        for location in LocationEnum
        if location != LocationEnum.unknown
    )


# field -> (operators, allowed values (callable for maps), many values?)
FIELDS = {
    RuleField.map: ((Operator.is_, Operator.is_not), map_ids, True),
    RuleField.squad: ((Operator.is_, Operator.at_least), lambda: TIERS, True),
    RuleField.faction: (
        (Operator.is_, Operator.is_not),
        lambda: tuple(FACTION_NAMES),
        True,
    ),
    RuleField.size: ((Operator.more_than,), lambda: SIZES, False),
    RuleField.follow: ((Operator.is_,), lambda: ("on", "off"), False),
    RuleField.where: ((Operator.is_, Operator.is_not), lambda: MODES, True),
    RuleField.my_rank: (
        (Operator.below, Operator.at_least),
        lambda: RANKS,
        False,
    ),
    RuleField.my_reputation: (
        (Operator.below, Operator.at_least),
        lambda: REPUTATIONS,
        False,
    ),
}
ORDERED = {
    RuleField.squad: TIERS,
    RuleField.my_rank: RANKS,
    RuleField.my_reputation: REPUTATIONS,
}


@dataclass(frozen=True)
class Condition:
    field: RuleField
    operator: Operator
    values: tuple[str, ...]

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
        operators, allowed, many = FIELDS[field]
        if (
            operator not in operators
            or not isinstance(values, list)
            or not 1 <= len(values) <= (MAX_VALUES if many else 1)
        ):
            return None
        known = set(allowed())
        if not all(
            isinstance(value, str) and value in known for value in values
        ):
            return None
        return cls(field, operator, tuple(dict.fromkeys(values)))

    def to_dict(self) -> dict:
        return {
            "field": str(self.field),
            "operator": str(self.operator),
            "values": list(self.values),
        }

    def holds(self, facts: "ContractFacts") -> bool:
        value = facts.value(self.field)
        match self.operator:
            case Operator.is_:
                return value in self.values
            case Operator.is_not:
                return value not in self.values
            case Operator.more_than:
                return int(value) > int(self.values[0])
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


@dataclass(frozen=True)
class Rule:
    conditions: tuple[Condition, ...]

    @classmethod
    def from_dict(cls, data) -> Optional["Rule"]:
        if not isinstance(data, dict):
            return None
        raw = data.get("conditions")
        if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_CONDITIONS:
            return None
        conditions = [Condition.from_dict(item) for item in raw]
        if any(condition is None for condition in conditions):
            return None
        return cls(tuple(conditions))

    def to_dict(self) -> dict:
        return {"conditions": [item.to_dict() for item in self.conditions]}

    @property
    def map_conditions(self) -> tuple[Condition, ...]:
        return tuple(
            item for item in self.conditions if item.field == RuleField.map
        )

    def blocks(self, facts: "ContractFacts") -> bool:
        """True when every condition holds. An unknown map (Next map before
        the target got there) never blocks: the game checks it later."""
        for condition in self.conditions:
            if condition.field == RuleField.map and facts.map_id is None:
                return False
            if not condition.holds(facts):
                return False
        return True

    def blocks_apart_from_map(self, facts: "ContractFacts") -> bool:
        return all(
            condition.holds(facts)
            for condition in self.conditions
            if condition.field != RuleField.map
        )


@dataclass(frozen=True)
class ContractFacts:
    map_id: Optional[str]  # None: not known yet (Next map)
    squad: str
    faction: str
    size: int
    follow: bool
    where: LocationMode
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
            case RuleField.where:
                return str(self.where)
        return str(getattr(self, field.value))


def parse_profile(data) -> list[Rule]:
    """Config list -> rules; broken rules are dropped and logged."""
    if not isinstance(data, list):
        return []
    rules = []
    for item in data[:MAX_RULES]:
        rule = Rule.from_dict(item)
        if rule is None:
            logger.warning("Dropping a broken bounty rule: %r", item)
            continue
        rules.append(rule)
    return rules


def valid_profile_name(name) -> bool:
    return (
        isinstance(name, str)
        and 0 < len(name.strip()) <= MAX_PROFILE_NAME
        and name == name.strip()
        and name.isprintable()
    )


def load_profiles(config) -> dict[str, list[Rule]]:
    raw = getattr(config, "bounty_rule_profiles", None)
    if not isinstance(raw, dict):
        return {}
    profiles = {}
    for name, rules in list(raw.items())[:MAX_PROFILES]:
        if valid_profile_name(name):
            profiles[name] = parse_profile(rules)
    return profiles


def active_rules(config) -> list[Rule]:
    name = getattr(config, "bounty_rule_profile", "")
    return load_profiles(config).get(name, []) if name else []


def save_profiles(config, profiles: dict[str, list[Rule]], active: str):
    config.bounty_rule_profiles = {
        name: [rule.to_dict() for rule in rules]
        for name, rules in list(profiles.items())[:MAX_PROFILES]
        if valid_profile_name(name)
    }
    config.bounty_rule_profile = active if active in profiles else ""


def first_blocking(
    rules: Iterable[Rule], facts: ContractFacts
) -> Optional[Rule]:
    return next((rule for rule in rules if rule.blocks(facts)), None)


def map_rules_for_game(rules: Iterable[Rule], facts: ContractFacts) -> str:
    """
    The map conditions the game must still check for this contract, as
    "<rule>;<rule>" with each rule "is:id,id&not:id". Only rules whose
    other conditions already hold for this contract are kept; "-" if none.
    """
    encoded = []
    for rule in rules:
        if not rule.map_conditions or not rule.blocks_apart_from_map(facts):
            continue
        encoded.append(
            "&".join(
                ("is:" if item.operator == Operator.is_ else "not:")
                + ",".join(item.values)
                for item in rule.map_conditions
            )
        )
    return ";".join(encoded) or NO_MAP_RULES

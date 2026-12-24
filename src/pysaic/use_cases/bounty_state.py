"""
Bounty squads, phase 2: what the TARGET's app knows.

- BountyInfo: the game's bounty info (real faction, and how every faction
  stands towards it in this game: used when the price profile has game
  relations on). Rank,
  reputation and map come from the lines the game already sends
  (State.player). The game sends the Info after those on every handshake.
  The app answers bounty requests from this cache, never asking the game;
  while the game is away or loading the cache is empty and everything is
  refused.
- BountyContractStore: accepted contracts, kept in a file outside the game
  save, so loading an older save can't charge or spawn twice.
"""

import json
import logging
import os
import re
import time
from dataclasses import MISSING, asdict, dataclass, fields
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType
from typing import Iterator, Mapping, Optional

from pysaic.enums import RankEnum, ReputationEnum
from pysaic.use_cases.bounty_pricing import (
    BASE_PRICE,
    DEFAULT_TABLES,
    FACTION_MULTIPLIERS,
    MAX_SIZE,
    TIER_MULTIPLIERS,
    BountyPrice,
    LocationMode,
    PriceTables,
    Standing,
    calculate_price,
)
from pysaic.use_cases.bounty_rules import SETTING_LIMITS

logger = logging.getLogger(__name__)

MAX_INFO_LINE_LENGTH = 400
CONTRACT_ID_PATTERN = re.compile(r"^[0-9A-Za-z_-]{1,32}$")
MAP_RULES_PATTERN = re.compile(r"^(-|[a-z0-9_,:;&]{1,2000})$")
MAX_NICK_LENGTH = 32
MAX_USER_LENGTH = 64
MAX_PDA_OWNER_LENGTH = 64
MAX_STORED_CONTRACTS = 200


@dataclass(frozen=True)
class BountyInfo:
    base_faction: str
    received_at: float
    # hired faction -> its relation to me in this game; a faction missing
    # (old or modded script) is priced from the table alone
    standings: Mapping[str, Standing] = MappingProxyType({})


def parse_info(rest: str, now: Optional[float] = None) -> Optional[BountyInfo]:
    """
    "<base faction>/<faction>:<standing>,..." from Bounty/Info/...; a bad
    standing pair is skipped. None (and a warning) for a bad base faction.
    """
    if len(rest) > MAX_INFO_LINE_LENGTH:
        logger.warning("Bounty info line too long: %d", len(rest))
        return None
    base_faction, separator, standings_text = rest.partition("/")
    if not separator or base_faction not in FACTION_MULTIPLIERS:
        logger.warning("Bad bounty info: %r", rest)
        return None
    standings: dict[str, Standing] = {}
    for pair in standings_text.split(","):
        faction, _, letter = pair.partition(":")
        try:
            standing = Standing(letter)
        except ValueError:
            standing = None
        if faction not in FACTION_MULTIPLIERS or standing is None:
            logger.warning("Bad bounty info standing: %r", pair)
            continue
        standings.setdefault(faction, standing)
    return BountyInfo(
        base_faction=base_faction,
        standings=MappingProxyType(standings),
        received_at=time.time() if now is None else now,
    )


def price_for_target(
    info: Optional[BountyInfo],
    *,
    rank: RankEnum,
    reputation: ReputationEnum,
    map_id: str,
    faction: str,
    tier: str,
    size: int,
    mode: LocationMode,
    follow: bool = False,
    base_price: int = BASE_PRICE,
    tables: PriceTables = DEFAULT_TABLES,
    already: int = 0,
) -> Optional[BountyPrice]:
    """None while the cache is stale or the contract can't be offered."""
    if info is None:
        return None
    return calculate_price(
        rank=rank,
        reputation=reputation,
        target_faction=info.base_faction,
        map_id=map_id,
        faction=faction,
        tier=tier,
        size=size,
        mode=mode,
        follow=follow,
        base_price=base_price,
        tables=tables,
        relation=info.standings.get(faction),
        already=already,
    )


class ContractStatus(StrEnum):
    accepted = "accepted"  # paid, waiting for its spawn
    active = "active"  # squad spawned and hunting
    finished = "finished"  # wiped out, killed me, despawned or map over
    cancelled = "cancelled"  # refunded


OPEN_STATUSES = frozenset({ContractStatus.accepted, ContractStatus.active})


# limits for the settings a contract carries
CONTRACT_LIMITS = {
    name: SETTING_LIMITS[name]
    for name in (
        "next_squad_seconds",
        "ttl_minutes",
        "wave_size",
    )
}


@dataclass
class BountyContract:
    contract_id: str
    sender_nick: str
    sender_user: str
    faction: str
    tier: str
    size: int
    mode: LocationMode
    # map the price was quoted on (Current map rules), or the map a
    # Specific map contract waits for
    map_id: str
    # locked once paid: later rank/reputation changes don't re-price it
    price: int
    status: ContractStatus = ContractStatus.accepted
    created_at: float = 0.0
    updated_at: float = 0.0
    # cancelled after it was paid, refund not sent yet (sender offline)
    refund_due: bool = False
    # the game reported its first wave (Next/Specific map wait until then)
    spawned: bool = False
    # keeps hunting across map changes until wiped out; never expires
    follow: bool = False
    # the target's map rules when it was accepted (bounty_rules), for the
    # game: "-" or "is:<map>,<map>&not:<map>;..."
    map_rules: str = "-"
    # from the rule that accepted it (bounty_rules.ProfileSettings)
    all_at_once: bool = True
    next_squad_seconds: int = 60
    ttl_minutes: int = 60
    wave_size: int = 4
    # the sender's app said it paid (PAID): only then the squad goes out
    paid: bool = False
    # the squad is dead: when its price and who paid it reach me (0 = done)
    reward_at: float = 0.0
    # only others killed it: I hear who paid, but get no money
    died_on_the_way: bool = False
    # I opened its leader's PDA, so I know who paid; the money comes from it
    pda_opened: bool = False
    pda_owner: str = ""
    # it ended and I said /bounty ready: no pause after it any more
    pause_over: bool = False

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_STATUSES

    def to_json(self) -> dict:
        return asdict(self)

    @classmethod
    def from_json(cls, data: object) -> Optional["BountyContract"]:
        """None for anything malformed (the file may have been edited)."""
        if not isinstance(data, dict):
            return None
        # saved before PAID existed: those were paid at ACCEPTED
        data = {"paid": True, **data}
        # saved before the limit became a number of hunters
        data.pop("max_contracts", None)
        names = {field.name for field in fields(cls)}
        required = {
            field.name
            for field in fields(cls)
            if field.default is MISSING and field.default_factory is MISSING
        }
        if not required <= set(data) <= names:
            return None
        try:
            contract = cls(
                **{
                    **data,
                    "mode": LocationMode(data["mode"]),
                    "status": ContractStatus(data["status"]),
                }
            )
        except (TypeError, ValueError):
            return None
        return contract if contract.is_valid() else None

    def is_valid(self) -> bool:
        return (
            isinstance(self.contract_id, str)
            and bool(CONTRACT_ID_PATTERN.match(self.contract_id))
            and isinstance(self.sender_nick, str)
            and 0 < len(self.sender_nick) <= MAX_NICK_LENGTH
            and isinstance(self.sender_user, str)
            and len(self.sender_user) <= MAX_USER_LENGTH
            and self.faction in FACTION_MULTIPLIERS
            and self.tier in TIER_MULTIPLIERS
            and type(self.size) is int
            and 1 <= self.size <= MAX_SIZE
            and isinstance(self.map_id, str)
            and type(self.price) is int
            and self.price > 0
            and isinstance(self.created_at, (int, float))
            and isinstance(self.updated_at, (int, float))
            and isinstance(self.reward_at, (int, float))
            and isinstance(self.refund_due, bool)
            and isinstance(self.spawned, bool)
            and isinstance(self.follow, bool)
            and isinstance(self.map_rules, str)
            and bool(MAP_RULES_PATTERN.match(self.map_rules))
            and isinstance(self.all_at_once, bool)
            and isinstance(self.paid, bool)
            and isinstance(self.pause_over, bool)
            and isinstance(self.pda_opened, bool)
            and isinstance(self.pda_owner, str)
            and len(self.pda_owner) <= MAX_PDA_OWNER_LENGTH
            and isinstance(self.died_on_the_way, bool)
            and all(
                type(getattr(self, name)) is int
                and low <= getattr(self, name) <= high
                for name, (low, high) in CONTRACT_LIMITS.items()
            )
        )


class BountyContractStore:
    """Contracts on this player, saved as JSON next to the app's other data."""

    def __init__(self, path: Path):
        self.path = path
        self._contracts: dict[str, BountyContract] = {}

    def load(self) -> None:
        self._contracts = {}
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except (OSError, ValueError):
            logger.exception("Could not read bounty contracts")
            return
        if not isinstance(raw, list):
            logger.warning("Bounty contracts file is not a list, ignored")
            return
        for item in raw:
            contract = BountyContract.from_json(item)
            if contract is None:
                logger.warning("Dropped malformed bounty contract: %r", item)
                continue
            self._contracts[contract.contract_id] = contract

    def save(self) -> None:
        self._prune()
        temporary = self.path.with_suffix(".tmp")
        temporary.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(
            json.dumps(
                [contract.to_json() for contract in self._contracts.values()],
                indent=1,
            ),
            encoding="utf-8",
        )
        os.replace(temporary, self.path)

    def _prune(self) -> None:
        # keep every open contract, drop the oldest closed ones; those with
        # paid money on its way to somebody go last
        excess = len(self._contracts) - MAX_STORED_CONTRACTS
        if excess <= 0:
            return
        closed = sorted(
            (
                contract
                for contract in self._contracts.values()
                if not contract.is_open
            ),
            key=lambda contract: (
                contract.paid
                and (contract.refund_due or contract.reward_at > 0),
                contract.updated_at,
            ),
        )
        for contract in closed[:excess]:
            del self._contracts[contract.contract_id]

    def add(self, contract: BountyContract) -> bool:
        """False for an invalid contract or a contract id seen before."""
        if not contract.is_valid() or contract.contract_id in self._contracts:
            return False
        now = time.time()
        contract.created_at = contract.created_at or now
        contract.updated_at = now
        self._contracts[contract.contract_id] = contract
        self.save()
        return True

    def get(self, contract_id: str) -> Optional[BountyContract]:
        return self._contracts.get(contract_id)

    def set_status(
        self,
        contract_id: str,
        status: ContractStatus,
        refund_due: bool = False,
    ) -> bool:
        """Closed contracts stay closed."""
        contract = self._contracts.get(contract_id)
        if contract is None or not contract.is_open:
            return False
        contract.status = status
        contract.refund_due = refund_due
        contract.updated_at = time.time()
        self.save()
        return True

    def mark_paid(self, contract_id: str) -> bool:
        contract = self._contracts.get(contract_id)
        if contract is None or not contract.is_open or contract.paid:
            return False
        contract.paid = True
        contract.updated_at = time.time()
        self.save()
        return True

    def mark_spawned(self, contract_id: str) -> None:
        contract = self._contracts.get(contract_id)
        if contract is not None and contract.is_open and not contract.spawned:
            contract.spawned = True
            contract.updated_at = time.time()
            self.save()

    def end_pause(self) -> None:
        """New squads may come now. Contracts that are still open are left
        alone, and so are the payout and refund of closed ones."""
        for contract in self._contracts.values():
            if contract.status == ContractStatus.finished:
                contract.pause_over = True
        self.save()

    def refunds_due(self) -> list[BountyContract]:
        return [
            contract
            for contract in self._contracts.values()
            if contract.refund_due
        ]

    def clear_refund(self, contract_id: str) -> None:
        contract = self._contracts.get(contract_id)
        if contract is not None and contract.refund_due:
            contract.refund_due = False
            self.save()

    def all_contracts(self) -> list[BountyContract]:
        return list(self._contracts.values())

    def open_contracts(self) -> Iterator[BountyContract]:
        return (
            contract
            for contract in self._contracts.values()
            if contract.is_open
        )

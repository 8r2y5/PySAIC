"""Bounty CTCPs: constants, the book of quotes and contracts, and helpers
shared by the sender, the target and the Place Bounty dialog."""

import json
import logging
import os
import random
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Optional

import inject

from pysaic.config import Config
from pysaic.controllers import game as game_controller
from pysaic.crc_strings.use_case import load_by_key
from pysaic.entities import (
    IncomingEvent,
    IncomingQueue,
    IrcUser,
    OutgoingCTCP,
    OutgoingQueue,
)
from pysaic.enums import IrcEvents, LocationEnum, RankEnum, ReputationEnum
from pysaic.settings import DEBUG, PROJECT_PATH
from pysaic.state import State
from pysaic.use_cases.avatar import calculate_icon_based_on_faction_and_name
from pysaic.use_cases.bounty import FACTION_NAMES
from pysaic.use_cases.bounty_penalty import punished
from pysaic.use_cases.bounty_pricing import PRICE_CAP, LocationMode
from pysaic.use_cases.bounty_rules import (
    ContractFacts,
    Profile,
    ProfileSettings,
    active_profile,
    decide,
    penalty_profile,
)
from pysaic.use_cases.bounty_state import (
    CONTRACT_ID_PATTERN,
    MAX_USER_LENGTH,
    BountyContractStore,
)
from pysaic.use_cases.irc_mode_to_user_type import ModeNames

logger = logging.getLogger(__name__)


CTCP_NAME = "SAICBOUNTY"


PROTOCOL_VERSION = "1"


MAX_CTCP_LENGTH = 200


QUOTE_SECONDS = 60
# a request nobody answered (off, blocked, offline or flood) is given up
NO_ANSWER_SECONDS = 15
# the sender's app has this long after ACCEPTED to say it paid (PAID);
# without it the contract is dropped and no squad comes
PAY_SECONDS = 60
# a refund is sent again this often until the sender says it got it
REFUND_RETRY_SECONDS = 60
# quote answers I send per minute, from everyone together: IRC sends one
# line a second, so a flood of asks under any number of names can't hold
# up my own chat
QUOTE_REPLIES_PER_MINUTE = 20


# a sender may ask this often (per user id); faster requests are dropped
QUOTE_MIN_GAP_SECONDS = 3


# open offers kept at once (an offer is not a contract)
MAX_QUOTES = 20


# mirror check: before offering, the target asks the sender's app whether
# it would take the same squad itself; only players who can be hunted can
# hunt. An answer is waited for this long, a yes is trusted this long.
MIRROR_SECONDS = 10
MIRROR_OK_SECONDS = 120
MAX_MIRRORS = 20


# the next map isn't known yet: priced as an ordinary (wild) map
NEXT_MAP_PRICE_ID = ""


NO_MAP = "-"


MAP_ID_PATTERN = re.compile(r"^[a-z0-9_]{1,40}$")


# the game keeps at most this many contracts (pysaic_bounty MAX_CONTRACTS)
GAME_MAX_CONTRACTS = 60


MAX_AGE_SECONDS = 86400


# every refusal (rules, cooldown, full, bounties off) looks the same to the
# sender: one of these at random, so it can't tell the reasons apart
REFUSALS = (
    "Nobody wants to take the contract currently.",
    "No one is willing to go there for any price.",
    "The stalkers you asked just shook their heads.",
    "Nobody answered the call. Try again later.",
)


USAGE = (
    "Usage: /bounty <nick> opens the Place Bounty window in game, or "
    "/bounty <nick> <faction> <novice|advanced|veteran|alpha> "
    "[size 1-20] [current|next|area:<name>] [follow], then /bounty confirm "
    "or /bounty cancel. /bounty ready ends the pause after a squad that "
    "came for you"
)


IS_FROZEN = bool(getattr(sys, "frozen", False))


REQUEST_ID_PATTERN = CONTRACT_ID_PATTERN


NICK_PATTERN = re.compile(r"^[^\s/\x00-\x1f]{1,32}$")


# the dialog numbers its requests: 1-9 digits
ASK_PATTERN = re.compile(r"^[0-9]{1,9}$")


# OFFER breakdown: rank, reputation, faction, tier, map, standing, size,
# follow, overkill, each with 2 decimals
BREAKDOWN_PATTERN = re.compile(
    r"^[0-9]{1,3}\.[0-9]{2}(,[0-9]{1,3}\.[0-9]{2}){8}$"
)


FLAVOUR_FILE = "bounty_flavour.xml"


class Action(StrEnum):
    quote = "QUOTE"
    offer = "OFFER"
    no = "NO"
    confirm = "CONFIRM"
    accepted = "ACCEPTED"
    cancel = "CANCEL"
    status = "STATUS"
    refund = "REFUND"
    mirror = "MIRROR"
    mirrored = "MIRRORED"
    paid = "PAID"
    refunded = "REFUNDED"


@dataclass(frozen=True)
class QuoteAsk:
    """A valid QUOTE: what the sender asks for, before it's priced."""

    request_id: str
    faction: str
    tier: str
    size: int
    mode: LocationMode
    map_id: str
    # the map the price is worked out for (Next map has its own price)
    price_map: str
    follow: bool
    facts: ContractFacts


@dataclass
class Quote:
    """An OFFER this target made; single use, short lived."""

    contract_id: str
    sender_nick: str
    sender_user: str
    faction: str
    tier: str
    size: int
    mode: LocationMode
    map_id: str
    follow: bool
    price: int
    # what the target's rules are checked against (again on CONFIRM)
    facts: ContractFacts
    # the cache it was priced from: a new full PUT voids it
    info_received_at: float
    expires_at: float
    # hunters already after me when it was priced: more now void it
    already: int = 0


@dataclass
class PendingMirror:
    """An offer held back until the sender's app answers MIRROR."""

    sender_nick: str
    sender_user: str
    squad: tuple
    quote: Quote
    # OFFER fields after the request id: contract id, price, breakdown, base
    offer: tuple
    request_id: str
    expires_at: float


@dataclass
class SentRequest:
    """My /bounty, from QUOTE until ACCEPTED, NO or timeout."""

    request_id: str
    target: str
    faction: str
    tier: str
    size: int
    sent_at: float
    mode: LocationMode = LocationMode.current_map
    map_id: str = NO_MAP
    follow: bool = False
    contract_id: Optional[str] = None
    price: Optional[int] = None
    offered_at: Optional[float] = None
    confirmed: bool = False
    breakdown: str = ""
    # set when the in-game dialog asked: answers go back to the game
    dialog_ask: Optional[str] = None
    # my own bounty settings when I asked (bounty_penalty): changing them
    # before the target accepts doesn't escape the watch
    settings_when_asked: str = ""


@dataclass
class PaidContract:
    """A contract I paid for; a refund is taken only once."""

    target: str
    price: int
    finished: bool = False
    # told that the squad is out (once, however often the target says it)
    spawned: bool = False
    # the target's IRC user: its refund and news count under a new nick
    target_user: str = ""


# contracts I paid for are kept on disk, so a refund or status the target
# sends after I restarted the app still counts; finished ones are dropped
MAX_PAID = 200


def load_paid(path: Path) -> dict[str, PaidContract]:
    """Anything malformed (the file may have been edited) is dropped."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError):
        logger.exception("Could not read paid bounties")
        return {}
    paid = {}
    for contract_id, data in (raw if isinstance(raw, dict) else {}).items():
        if (
            isinstance(contract_id, str)
            and CONTRACT_ID_PATTERN.match(contract_id)
            and isinstance(data, dict)
            and {"target", "price"} <= set(data)
            and set(data) <= {"target", "price", "target_user"}
            and isinstance(data["target"], str)
            and NICK_PATTERN.match(data["target"])
            and type(data["price"]) is int
            and 0 < data["price"] <= PRICE_CAP
            and isinstance(data.get("target_user", ""), str)
            and len(data.get("target_user", "")) <= MAX_USER_LENGTH
        ):
            paid[contract_id] = PaidContract(
                data["target"],
                data["price"],
                target_user=data.get("target_user", ""),
            )
    return dict(list(paid.items())[-MAX_PAID:])


def save_paid(path: Path, paid: dict[str, PaidContract]) -> None:
    waiting = {
        contract_id: {
            "target": contract.target,
            "price": contract.price,
            "target_user": contract.target_user,
        }
        for contract_id, contract in paid.items()
        if not contract.finished
    }
    try:
        temporary = path.with_suffix(".tmp")
        temporary.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_text(
            json.dumps(dict(list(waiting.items())[-MAX_PAID:]), indent=1),
            encoding="utf-8",
        )
        os.replace(temporary, path)
    except OSError:
        logger.exception("Could not save paid bounties")


@dataclass
class BountyBook:
    store_path: object = None
    quotes: dict[str, Quote] = field(default_factory=dict)
    last_quote_request: dict[str, float] = field(default_factory=dict)
    # when I answered quotes in the last minute (QUOTE_REPLIES_PER_MINUTE)
    quote_replies: list[float] = field(default_factory=list)
    # mirror id -> offer waiting for MIRRORED; (user, squad) -> trusted
    # until (a yes from that sender for that squad)
    mirrors: dict[str, PendingMirror] = field(default_factory=dict)
    mirror_ok: dict[tuple, float] = field(default_factory=dict)
    sent: Optional[SentRequest] = None
    # contract id -> when its refund was last sent (until REFUNDED)
    refund_sent_at: dict[str, float] = field(default_factory=dict)
    # contract id -> the made-up stalker who tells me about that squad
    informants: dict[str, str] = field(default_factory=dict)
    # who paid for the squads that were out when I died, for after the load
    death_news: list[str] = field(default_factory=list)
    _paid: Optional[dict[str, PaidContract]] = None
    _store: Optional[BountyContractStore] = None

    @property
    def paid_path(self) -> Path:
        if self.store_path is None:
            return PROJECT_PATH / "bounty_paid.json"
        store_path = Path(self.store_path)
        return store_path.with_name(f"{store_path.stem}_paid.json")

    @property
    def paid(self) -> dict[str, PaidContract]:
        """Contracts I paid for, waiting for their end or a refund."""
        if self._paid is None:
            self._paid = load_paid(self.paid_path)
        return self._paid

    def save_paid(self) -> None:
        save_paid(self.paid_path, self.paid)

    @property
    def store(self) -> BountyContractStore:
        if self._store is None:
            self._store = BountyContractStore(
                self.store_path or PROJECT_PATH / "bounty_contracts.json"
            )
            self._store.load()
        return self._store


def book(state: State) -> BountyBook:
    if getattr(state, "bounty", None) is None:
        state.bounty = BountyBook()
    return state.bounty


def self_test_allowed(config: Config) -> bool:
    """Dev only: /bounty on yourself, with PYSAIC_DEBUG=1 or the
    bounty_self_test config key. Never in a release (frozen) build."""
    return (bool(config.bounty_self_test) or DEBUG) and not IS_FROZEN


def sender_id(author: IrcUser) -> str:
    """Per-sender limits count the IRC user (one per PC), not the nick."""
    return (author.user or author.host or author.nick or "").lower()


def same_player(author: IrcUser, nick: str, user: str) -> bool:
    """The IRC user (one per PC) if I know it, else the nick."""
    if user:
        return sender_id(author) == user
    return author.nick.lower() == nick.lower()


def _content(action: Action, *parts: object) -> str:
    return f"{CTCP_NAME}.{action} {PROTOCOL_VERSION}/" + "/".join(
        str(part) for part in parts
    )


def _send(state: State, target: str, action: Action, *parts: object):
    content = _content(action, *parts)
    if target.lower() == state.nick.lower():
        # self-test: both sides are this app
        logger.info("Bounty CTCP to myself: %s", content)
        from pysaic.use_cases.bounty_protocol import handle_incoming_ctcp

        handle_incoming_ctcp(
            IrcUser(state.nick, "self", "self"), content, state=state
        )
        return
    logger.info("Sending bounty CTCP to %s: %s", target, content)
    outgoing_queue = inject.instance(OutgoingQueue)
    outgoing_queue.put_nowait(
        OutgoingCTCP(target=target, content=content, send_as=IrcEvents.PRIVMSG)
    )


def _info(text: str):
    inject.instance(IncomingQueue).put_nowait(
        IncomingEvent.create_information_event(text)
    )


def _stalker_news(actor: str, author: str, text: str):
    """A message in my game only, told by a made-up stalker, not PySAIC."""
    game_controller.add_channel_message_to_game(
        faction_actor=actor,
        author=author,
        icon_id=calculate_icon_based_on_faction_and_name(actor, author),
        reputation_author=str(ReputationEnum.unknown),
        rank_author=str(RankEnum.unknown),
        highlight="True",
        # never empty: the game reads the line by its fields
        user_type=str(ModeNames.NORMAL),
        content=text,
    )


def _faction_name(faction: str) -> str:
    return FACTION_NAMES.get(faction, faction)


def _squashed(text: str) -> str:
    return re.sub(r"[\s_\-'.]", "", text).lower()


def known_map_id(map_id: str) -> bool:
    return (
        bool(MAP_ID_PATTERN.match(map_id))
        and map_id != LocationEnum.unknown.name
        and map_id in LocationEnum.__members__
    )


def resolve_map(text: str) -> Optional[str]:
    """Level id or map name from locations.yml -> level id."""
    if known_map_id(text.lower()):
        return text.lower()
    wanted = _squashed(text)
    for location in LocationEnum:
        if location.name != LocationEnum.unknown.name and (
            _squashed(str(location.value)) == wanted
        ):
            return location.name
    return None


def _map_name(map_id: str) -> str:
    location = LocationEnum.__members__.get(map_id)
    return str(location.value) if location is not None else map_id


def _mode_text(mode: LocationMode, map_id: str, follow: bool) -> str:
    match mode:
        case LocationMode.next_map:
            where = "waiting where they go next"
        case LocationMode.specific_map:
            where = f"waiting for them in {_map_name(map_id)}"
        case _:
            where = "where they are now"
    return f"{where}, then following them across the Zone" if follow else where


def flavour_line(faction: str, target: str, map_id: str) -> Optional[str]:
    """A random line about the hired faction; pure flavour, may be None."""
    try:
        lines = [
            line
            for line in load_by_key(FLAVOUR_FILE, faction)
            if line and not line.isspace()
        ]
    except (StopIteration, OSError, ET.ParseError):
        logger.warning("No bounty flavour for %r", faction)
        return None
    if not lines:
        return None
    where = _map_name(map_id) if known_map_id(map_id) else "the Zone"
    return (
        random.choice(lines)
        .strip()
        .replace("$target", target)
        .replace("$map", where)
        .replace("$faction", _faction_name(faction))
    )


def _to_dialog(request: Optional[SentRequest], *parts: object) -> bool:
    """Sends Bounty/<parts> to the dialog that asked; False if none did."""
    if request is None or request.dialog_ask is None:
        return False
    game_controller.send_bounty_line_to_game(
        "Bounty/" + "/".join(str(part) for part in parts)
    )
    return True


def _dialog_refused(ask: str):
    game_controller.send_bounty_line_to_game(f"Bounty/Refused/{ask}")


def taken_with(
    profile: Profile, squad: tuple, state: State
) -> Optional[ProfileSettings]:
    """The settings I would take this squad with here and now, None if my
    rules refuse it or it is more men than I ever let after me."""
    faction, tier, size, follow = squad
    facts = ContractFacts(
        map_id=state.player.location.name,
        squad=tier,
        faction=faction,
        size=size,
        follow=follow,
        my_rank=state.player.rank,
        my_reputation=state.player.reputation,
    )
    settings = decide(profile, facts)
    if settings is None or size > settings.max_hunters:
        return None
    return settings


def my_rules_take(squad: tuple, state: State, config: Config) -> bool:
    """Would my own rules let this squad come after me? Asked before I send
    it, so I'm told why instead of getting a vague refusal."""
    profile = penalty_profile() if punished(config) else active_profile(config)
    return taken_with(profile, squad, state) is not None

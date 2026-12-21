"""
Bounty squads, phase 3: /bounty between two players.

SAICBOUNTY.<ACTION> <version>/<fields...> CTCPs (PRIVMSG):

  sender -> target  QUOTE    1/<request id>/<faction>/<tier>/<size>/<mode>/<map>/<follow>
                             (<map>: level id for Specific map, else "-";
                              <follow>: 1 = keeps hunting across maps, else 0)
  target -> sender  OFFER    1/<request id>/<contract id>/<price>/<breakdown>/<base>
                             (<breakdown>: the 9 multipliers, "9.00,1.10,...";
                              <base>: the target's base price in RU)
  target -> sender  NO       1/<request id or contract id>
  sender -> target  CONFIRM  1/<contract id>/<price>
  target -> sender  ACCEPTED 1/<contract id>/<price>
  sender -> target  CANCEL   1/<contract id>        (sender couldn't pay)
  target -> sender  STATUS   1/<contract id>/<spawned|wiped|despawned>
  target -> sender  REFUND   1/<contract id>/<price>

Zero trust both ways: the TARGET's app prices every contract from its own
game's info and decides everything; the sender only pays (once per contract
id it confirmed, after ACCEPTED) and only takes back a refund it is owed.
Blocked nicks, words and addresses never get here (incoming router).

The in-game Place Bounty dialog talks to this app with game lines:

  app -> game  Bounty/Dialog/<nick>/<map id,map id,...>   (/bounty <nick>)
  game -> app  Bounty/Ask/<ask>/<nick>/<faction>/<tier>/<size>/<mode>/<map>/<follow>
  game -> app  Bounty/Pay/<ask>        game -> app  Bounty/Close/<ask>
  app -> game  Bounty/Offer/<ask>/<price>/<breakdown>/<base>
  app -> game  Bounty/Refused/<ask>
  app -> game  Bounty/Accepted/<ask>/<price>

<ask> numbers the dialog's requests, so a late answer to an older one is
ignored by the game.
"""

import asyncio
import logging
import random
import re
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from enum import StrEnum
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
from pysaic.enums import IrcEvents, LocationEnum
from pysaic.settings import DEBUG, PROJECT_PATH
from pysaic.state import State
from pysaic.use_cases.bounty import FACTION_ALIASES, FACTION_NAMES, TIERS
from pysaic.use_cases.bounty_pricing import (
    MAX_SIZE,
    PRICE_CAP,
    LocationMode,
    with_base_price,
)
from pysaic.use_cases.bounty_rules import (
    ContractFacts,
    Profile,
    ProfileSettings,
    active_name,
    allowing_entry,
    blocking_entry,
    decide,
    learn_address,
    load_profiles,
    map_rules_for_game,
    save_profiles,
)
from pysaic.use_cases.bounty_state import (
    CONTRACT_ID_PATTERN,
    BountyContract,
    BountyContractStore,
    ContractStatus,
    price_for_target,
)

logger = logging.getLogger(__name__)

CTCP_NAME = "SAICBOUNTY"
PROTOCOL_VERSION = "1"
MAX_CTCP_LENGTH = 200
QUOTE_SECONDS = 60
# a sender may ask this often (per user id); faster requests are dropped
QUOTE_MIN_GAP_SECONDS = 3
# open offers kept at once (an offer is not a contract)
MAX_QUOTES = 20
# the next map isn't known yet: priced as an ordinary (wild) map
NEXT_MAP_PRICE_ID = ""
NO_MAP = "-"
MAP_ID_PATTERN = re.compile(r"^[a-z0-9_]{1,40}$")
# the game keeps at most this many contracts (pysaic_bounty MAX_CONTRACTS)
GAME_MAX_CONTRACTS = 8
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
    "[size 1-20] [current|next|map:<map>] [follow], then /bounty confirm "
    "or /bounty cancel"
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


@dataclass
class PaidContract:
    """A contract I paid for; a refund is taken only once."""

    target: str
    price: int
    finished: bool = False


@dataclass
class BountyBook:
    store_path: object = None
    quotes: dict[str, Quote] = field(default_factory=dict)
    last_quote_request: dict[str, float] = field(default_factory=dict)
    sent: Optional[SentRequest] = None
    paid: dict[str, PaidContract] = field(default_factory=dict)
    _store: Optional[BountyContractStore] = None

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


# ---------------------------------------------------------------------------
# sending
# ---------------------------------------------------------------------------


def _content(action: Action, *parts: object) -> str:
    return f"{CTCP_NAME}.{action} {PROTOCOL_VERSION}/" + "/".join(
        str(part) for part in parts
    )


def _send(state: State, target: str, action: Action, *parts: object):
    content = _content(action, *parts)
    if target.lower() == state.nick.lower():
        # self-test: both sides are this app
        logger.info("Bounty CTCP to myself: %s", content)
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
            where = "waiting on their next map"
        case LocationMode.specific_map:
            where = f"waiting for them in {_map_name(map_id)}"
        case _:
            where = "on their current map"
    return f"{where}, then following them across maps" if follow else where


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


# ---------------------------------------------------------------------------
# /bounty (sender)
# ---------------------------------------------------------------------------


@inject.autoparams()
def handle_bounty_command(
    params: Optional[str], state: State, config: Config
) -> None:
    words = (params or "").split()
    if not words:
        _info(USAGE)
        return
    match words[0].lower():
        case "confirm" if len(words) == 1:
            _confirm(state)
        case "cancel" if len(words) == 1:
            _drop_request(state)
        case _ if len(words) == 1:
            _open_dialog(words[0], state, config)
        case _:
            _request_quote(words, state, config)


def _drop_request(state: State) -> bool:
    """Forget my request, unless it was paid for and waits for ACCEPTED."""
    bounty_book = book(state)
    if bounty_book.sent is not None and bounty_book.sent.confirmed:
        _info("Already confirmed, waiting for the answer.")
        return False
    bounty_book.sent = None
    _info("Bounty dropped.")
    return True


def _resolve_target(target: str, state: State, config: Config):
    """The nick to send a bounty to, or None (and why, in the chat)."""
    target = target.lstrip("@")
    if not state.is_game_running:
        _info("You need to be in game to place a bounty.")
        return None
    if target.lower() == state.nick.lower():
        if self_test_allowed(config):
            return state.nick
        _info("You can't place a bounty on yourself.")
        return None
    user = state.chat_users.get(target)
    if user is None or not user.in_game or not NICK_PATTERN.match(user.name):
        _info(f"{target} is not in game.")
        return None
    return user.name


def dialog_maps() -> str:
    """Maps the dialog offers for Specific map: every known map (the
    target's rules decide, Rostok included)."""
    return ",".join(
        location.name
        for location in LocationEnum
        if known_map_id(location.name)
    )


def _open_dialog(target: str, state: State, config: Config):
    target = _resolve_target(target, state, config)
    if target is None:
        return
    line = f"Bounty/Dialog/{target}/{dialog_maps()}"
    if game_controller.send_bounty_line_to_game(line) is False:
        _info("You need to be in game to place a bounty.")


def _parse_mode(word: str):
    """current|next|map:<map> -> (mode, map id) or None."""
    lowered = word.lower()
    if lowered.startswith("map:"):
        map_id = resolve_map(word[4:])
        return (LocationMode.specific_map, map_id) if map_id else None
    try:
        mode = LocationMode(lowered)
    except ValueError:
        return None
    if mode == LocationMode.specific_map:
        return None
    return mode, NO_MAP


def _request_quote(
    words: list[str],
    state: State,
    config: Config,
    dialog_ask: Optional[str] = None,
):
    if not 3 <= len(words) <= 6:
        _info(USAGE)
        return
    target, faction_word, tier = words[0], words[1], words[2]
    faction = FACTION_ALIASES.get(faction_word.lower())
    if faction is None:
        _info(f"Unknown faction: {faction_word}")
        return
    if tier.lower() not in TIERS:
        _info(f"Unknown squad tier: {tier}")
        return
    size = 4
    mode, map_id = LocationMode.current_map, NO_MAP
    follow = False
    for word in words[3:]:
        if word.lower() == "follow":
            follow = True
            continue
        if word.isdigit():
            if not 1 <= int(word) <= MAX_SIZE:
                _info(f"Squad size must be 1-{MAX_SIZE}")
                return
            size = int(word)
            continue
        parsed = _parse_mode(word)
        if parsed is None:
            _info(
                f"Unknown where: {word}. Use current, next or map:<map>, "
                "and follow if they should chase across maps."
            )
            return
        mode, map_id = parsed
    target = _resolve_target(target, state, config)
    if target is None:
        return
    bounty_book = book(state)
    if bounty_book.sent is not None and bounty_book.sent.confirmed:
        _info("Already confirmed, waiting for the answer.")
        return
    request = SentRequest(
        request_id=uuid.uuid4().hex[:12],
        target=target,
        faction=faction,
        tier=tier.lower(),
        size=size,
        sent_at=time.time(),
        mode=mode,
        map_id=map_id,
        follow=follow,
        dialog_ask=dialog_ask,
    )
    bounty_book.sent = request
    if dialog_ask is None:
        _info(f"Asking {target} for a price...")
    _send(
        state,
        target,
        Action.quote,
        request.request_id,
        faction,
        request.tier,
        size,
        mode,
        map_id,
        int(follow),
    )


def _confirm(state: State):
    request = book(state).sent
    now = time.time()
    if request is None or request.contract_id is None:
        _info("No bounty price to confirm. Use /bounty <nick> ... first.")
        return
    if request.confirmed:
        _info("Already confirmed, waiting for the answer.")
        return
    if now - (request.offered_at or 0) > QUOTE_SECONDS:
        book(state).sent = None
        _info("That price expired. Ask again with /bounty.")
        return
    if not state.is_game_running:
        _info("You need to be in game to pay a bounty.")
        return
    if not state.money_enough(request.price):
        _info(f"You don't have {request.price:,} RU.")
        return
    request.confirmed = True
    _send(
        state,
        request.target,
        Action.confirm,
        request.contract_id,
        request.price,
    )


# ---------------------------------------------------------------------------
# the in-game Place Bounty dialog
# ---------------------------------------------------------------------------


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


@inject.autoparams()
def handle_dialog_line(rest: str, state: State, config: Config) -> None:
    """Ask/Pay/Close from my game's Place Bounty dialog."""
    action, _, tail = rest.partition("/")
    fields_ = tail.split("/")
    ask = fields_[0]
    if not ASK_PATTERN.match(ask):
        logger.warning("Bad bounty dialog line: %r", rest)
        return
    request = book(state).sent
    match action:
        case "Ask" if len(fields_) == 8:
            _dialog_ask(fields_, state, config)
        case "Pay" if len(fields_) == 1:
            if request is None or request.dialog_ask != ask:
                _dialog_refused(ask)
                return
            _confirm(state)
            request = book(state).sent
            if request is None or not request.confirmed:
                _dialog_refused(ask)
        case "Close" if len(fields_) == 1:
            if request is not None and request.dialog_ask == ask:
                if not request.confirmed:
                    book(state).sent = None
        case _:
            logger.warning("Bad bounty dialog line: %r", rest)


def _dialog_ask(fields_: list[str], state: State, config: Config):
    ask, nick, faction, tier, size, mode, map_id, follow = fields_
    words = [nick, faction, tier, size]
    match mode:
        case LocationMode.specific_map:
            words.append(f"map:{map_id}")
        case LocationMode.current_map | LocationMode.next_map:
            words.append(str(mode))
        case _:
            _dialog_refused(ask)
            return
    if follow == "1":
        words.append("follow")
    elif follow != "0":
        _dialog_refused(ask)
        return
    _request_quote(words, state, config, dialog_ask=ask)
    request = book(state).sent
    if request is None or request.dialog_ask != ask:
        _dialog_refused(ask)


# ---------------------------------------------------------------------------
# incoming CTCPs
# ---------------------------------------------------------------------------


@inject.autoparams()
def handle_incoming_ctcp(
    author: IrcUser, content: str, state: State, config: Config
) -> None:
    if len(content) > MAX_CTCP_LENGTH:
        logger.warning("Bounty CTCP too long from %s", author.nick)
        return
    verb, _, rest = content.partition(" ")
    try:
        action = Action(verb.partition(".")[2])
    except ValueError:
        logger.warning("Unknown bounty CTCP from %s: %r", author.nick, verb)
        return
    version, _, payload = rest.partition("/")
    if version != PROTOCOL_VERSION:
        logger.warning("Bounty version %r from %s", version, author.nick)
        return
    fields_ = payload.split("/")
    logger.info("Bounty %s from %s: %s", action, author.nick, fields_)
    match action:
        case Action.quote:
            _target_quote(author, fields_, state, config)
        case Action.confirm:
            _target_confirm(author, fields_, state, config)
        case Action.cancel:
            _target_cancel(author, fields_, state, config)
        case Action.offer:
            _sender_offer(author, fields_, state)
        case Action.no:
            _sender_refused(author, fields_, state)
        case Action.accepted:
            _sender_accepted(author, fields_, state)
        case Action.status:
            _sender_status(author, fields_, state)
        case Action.refund:
            _sender_refund(author, fields_, state)


# ---------------------------------------------------------------------------
# target side
# ---------------------------------------------------------------------------


def _is_myself(author: IrcUser, state: State) -> bool:
    return author.nick.lower() == state.nick.lower()


def _bounties_on(config: Config, author: IrcUser, state: State) -> bool:
    if _is_myself(author, state):
        return self_test_allowed(config)
    return bool(config.bounty_enabled)


def max_contracts(settings: ProfileSettings) -> int:
    """Open contracts I take at once; the game holds at most 8."""
    return min(settings.max_contracts, GAME_MAX_CONTRACTS)


def last_squad_ended(store: BountyContractStore) -> float:
    """When the last squad was wiped out or gone (0 if never)."""
    return max(
        (
            contract.updated_at
            for contract in store.all_contracts()
            if contract.status == ContractStatus.finished
        ),
        default=0.0,
    )


def cooldown_until(
    store: BountyContractStore, settings: ProfileSettings
) -> float:
    """Cooldown starts when a contract ends (squad wiped out or gone); the
    rule that would accept the new squad says how long it is."""
    ended = last_squad_ended(store)
    if not ended:
        return 0.0
    return ended + settings.cooldown_minutes * 60


def next_squad_due(
    store: BountyContractStore, contract: BountyContract, now: float
) -> bool:
    """One after another: nothing out there, and the contract's gap after
    the last squad has passed (0 seconds = right away)."""
    if any(
        other.status == ContractStatus.active
        for other in store.open_contracts()
    ):
        return False
    return now >= last_squad_ended(store) + contract.next_squad_seconds


def _can_take(
    store: BountyContractStore,
    settings: ProfileSettings,
    now: float,
    self_test: bool = False,
) -> bool:
    # the only limit is how many contracts I hold, whoever sent them:
    # nicks, saves and users can be changed, so nothing counts per sender
    if not self_test and now < cooldown_until(store, settings):
        return False
    return len(list(store.open_contracts())) < max_contracts(settings)


def _profile_for(author: IrcUser, config: Config) -> Optional[Profile]:
    """The profile in use, or None when the asker is blocked in it (by
    nick, IRC user or host) or not on its "Who can attack" list. A
    blocked nick's address is remembered, so a new nick doesn't help."""
    profiles = load_profiles(config)
    name = active_name(config, profiles)
    profile = profiles[name]
    who = (author.nick, author.user or "", author.host or "")
    blocked = blocking_entry(profile, *who)
    allowed = None
    if blocked is None and profile.allowed:
        allowed = allowing_entry(profile, *who)
    learned = (
        learn_address(profile, blocked, *who[1:])
        if blocked is not None
        else allowed is not None
        and learn_address(profile, allowed, *who[1:], allowed=True)
    )
    if learned:
        save_profiles(config, profiles, name)
        save = getattr(config, "save_config", None)
        if callable(save):
            save()
    if blocked is not None:
        logger.info(
            "Bounty from %s refused: blocked (%s)", author.nick, blocked
        )
        return None
    if profile.allowed and allowed is None:
        logger.info("Bounty from %s refused: not on the list", author.nick)
        return None
    return profile


def _price_quote(fields_: list[str], state: State):
    """QUOTE fields -> (request id, priced values) or None."""
    if len(fields_) != 7:
        return None
    request_id, faction, tier, size_text, mode_text, map_text = fields_[:6]
    if fields_[6] not in ("0", "1"):
        return None
    follow = fields_[6] == "1"
    if not REQUEST_ID_PATTERN.match(request_id):
        return None
    if not size_text.isdigit() or len(size_text) > 2:
        return None
    try:
        mode = LocationMode(mode_text)
    except ValueError:
        return None
    player = state.player
    if mode == LocationMode.specific_map:
        if not known_map_id(map_text):
            return None
        map_id = price_map = map_text
    elif map_text != NO_MAP:
        return None
    else:
        map_id = price_map = player.location.name
        if mode == LocationMode.next_map:
            price_map = NEXT_MAP_PRICE_ID
    price = price_for_target(
        state.bounty_info,
        rank=player.rank,
        reputation=player.reputation,
        map_id=price_map,
        faction=faction,
        tier=tier,
        size=int(size_text),
        mode=mode,
        follow=follow,
    )
    if price is None:
        return None
    facts = ContractFacts(
        map_id=None if mode == LocationMode.next_map else map_id,
        squad=tier,
        faction=faction,
        size=int(size_text),
        follow=follow,
        my_rank=player.rank,
        my_reputation=player.reputation,
    )
    return (
        request_id,
        faction,
        tier,
        int(size_text),
        mode,
        map_id,
        follow,
        price,
        facts,
    )


def _target_quote(
    author: IrcUser, fields_: list[str], state: State, config: Config
):
    bounty_book = book(state)
    now = time.time()
    user = sender_id(author)
    # a flood of requests is dropped without an answer
    if now - bounty_book.last_quote_request.get(user, 0) < (
        QUOTE_MIN_GAP_SECONDS
    ):
        logger.info("Bounty quote flood from %s dropped", author.nick)
        return
    bounty_book.last_quote_request[user] = now
    request_id = fields_[0] if fields_ else ""
    if not REQUEST_ID_PATTERN.match(request_id):
        return
    priced = _price_quote(fields_, state)
    if (
        priced is None
        or not _bounties_on(config, author, state)
        or not state.is_game_running
    ):
        _send(state, author.nick, Action.no, request_id)
        return
    _, faction, tier, size, mode, map_id, follow, price, facts = priced
    profile = _profile_for(author, config)
    settings = None if profile is None else decide(profile, facts)
    if settings is None or not _can_take(
        bounty_book.store, settings, now, _is_myself(author, state)
    ):
        _send(state, author.nick, Action.no, request_id)
        return
    price = with_base_price(price.breakdown, settings.base_price)
    # a new request replaces the asker's old offer; old offers expire
    for contract_id, quote in list(bounty_book.quotes.items()):
        if quote.sender_user == user or quote.expires_at <= now:
            del bounty_book.quotes[contract_id]
    while len(bounty_book.quotes) >= MAX_QUOTES:
        del bounty_book.quotes[next(iter(bounty_book.quotes))]
    quote = Quote(
        contract_id=uuid.uuid4().hex[:12],
        sender_nick=author.nick,
        sender_user=user,
        faction=faction,
        tier=tier,
        size=size,
        mode=mode,
        map_id=map_id,
        follow=follow,
        price=price.total,
        facts=facts,
        info_received_at=state.bounty_info.received_at,
        expires_at=now + QUOTE_SECONDS,
    )
    bounty_book.quotes[quote.contract_id] = quote
    _send(
        state,
        author.nick,
        Action.offer,
        request_id,
        quote.contract_id,
        quote.price,
        ",".join(f"{value:.2f}" for _, value in price.breakdown),
        settings.base_price,
    )


def _target_confirm(
    author: IrcUser, fields_: list[str], state: State, config: Config
):
    if len(fields_) != 2:
        return
    contract_id, price_text = fields_
    bounty_book = book(state)
    quote = bounty_book.quotes.pop(contract_id, None)  # single use
    now = time.time()
    user = sender_id(author)
    if quote is None:
        return
    info = state.bounty_info
    if (
        quote.sender_user != user
        or quote.sender_nick.lower() != author.nick.lower()
        or price_text != str(quote.price)
        or quote.expires_at <= now
        or info is None
        or info.received_at != quote.info_received_at
        or not _bounties_on(config, author, state)
    ):
        _send(state, author.nick, Action.no, contract_id)
        return
    profile = _profile_for(author, config)
    settings = None if profile is None else decide(profile, quote.facts)
    if settings is None or not _can_take(
        bounty_book.store, settings, now, _is_myself(author, state)
    ):
        _send(state, author.nick, Action.no, contract_id)
        return
    contract = BountyContract(
        contract_id=quote.contract_id,
        sender_nick=author.nick,
        sender_user=user,
        faction=quote.faction,
        tier=quote.tier,
        size=quote.size,
        mode=quote.mode,
        map_id=quote.map_id,
        follow=quote.follow,
        price=quote.price,
        # locked now: later rule or profile changes don't touch it
        map_rules=map_rules_for_game(profile, quote.facts),
        max_contracts=max_contracts(settings),
        all_at_once=settings.all_at_once,
        next_squad_seconds=settings.next_squad_seconds,
        ttl_minutes=settings.ttl_minutes,
        wave_size=settings.wave_size,
    )
    if not bounty_book.store.add(contract):
        _send(state, author.nick, Action.no, contract_id)
        return
    _send(state, author.nick, Action.accepted, contract_id, quote.price)
    dispatch_queued(state, config)


def _target_cancel(
    author: IrcUser, fields_: list[str], state: State, config: Config
):
    """The sender couldn't pay: drop it if the squad isn't out yet."""
    if len(fields_) != 1:
        return
    store = book(state).store
    contract = store.get(fields_[0])
    if (
        contract is None
        or contract.sender_user != sender_id(author)
        or contract.status != ContractStatus.accepted
    ):
        return
    store.set_status(contract.contract_id, ContractStatus.cancelled)
    logger.info("Bounty %s cancelled by its sender", contract.contract_id)


@inject.autoparams()
def dispatch_queued(state: State, config: Config) -> None:
    """Sends accepted contracts to the game (retried while it's away)."""
    store = book(state).store
    now = time.time()
    # each contract keeps how its rule wanted it: with the others at once,
    # or one after another (nothing else out, then a gap)
    waiting = sorted(
        (
            contract
            for contract in store.open_contracts()
            if contract.status == ContractStatus.accepted
        ),
        key=lambda contract: contract.created_at,
    )
    for contract in waiting:
        one_by_one = not contract.all_at_once
        if one_by_one and not next_squad_due(store, contract, now):
            continue
        limit = 1 if one_by_one else contract.max_contracts
        age = int(min(max(now - contract.created_at, 0), MAX_AGE_SECONDS))
        line = (
            f"Bounty/Spawn/{contract.contract_id}/{contract.faction}/"
            f"{contract.tier}/{contract.size}/{contract.mode}/"
            f"{contract.map_id}/{age}/{limit}/"
            f"{int(contract.follow)}/{contract.map_rules}/"
            f"{contract.wave_size}"
        )
        if game_controller.send_bounty_line_to_game(line) is False:
            return
        store.set_status(contract.contract_id, ContractStatus.active)


def _cancel_with_refund(state: State, contract: BountyContract):
    store = book(state).store
    store.set_status(
        contract.contract_id, ContractStatus.cancelled, refund_due=True
    )
    send_due_refunds(state)


def send_due_refunds(state: State):
    """Refunds go out when the sender is online; retried until then."""
    store = book(state).store
    for contract in store.refunds_due():
        online = contract.sender_nick.lower() == state.nick.lower() or (
            contract.sender_nick in state.chat_users
        )
        if not online:
            continue
        store.clear_refund(contract.contract_id)
        _send(
            state,
            contract.sender_nick,
            Action.refund,
            contract.contract_id,
            contract.price,
        )


@inject.autoparams()
def handle_game_status(rest: str, state: State, config: Config) -> None:
    """Bounty/<rest> from my game, for contracts on me."""
    action, _, tail = rest.partition("/")
    contract_id = tail.partition("/")[0]
    store = book(state).store
    contract = store.get(contract_id)
    if contract is None:
        return
    if not contract.is_open:
        if action in ("Spawned", "Alive", "Moved"):
            # refunded or over while the game was away: call it off there
            game_controller.send_bounty_line_to_game(
                f"Bounty/Cancel/{contract_id}"
            )
        return
    match action:
        case "Spawned":
            first_spawn = not contract.spawned
            store.mark_spawned(contract_id)
            if first_spawn and (
                line := flavour_line(
                    contract.faction, state.nick, state.player.location.name
                )
            ):
                _info(line)
            if tail.split("/")[1:2] == ["1"]:  # first wave only
                _send(
                    state,
                    contract.sender_nick,
                    Action.status,
                    contract_id,
                    "spawned",
                )
        case "Wiped" | "Despawned":
            store.set_status(contract_id, ContractStatus.finished)
            if action == "Wiped":
                _pay_bounty_reward(state, contract)
            _send(
                state,
                contract.sender_nick,
                Action.status,
                contract_id,
                action.lower(),
            )
            dispatch_queued(state, config)
        case "Failed":
            _cancel_with_refund(state, contract)
            dispatch_queued(state, config)


def _pay_bounty_reward(state: State, contract: BountyContract):
    """Wiping out a squad earns its price; the sender paid it at accept."""
    game_controller.add_money_to_user(
        contract.sender_nick,
        str(state.player.reputation),
        str(state.player.rank),
        str(contract.price),
    )
    _info(
        f"You wiped out the squad {contract.sender_nick} sent: "
        f"{contract.price:,} RU bounty is yours."
    )


@inject.autoparams()
def expire_contracts(state: State, config: Config) -> None:
    """Paid contracts that never spawned within the TTL are refunded. The
    time starts again whenever a squad ends, so a contract waiting its
    turn in the queue isn't refunded while the squads before it hunt."""
    now = time.time()
    store = book(state).store
    ended = last_squad_ended(store)
    for contract in list(store.open_contracts()):
        if contract.follow:
            continue  # Follow never expires
        if now - max(contract.created_at, ended) <= (
            contract.ttl_minutes * 60
        ):
            continue
        if contract.status == ContractStatus.accepted:
            _cancel_with_refund(state, contract)
        elif not contract.spawned:
            # still waiting in the game (Next/Specific map, no spawn point)
            game_controller.send_bounty_line_to_game(
                f"Bounty/Cancel/{contract.contract_id}"
            )
            _cancel_with_refund(state, contract)
    bounty_book = book(state)
    for contract_id, quote in list(bounty_book.quotes.items()):
        if quote.expires_at <= now:
            del bounty_book.quotes[contract_id]


SWEEP_SECONDS = 15


async def bounty_sweep_task():
    """TTL refunds, refunds waiting for their sender, queued contracts."""
    while True:
        await asyncio.sleep(SWEEP_SECONDS)
        try:
            state = inject.instance(State)
            expire_contracts()
            send_due_refunds(state)
            dispatch_queued()
        except Exception:
            logger.exception("Bounty sweep failed")


# ---------------------------------------------------------------------------
# sender side
# ---------------------------------------------------------------------------


def _from_target(author: IrcUser, request: Optional[SentRequest]) -> bool:
    return (
        request is not None and author.nick.lower() == request.target.lower()
    )


def _sender_offer(author: IrcUser, fields_: list[str], state: State):
    request = book(state).sent
    if len(fields_) != 5 or not _from_target(author, request):
        return
    request_id, contract_id, price_text, breakdown, base_text = fields_
    if (
        request_id != request.request_id
        or request.contract_id is not None
        or not CONTRACT_ID_PATTERN.match(contract_id)
        or not price_text.isdigit()
        or not 0 < int(price_text) <= PRICE_CAP
        or not BREAKDOWN_PATTERN.match(breakdown)
        or not base_text.isdigit()
        or not 0 < int(base_text) <= PRICE_CAP
        or time.time() - request.sent_at > QUOTE_SECONDS
    ):
        return
    request.contract_id = contract_id
    request.price = int(price_text)
    request.breakdown = breakdown
    request.offered_at = time.time()
    if _to_dialog(
        request,
        "Offer",
        request.dialog_ask,
        request.price,
        breakdown,
        int(base_text),
    ):
        return
    _info(
        f"Bounty on {request.target}: {request.size} "
        f"{_faction_name(request.faction)} ({request.tier}), "
        f"{_mode_text(request.mode, request.map_id, request.follow)}, for "
        f"{request.price:,} RU. Type /bounty confirm within "
        f"{QUOTE_SECONDS} s, or /bounty cancel."
    )


def _sender_refused(author: IrcUser, fields_: list[str], state: State):
    bounty_book = book(state)
    request = bounty_book.sent
    if len(fields_) != 1 or not _from_target(author, request):
        return
    if fields_[0] not in (request.request_id, request.contract_id):
        return
    bounty_book.sent = None
    if not _to_dialog(request, "Refused", request.dialog_ask):
        _info(random.choice(REFUSALS))


def _sender_accepted(author: IrcUser, fields_: list[str], state: State):
    bounty_book = book(state)
    request = bounty_book.sent
    if len(fields_) != 2 or not _from_target(author, request):
        return
    contract_id, price_text = fields_
    if (
        not request.confirmed
        or contract_id != request.contract_id
        or price_text != str(request.price)
        or contract_id in bounty_book.paid
    ):
        return
    bounty_book.sent = None
    paid = game_controller.remove_money_from_player(
        state.player, request.target, str(request.price)
    )
    if paid is False:
        _send(state, request.target, Action.cancel, contract_id)
        _info("Bounty cancelled: your game wasn't running to pay it.")
        return
    bounty_book.paid[contract_id] = PaidContract(
        target=request.target, price=request.price
    )
    _to_dialog(request, "Accepted", request.dialog_ask, request.price)
    _info(f"Contract on {request.target} accepted, {request.price:,} RU paid.")
    if line := flavour_line(request.faction, request.target, request.map_id):
        _info(line)


STATUS_TEXT = {
    "spawned": "the squad found them",
    "wiped": "the squad was wiped out",
    "despawned": "the squad gave up",
}


def _sender_status(author: IrcUser, fields_: list[str], state: State):
    paid = book(state).paid.get(fields_[0]) if len(fields_) == 2 else None
    text = STATUS_TEXT.get(fields_[-1])
    if (
        paid is None
        or text is None
        or paid.finished
        or author.nick.lower() != paid.target.lower()
    ):
        return
    if fields_[1] != "spawned":
        paid.finished = True
    _info(f"Your bounty on {paid.target}: {text}.")


def _sender_refund(author: IrcUser, fields_: list[str], state: State):
    paid = book(state).paid.get(fields_[0]) if len(fields_) == 2 else None
    if (
        paid is None
        or paid.finished
        or author.nick.lower() != paid.target.lower()
        or fields_[1] != str(paid.price)
    ):
        return
    paid.finished = True
    game_controller.add_money_to_user(
        paid.target,
        str(state.player.reputation),
        str(state.player.rank),
        str(paid.price),
    )
    _info(
        f"Your bounty on {paid.target} was called off, "
        f"{paid.price:,} RU refunded."
    )

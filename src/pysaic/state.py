import asyncio
import logging
import threading
from abc import ABC, abstractmethod
from collections import UserList, deque
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from random import choice, choices
from typing import Dict, List, NamedTuple, Optional, Self

from pysaic.config import Config
from pysaic.constants import PYSAIC_ICON_PLAYER
from pysaic.entities import ChatUser, ChatUsers, TravelInfo
from pysaic.enums import (
    AvatarEnum,
    DisconnectOnNetworkDestructionSetting,
    HistoryMessageEnum,
    LocationEnum,
    NetworkDestroyReasonEnum,
    RankEnum,
    ReputationEnum,
    SAICStateEnum,
)
from pysaic.history.service import ChatHistory
from pysaic.settings import MAX_MESSAGE_LOG_LENGTH
from pysaic.use_cases.avatar import calculate_icon_based_on_faction_and_name
from pysaic.use_cases.bounty_state import BountyInfo
from pysaic.use_cases.game_client import PySAICTransportProxy

logger = logging.getLogger(__name__)


class HistoryEntry(NamedTuple):
    """One chat line kept so it can be shown again in the game."""

    time: str  # "HH:MM" shown in the game
    message_type: HistoryMessageEnum
    source: ChatUser
    me: ChatUser
    content: str
    # when the app got it; compared with State.game_away_since to find
    # messages the game never showed
    received_at: datetime


class TradeStatus(StrEnum):
    IDLE = "IDLE"
    WAITING_HANDSHAKE = "WAITING_HANDSHAKE"
    ACTIVE = "ACTIVE"
    LOCKED = "LOCKED"
    ACCEPTED = "ACCEPTED"
    COMMITTING = "COMMITTING"


@dataclass
class TradeItem:
    ref_id: str
    item_id: str
    amount: int = 1
    amount_type: str = "single"
    condition: float = 1.0
    parts: Dict[str, float] = field(default_factory=dict)
    upgrades: List[str] = field(default_factory=list)
    attachments: Dict[str, str] = field(default_factory=dict)
    game_id: Optional[str] = None


@dataclass
class TradeSession:
    session_id: str
    partner_nick: str
    is_initiator: bool
    status: TradeStatus
    created_at: datetime
    my_items: Dict[str, TradeItem] = field(default_factory=dict)
    partner_items: Dict[str, TradeItem] = field(default_factory=dict)
    partial_partner_items: Dict[str, TradeItem] = field(default_factory=dict)
    # ref_ids of partner's complex items whose parts/upgrades/attachments
    # our game is currently verifying (after ITEMDONE, before showing them)
    awaiting_detail_check: set[str] = field(default_factory=set)
    # ref_ids of my items sent in CHECK whose CHECK_RESP hasn't arrived yet
    # (the partner doesn't see them yet, so they're not part of the deal)
    awaiting_partner_check: set[str] = field(default_factory=set)
    # sections the partner's game confirmed (CHECK_RESP 1) for my items; an
    # item made only of known sections is sent without another CHECK
    partner_known_sections: set[str] = field(default_factory=set)
    # (item section, attachment sections) the partner's game refused
    partner_refused_items: set[tuple[str, ...]] = field(default_factory=set)
    # sections our own game confirmed for the partner's items
    my_game_known_sections: set[str] = field(default_factory=set)
    # sections our game is checking right now, by the partner's ref_id
    sections_in_game_check: Dict[str, list[str]] = field(default_factory=dict)
    # AMOUNT lines still waiting in the send queue (ref_id -> OutgoingCTCP);
    # a newer count rewrites the waiting line instead of queueing another
    queued_amount_updates: dict = field(default_factory=dict)
    # last message/action in this trade; idle trades get cancelled
    last_activity: datetime = field(default_factory=datetime.now)
    my_locked: bool = False
    partner_locked: bool = False
    my_accepted: bool = False
    partner_accepted: bool = False
    my_finalized: bool = False
    partner_finalized: bool = False


@dataclass()
class Player(ChatUser):
    money: int = 0
    config: Optional[Config] = None
    logger: logging.Logger = logger.getChild("player")

    def reset(self):
        self.location = LocationEnum.unknown
        self.region = ""
        self.in_game = False
        self.rank = RankEnum.unknown
        self.reputation = ReputationEnum.unknown
        self.money = 0
        self.last_ask_update = None
        self.afk = False
        self.state = SAICStateEnum.ok

    def create_chat_user(self) -> ChatUser:
        return ChatUser(
            name=self.name,
            faction=self.faction,
            location=self.location,
            region=self.region,
            in_game=self.in_game,
            rank=self.rank,
            reputation=self.reputation,
            irc_mode=self.irc_mode,
            avatar=self.get_avatar(myself=True),
            state=self.state,
        )

    def get_avatar(self, myself: bool = False) -> str:
        if myself is True:
            return self.config.current_avatar

        return (
            calculate_icon_based_on_faction_and_name(
                self.faction.value, self.name
            )
            if self.config.avatar == AvatarEnum.player
            # our own texture name means nothing in other players' games
            or self.config.current_avatar == PYSAIC_ICON_PLAYER
            else self.config.current_avatar
        )

    @classmethod
    def create_from_config(cls, config: Config) -> Self:
        return cls(
            name=config.nick,
            faction=config.current_faction,
            avatar=config.current_avatar,
            config=config,
        )


class NetworkDestructionStrategy(ABC):
    @abstractmethod
    def should_disconnect(self) -> bool: ...

    @abstractmethod
    def should_malform(self) -> bool: ...


class NeverNetworkDestructionStrategy(NetworkDestructionStrategy):
    def should_disconnect(self) -> bool:
        return False

    def should_malform(self) -> bool:
        return False


class AlwaysNetworkDestructionStrategy(NetworkDestructionStrategy):
    def should_disconnect(self) -> bool:
        return True

    def should_malform(self) -> bool:
        return False


class MalformOnlyNetworkDestructionStrategy(NetworkDestructionStrategy):
    def should_malform(self) -> bool:
        return True

    def should_disconnect(self) -> bool:
        return False


class RandomNetworkDestructionStrategy(NetworkDestructionStrategy):
    def __init__(self):
        super().__init__()
        self.setting_instance = choice(
            (
                NeverNetworkDestructionStrategy,
                AlwaysNetworkDestructionStrategy,
                MalformOnlyNetworkDestructionStrategy,
            )
        )()

    def should_disconnect(self) -> bool:
        return self.setting_instance.should_disconnect()

    def should_malform(self) -> bool:
        return self.setting_instance.should_malform()


class WeightsNetworkDestructionStrategy(RandomNetworkDestructionStrategy):
    STRATEGY_WEIGHTS = {
        NeverNetworkDestructionStrategy: 1,
        AlwaysNetworkDestructionStrategy: 10,
        MalformOnlyNetworkDestructionStrategy: 4,
    }

    def __init__(self):
        super().__init__()
        self.setting_instance = choices(
            population=list(self.STRATEGY_WEIGHTS.keys()),
            weights=list(self.STRATEGY_WEIGHTS.values()),
        )[0]()


NETWORK_DESTRUCTION_MAP = {
    DisconnectOnNetworkDestructionSetting.Always: AlwaysNetworkDestructionStrategy,
    DisconnectOnNetworkDestructionSetting.Never: NeverNetworkDestructionStrategy,
    DisconnectOnNetworkDestructionSetting.MalformSignalOnly: MalformOnlyNetworkDestructionStrategy,
    DisconnectOnNetworkDestructionSetting.Random: RandomNetworkDestructionStrategy,
    DisconnectOnNetworkDestructionSetting.Weights: WeightsNetworkDestructionStrategy,
}


class StateInventory(UserList):
    # Filled between InventoryStart and InventoryEnd lines from the game.
    # Everything runs on the asyncio loop thread, so no locking is needed.
    def append_item(self, item) -> None:
        self.data.append(item)


class State:
    @property
    def nick(self) -> str:
        return self.player.name

    @nick.setter
    def nick(self, value: str):
        self.logger.debug(
            'Changing nick from "%s" to "%s"', self.player.name, value
        )
        self.player.name = value

    @property
    def is_game_running(self) -> bool:
        return self._is_game_running

    @is_game_running.setter
    def is_game_running(self, value: bool):
        self.player.in_game = self._is_game_running = value
        if not value:
            self.network_destruction_reason = NetworkDestroyReasonEnum.none
            self.bounty_info = None

    @property
    def game_location(self) -> Optional[Path]:
        return self._game_location

    @game_location.setter
    def game_location(self, value: Optional[Path]):
        if isinstance(value, Path):
            self.crc_input_path = (
                value / "gamedata" / "configs" / "crc_input.txt"
            ).resolve()
        else:
            self.crc_input_path = None
        self._game_location = value

    @property
    def network_destruction_reason(self) -> NetworkDestroyReasonEnum:
        return self._network_destruction_reason

    @network_destruction_reason.setter
    def network_destruction_reason(self, value: NetworkDestroyReasonEnum):
        # raises ValueError for anything that isn't a valid reason,
        # instead of silently storing a stray string
        value = NetworkDestroyReasonEnum(value)
        self._network_destruction_reason = value
        # our own entry on the user list: nobody sends us our own SAICSTATE
        self.player.state = value.saic_state
        if self.nick in self.chat_users:
            self.chat_users[self.nick].state = value.saic_state
        if value.is_hazard:
            config_value = self.config.disconnect_when_emission
        elif value == NetworkDestroyReasonEnum.underground:
            config_value = self.config.disconnect_when_underground
        else:
            self.network_destruction_handler = None
            return

        self.network_destruction_handler = NETWORK_DESTRUCTION_MAP[
            config_value
        ]()

    @property
    def is_under_network_destruction(self) -> bool:
        return self._network_destruction_reason.is_active

    def __init__(self, config: Config):
        self.inventory = StateInventory()
        self.state_lock = threading.Lock()
        self.pending_updates: dict[str, int | str] = {}
        self.id: str = str(id(self))
        self.got_first_handshake: asyncio.Event = asyncio.Event()
        self.logger: logging.Logger = logger.getChild("instance").getChild(
            self.id
        )
        self.config: Config = config
        # local chat history; main() swaps in the real database
        self.history: ChatHistory = ChatHistory()
        self.got_server_welcome_message: asyncio.Event = asyncio.Event()
        # set when the app is closing; lets tasks that wait for the server
        # (e.g. the outgoing queue) stop even if we never got connected
        self.shutting_down: asyncio.Event = asyncio.Event()
        self._game_location: Optional[Path] = None
        self.crc_input_path: Optional[Path] = None
        self._is_game_running: bool = False
        self.is_author_authorized: asyncio.Event = asyncio.Event()
        self.is_in_channel: asyncio.Event = asyncio.Event()
        self.chat_users: ChatUsers = ChatUsers({})
        self.player: Player = Player.create_from_config(config)
        self.last_death: Optional[datetime] = None
        self.last_synced_hazard: Optional[datetime] = None
        self.last_messages: deque[HistoryEntry] = deque(
            maxlen=MAX_MESSAGE_LOG_LENGTH
        )
        # when the game stopped showing chat (AFK, lost connection, loading
        # a save or changing map); None while it's showing chat normally.
        # Messages received after this are shown as new on the next sync.
        self.game_away_since: Optional[datetime] = None
        # game connection that already got settings, history and users, so
        # repeated handshake answers on it don't send everything again
        self.synced_transport: Optional[object] = None
        self.player_update_task: Optional[asyncio.Future] = None
        self.player_changed_values_queue: asyncio.Queue = asyncio.Queue()
        self._network_destruction_reason: NetworkDestroyReasonEnum = (
            NetworkDestroyReasonEnum.none
        )
        self.network_destruction_handler: Optional[
            NetworkDestructionStrategy
        ] = None
        self.last_private_message_from: Optional[str] = None
        self.game_transport: Optional[PySAICTransportProxy] = None
        self.sent_achievements: set[str] = set()
        self.trade: Optional[TradeSession] = None
        self.pending_incoming_trades: Dict[str, tuple[str, datetime]] = {}
        self.pending_outgoing_trades: Dict[str, tuple[str, datetime]] = {}
        # when each nick was last told that its trade version differs
        self.trade_version_notices: Dict[str, datetime] = {}
        # items from a finished trade the game couldn't receive yet
        # (kwargs for add_item_to_inventory), retried when it reconnects
        self.pending_trade_deliveries: list[dict[str, str]] = []
        # nick -> money they sent me that the game couldn't take yet (AFK,
        # loading), given on the next sync
        self.pending_money: dict[str, int] = {}
        # travel message waiting for the region of the new map
        self.pending_travel: Optional[TravelInfo] = None
        # the game's bounty info; None (stale) until the game sends it after
        # a handshake, so nothing is priced from an old map or save
        self.bounty_info: Optional[BountyInfo] = None
        # quotes, my sent bounty and contracts (use_cases.bounty_protocol)
        self.bounty = None

    def clean_expired_trades(self):
        now = datetime.now()
        expired_in = [
            nick
            for nick, request in self.pending_incoming_trades.items()
            if request[1] <= now
        ]
        expired_out = [
            nick
            for nick, request in self.pending_outgoing_trades.items()
            if request[1] <= now
        ]
        if expired_in or expired_out:
            self.logger.info(
                "Pruned expired trades: incoming=%s, outgoing=%s",
                expired_in,
                expired_out,
            )
        self.pending_incoming_trades = {
            nick: request
            for nick, request in self.pending_incoming_trades.items()
            if request[1] > now
        }
        self.pending_outgoing_trades = {
            nick: request
            for nick, request in self.pending_outgoing_trades.items()
            if request[1] > now
        }

    def cancel_active_trade(self):
        self.trade = None

    def money_enough(self, amount) -> bool:
        return self.player.money >= amount

    def add_message(
        self, message_type: HistoryMessageEnum, user: ChatUser, message: str
    ):
        now = datetime.now()
        self.last_messages.append(
            HistoryEntry(
                now.strftime("%H:%M"),
                message_type,
                user.copy(),
                self.player.create_chat_user(),
                message,
                now,
            )
        )

    def mark_game_away(self, reason: str):
        """
        The game stopped showing chat. Keeps the earliest time, so a socket
        dropping after "Away" doesn't move the start of the gap.
        """
        if self.game_away_since is None:
            self.game_away_since = datetime.now()
            self.logger.info("Game is away (%s)", reason)
        self.synced_transport = None
        self.bounty_info = None

    def missed_messages_since_away(self) -> List[HistoryEntry]:
        if self.game_away_since is None:
            return []
        return [
            entry
            for entry in self.last_messages
            if entry.received_at >= self.game_away_since
        ]

    def set_not_in_channel(self):
        self.logger.info("Setting not in channel")
        self.is_in_channel.clear()
        self.chat_users.clear()

    def set_in_channel(self):
        self.logger.info("Setting in channel")
        self.chat_users.update_or_create(
            self.nick, self.config.current_faction
        )
        self.player.faction = self.config.current_faction
        self.chat_users.update_user_location(self.nick, self.player.location)
        self.is_in_channel.set()

    @property
    def should_malform_messages(self) -> bool:
        if not self.network_destruction_handler:
            return False
        return self.network_destruction_handler.should_malform()

    @property
    def fake_disconnect(self) -> bool:
        if not self.network_destruction_handler:
            return False
        return self.network_destruction_handler.should_disconnect()

    def get_player_state(self) -> SAICStateEnum:
        return self.network_destruction_reason.saic_state

    def close_socket(self):
        if self.game_transport:
            logger.info("Closing socket to save up resources")
            self.game_transport.close()

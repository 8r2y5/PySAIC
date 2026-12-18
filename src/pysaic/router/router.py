import logging
from datetime import datetime
from functools import wraps

from pysaic.config import Config, FactionSetting
from pysaic.controllers.game import (
    add_error_message_to_game,
    add_information_message_to_game,
    add_users_list_to_game,
    add_warning_message_to_game,
    ask_for_actor_status,
)
from pysaic.entities import (
    ChatUser,
    ChatUsers,
    ErrorEvent,
    IncomingEvent,
    IncomingQueue,
    InformationEvent,
    OutgoingCTCP,
    OutgoingQueue,
    WarningEvent,
)
from pysaic.enums import (
    AvatarEnum,
    FactionsEnum,
    HistoryMessageEnum,
    InformationType,
)
from pysaic.history.types import MessageType
from pysaic.router.utils import send_saic_avatar
from pysaic.state import State
from pysaic.ui.history.renderer import ChatLine
from pysaic.use_cases.avatar import calculate_icon_based_on_faction_and_name
from pysaic.use_cases.common import join_previous_channel
from pysaic.use_cases.ui.update_users import UpdateUsersUseCase
from pysaic.use_cases.ui.utils import normalize_content

logger = logging.getLogger(__name__)


def send_only_when_connected(method):
    @wraps(method)
    def _wrapper(self):
        if self.state.is_in_channel.is_set():
            method(self)
            return
        else:
            logger.debug(
                '"%s" was not sent, user is not in channel',
                method.__qualname__,
            )

    return _wrapper


class Router:
    def __init__(self, state: State, config, ui, event):
        self.state = state
        self.config = config
        self.ui = ui
        self.event = event

    @classmethod
    def handle(cls, state: State, config: Config, ui, event: IncomingEvent):
        cls(state, config, ui, event).route()

    @property
    def current_actor(self) -> FactionsEnum:
        return self.config.current_faction

    @current_actor.setter
    def current_actor(self, value):
        self.ui.current_actor = value

    @property
    def chat_users(self) -> ChatUsers[str, ChatUser]:
        return self.state.chat_users

    @property
    def outgoing_queue(self) -> OutgoingQueue:
        return self.ui.outgoing_queue

    @property
    def incoming_queue(self) -> IncomingQueue:
        return self.ui.incoming_queue

    @property
    def nick(self) -> str:
        return self.state.nick

    def _update_ui_user_list(self):
        UpdateUsersUseCase(self.state, self.ui).execute()

    def _add_information_text(self, text):
        event = InformationEvent(content=normalize_content(text))
        self._show_notice(event.created_at, event.content, "Information")

        add_information_message_to_game(event.content)
        self.state.add_message(
            HistoryMessageEnum.info,
            self.state.player.create_chat_user(),
            event.content,
        )

    def _add_warning_text(self, text):
        event = WarningEvent(content=normalize_content(text))
        self._show_notice(event.created_at, event.content, "Warning")
        add_warning_message_to_game(event.content)
        self.state.add_message(
            HistoryMessageEnum.warning,
            self.state.player.create_chat_user(),
            event.content,
        )

    def _add_error_text(self, text):
        event = ErrorEvent(content=normalize_content(text))
        self._show_notice(event.created_at, event.content, "Error")
        add_error_message_to_game(event.content)
        self.state.add_message(
            HistoryMessageEnum.error,
            self.state.player.create_chat_user(),
            event.content,
        )

    def _main_channel(self) -> str:
        return self.config.server.previous_channel

    def _show_notice(self, created_at: datetime, content: str, tag: str):
        """An app notice (information, warning or error) in the main chat."""
        self.ui.show_chat_lines(
            [
                ChatLine(
                    created_at=created_at,
                    content=content,
                    content_tags=[tag],
                    normalize=False,
                )
            ]
        )
        self.state.history.record(
            channel=self._main_channel(),
            msg_type=MessageType.system,
            content=content,
            created_at=created_at,
        )

    @send_only_when_connected
    def _send_amogus_message(self):
        logger.info('Sending "AMOGUS" message')
        try:
            user = self.chat_users[self.state.nick]
        except KeyError:
            logger.exception("User was missing in chat_users.")
            user = self._readd_user_to_chat_users()

        self.outgoing_queue.put_nowait(
            OutgoingCTCP(
                target=self.config.server.previous_channel,
                content=f"AMOGUS {user.name}/{user.faction}/{user.in_game}",
            )
        )

    def _readd_user_to_chat_users(self):
        user = self.state.player.create_chat_user()
        self.chat_users.add_user(self.state.nick, user)
        if (
            not self.state.is_in_channel.is_set()
            and self.state.is_game_running
            and self.state.fake_disconnect
        ):
            ask_for_actor_status()
            return user

        mlogger = logger.getChild("_readd_user_to_chat_users")
        mlogger.info("Joining previous channel")
        if not self.state.is_in_channel.is_set():
            if not self.state.fake_disconnect:
                join_previous_channel()
        return user

    def _add_information_event(self, event):
        logger.debug("Adding information event: %r", event)
        if isinstance(event.event, InformationEvent):
            if event.event.type == InformationType.debug:
                if self.config.show_less_information:
                    return
        match event.event:
            case ErrorEvent():
                tag, game_callback = "Error", add_error_message_to_game
            case WarningEvent():
                tag, game_callback = "Warning", add_warning_message_to_game
            case _:
                tag, game_callback = (
                    "Information",
                    add_information_message_to_game,
                )
        self._show_notice(
            getattr(event, "created_at", None) or datetime.now(),
            event.event.content,
            tag,
        )

        if event.target != "only_chat":
            game_callback(event.event.content)

    def _get_faction_color(self, author) -> str:
        if "NickServ" == author:
            return self.chat_users[self.state.nick].faction.name
        try:
            return str(self.chat_users[author].faction.name)
        except KeyError:
            return FactionsEnum.Anonymous.name

    @send_only_when_connected
    def _send_saicsync_message(self):
        # SAIC: 1/location/avatar/rank/reputation/away<1/0>
        # SAIC: 2/location/avatar/rank/reputation/away<1/0>/state<d>
        # SAIC: 3/location/avatar/rank/reputation/away<1/0>/state<d>/region
        logger.info('Sending "SAICSYNC" message')
        user = self.chat_users[self.state.nick]
        saic_message = "/".join(
            (
                "3",  # version
                user.location.name,
                self.state.player.get_avatar(),
                user.rank,
                str(user.reputation),
                "1" if self.state.player.afk else "0",
                self.state.get_player_state(),
                user.region,
            )
        )
        self.outgoing_queue.put_nowait(
            OutgoingCTCP(
                target=self.config.server.previous_channel,
                content=f"SAICSYNC {saic_message}",
            )
        )

    def _update_crc_users_data(self):
        add_users_list_to_game(self.chat_users.values())

    def route(self):
        raise NotImplementedError

    def _handle_actor_update(self):
        payload = self.event.event.payload
        if isinstance(payload, tuple):
            payload = payload[1]
        logger.debug("Handling ACTOR_UPDATE event")
        if self.config.faction_setting != FactionSetting.GameSynced:
            logger.info(
                'Faction setting is not "GameSynced", skipping actor update, %r',
                self.config.faction_setting,
            )
            return

        try:
            user = self.chat_users[self.state.nick]
        except KeyError:
            logger.exception("User was missing in chat_users.")
            user = self._readd_user_to_chat_users()

        if user.in_game:
            try:
                if FactionsEnum(payload).value == self.current_actor.value:
                    return
            except Exception:
                logger.exception(
                    "Could not validate actor %r, current: %r",
                    payload,
                    self.current_actor,
                )
                raise

        logger.debug("Changing actor to %r", payload)
        user.faction = FactionsEnum(payload)
        user.in_game = True
        self.chat_users.set_user(self.state.nick, user)
        self.current_actor = user.faction
        self.config.current_faction = user.faction
        self.state.player.faction = user.faction
        self._update_avatar()
        self.config.save_config()

        self._update_crc_users_data()
        self._send_amogus_message()
        self._update_ui_user_list()

    def _update_avatar(self):
        if self.config.avatar != AvatarEnum.faction_and_name_based:
            return

        logger.debug(
            "Updating avatar, current: %r", self.config.current_avatar
        )
        value = calculate_icon_based_on_faction_and_name(
            self.state.player.faction.value, self.state.nick
        )
        if value == self.config.current_avatar:
            logger.debug("Avatar is already set to %r, skipping update", value)
            return
        self.config.current_avatar = value
        self.state.player.avatar = value
        try:
            self.chat_users[self.state.nick].avatar = value
        except KeyError:
            pass
        send_saic_avatar(self.state, self.outgoing_queue, self.config)

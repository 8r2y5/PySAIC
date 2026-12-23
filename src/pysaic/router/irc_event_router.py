import logging
import re
from contextlib import suppress

import inject

from pysaic.config import Config
from pysaic.controllers.game import (
    add_user_update_to_game,
    remove_user_from_game,
)
from pysaic.crc_strings.use_case import random_name
from pysaic.entities import (
    ChatUser,
    IncomingEvent,
    IrcUser,
    OutgoingCommand,
    OutgoingCTCP,
)
from pysaic.enums import IrcEvents
from pysaic.history.types import MessageType
from pysaic.irc_protocol import PySaicIrcProtocol
from pysaic.router.router import Router
from pysaic.settings import END_OF_ACTOR_CHARACTER
from pysaic.state import State
from pysaic.ui.history.renderer import ChatLine
from pysaic.use_cases.hazard import handle_synced_hazards
from pysaic.use_cases.text import make_content_malformed
from pysaic.use_cases.trade import TradeUseCase
from pysaic.use_cases.ui.mode_change import ModeChangeUseCase

logger = logging.getLogger(__name__)

BAN_REGEXP = re.compile(r"You are banned \((#\w+)\)")
IDENTITY_EVENTS = (
    IrcEvents.JOIN,
    IrcEvents.PART,
    IrcEvents.QUIT,
    IrcEvents.NOTICE,
)


class IrcEventRouter(Router):
    @classmethod
    def handle(cls, state: State, config: Config, ui, event: IncomingEvent):
        cls(state, config, ui, event).route()

    def route(self):
        self._count_identity()
        # TODO: replace with dict mapping or or add them dynamically
        if self.event.event.type == IrcEvents.JOIN:
            self._user_joined_use_case()
        elif self.event.event.type in [IrcEvents.PART, IrcEvents.QUIT]:
            self._handle_part_or_quit()
        elif self.event.event.type == IrcEvents.NICK:
            self._user_nick_change()
        elif self.event.event.type == IrcEvents.USER:
            self._handle_nick_changed_by_server()
        elif self.event.event.type == IrcEvents.NAMES:
            self._add_names(self.event.event.payload["nicks"])
        elif self.event.event.type == IrcEvents.NOTICE:
            self._handle_notice()
        elif self.event.event.type == IrcEvents.END_OF_NAMES:
            self._handle_end_of_names()
        elif self.event.event.type == IrcEvents.BANNED_FROM_CHANNEL:
            self._hande_user_is_banned()
        elif self.event.event.type == IrcEvents.NOT_IN_THE_CHANNEL:
            self._handle_not_in_channel()
        elif self.event.event.type == IrcEvents.KICK:
            self._handle_user_is_kicked()
        elif self.event.event.type == IrcEvents.Message_of_the_Day_Start:
            self._handle_message_of_the_day_start()
        elif self.event.event.type == IrcEvents.Message_of_the_Day_End:
            self._handle_message_of_the_day_end()
        elif self.event.event.type == IrcEvents.MODE:
            ModeChangeUseCase.handle(
                self.state, self.ui, self.chat_users, self.event
            )
        elif self.event.event.type == IrcEvents.ERROR_IN_NICKNAME:
            self._handle_error_in_nickname()
        else:
            self._add_error_text(
                f"Unknown IRC event: {self.event.event.type!r}"
            )
            logger.warning("Unknown IRC event: %r", self.event)
            return

    def _count_identity(self):
        """Chat history counts events per nick!user@host."""
        event_type = self.event.event.type
        if event_type in IDENTITY_EVENTS:
            self.state.history.touch(self.event.author)
        elif event_type == IrcEvents.NICK and self.event.event.payload:
            self.state.history.nick_changed(
                self.event.author, self.event.event.payload["new_nick"]
            )

    def _user_joined_use_case(self):
        self._add_names([self.event.author.nick], single=True)
        nick = self.event.author.nick
        if nick in self.chat_users:
            add_user_update_to_game(self.chat_users[nick])
        if nick == self.state.nick:
            return
        self._add_information_text(f"{nick} has logged in.")

    def _handle_part_or_quit(self):
        is_part = (
            self.event.event.type == IrcEvents.PART
            and self.event.event.payload
        )
        if is_part and self.event.author.nick != self.state.nick:
            # before removing the user, so the hazard sync can still
            # check if they are in game / AFK
            handle_synced_hazards(
                self.event.event.payload["destroy_reason"],
                self.event.author.nick,
            )

        remove_user_from_game(self.event.author.nick)
        with suppress(KeyError):
            self.chat_users.remove_user(self.event.author.nick)
        self._update_ui_user_list()

        if self.event.author.nick == self.state.nick:
            return

        TradeUseCase.handle_user_left(self.event.author.nick)

        if self.event.event.type == IrcEvents.PART:
            if self.event.event.payload:
                self._add_information_text(
                    f"{self.event.author.nick} {self.event.event.payload['reason']}"
                )
            else:
                self._add_information_text(
                    f"{self.event.author.nick} has left the channel."
                )
        else:
            self._add_information_text(f"{self.event.author.nick} has quit.")

    def _user_nick_change(self):
        old_nick = self.event.author.nick
        remove_user_from_game(old_nick)
        new_nick = self.event.event.payload["new_nick"]
        logger.debug("User nick change: %r -> %r", old_nick, new_nick)
        # our own rename from Options / /nick already switched state.nick
        # to the new nick before the server confirmed it
        is_our_nick = self.state.nick in (old_nick, new_nick)
        if not is_our_nick:
            TradeUseCase.handle_user_renamed(old_nick, new_nick)
        if self.state.last_private_message_from == old_nick:
            self.state.last_private_message_from = new_nick

        # never leave an entry under the old nick behind, or the old nick
        # stays on the user lists next to the new one
        previous_chat_user = self.chat_users.pop(old_nick, None)
        if previous_chat_user is None:
            previous_chat_user = self.chat_users.get(new_nick)
        if previous_chat_user is None:
            previous_chat_user = (
                self.state.player.create_chat_user()
                if is_our_nick
                else ChatUser(name=old_nick)
            )

        new_user = ChatUser(
            name=new_nick,
            faction=previous_chat_user.faction,
            in_game=previous_chat_user.in_game,
            location=previous_chat_user.location,
            region=previous_chat_user.region,
            rank=previous_chat_user.rank,
            reputation=previous_chat_user.reputation,
            afk=previous_chat_user.afk,
            irc_mode=previous_chat_user.irc_mode,
            state=previous_chat_user.state,
            avatar=previous_chat_user.picked_avatar,
            irc_user=self.event.author,
        )
        self.chat_users.set_user(new_nick, new_user)
        self._add_information_text(
            f"{self.event.author.nick!r} is know now as {new_nick!r}."
        )
        logger.debug(
            "User nick change processed: %r -> %r (state: %r, config: %r)",
            self.event.author.nick,
            new_nick,
            self.state.nick,
            self.config.nick,
        )
        if old_nick == self.state.nick:
            self.state.nick = new_nick
        if is_our_nick:
            self._remember_nick_for_reconnect(new_nick)
        self._update_ui_user_list()
        add_user_update_to_game(new_user)

    @inject.autoparams()
    def _remember_nick_for_reconnect(self, nick, irc: PySaicIrcProtocol):
        """
        The IRC client registers with its own copy of the nick when it
        reconnects, so keep it on the nick the server confirmed.
        """
        irc.nick = nick

    def _handle_nick_changed_by_server(self):
        remove_user_from_game(self.event.author)
        new_nick = self.event.event.payload["new_nick"]
        logger.debug(
            "User nick was changed by server: %r -> %r",
            self.event.author,
            new_nick,
        )
        previous_chat_user = self.chat_users.pop(self.event.author)
        new_user = ChatUser(
            name=new_nick,
            faction=previous_chat_user.faction,
            in_game=previous_chat_user.in_game,
            location=previous_chat_user.location,
            region=previous_chat_user.region,
            avatar=previous_chat_user.picked_avatar,
        )
        self.chat_users[new_nick] = new_user
        self._add_information_text(
            f"Network server renamed you to {new_nick!r}."
        )
        self._update_ui_user_list()
        add_user_update_to_game(new_user)

    def _handle_notice(self):
        if self.event.author == "NickServ":
            self._add_dm_message(service=True)

    def _add_dm_message(self, service=False):
        logger.debug("Adding dm message: %r", self.event)
        author = self.event.author.nick
        content = self.event.content
        try:
            content = content.split(END_OF_ACTOR_CHARACTER, 1)[1]
        except IndexError:
            pass
        if self.state.should_malform_messages:
            content = make_content_malformed(content)
        self.ui.show_chat_lines(
            [
                ChatLine(
                    created_at=self.event.created_at,
                    content=content,
                    author=author,
                    author_tags=[self._get_faction_color(author)],
                    target=self.event.target,
                    target_tags=[self._get_faction_color(self.event.target)],
                    highlight=service,
                )
            ]
        )
        self.state.history.record(
            channel=self._main_channel(),
            msg_type=MessageType.system,
            content=content,
            author=self.event.author,
            created_at=self.event.created_at,
        )

    def _handle_end_of_names(self):
        if not self.config.show_less_information:
            prev_channel = self.config.server.previous_channel
            channel = next(
                (
                    channel
                    for channel in self.config.server.channels
                    if channel.name == prev_channel
                )
            )
            count = len(self.state.chat_users.keys())
            are, individuals = (
                ("are", "individuals") if count != 1 else ("is", "individual")
            )
            self._add_information_text(
                f"Welcome to the {channel.description} channel! "
                f"Based on available data, there {are} currently "
                f"{count} {individuals} online."
            )

        self.ui.enable_input()
        self.state.set_in_channel()
        self._ask_others_for_user_data()
        self._send_user_data_as_privmsg()
        self._update_crc_users_data()

    def _hande_user_is_banned(self):
        logger.debug("User banned: %r", self.event.event.payload)
        self._add_warning_text(
            f"{self.event.event.payload} has been banned from the channel."
        )

    def _handle_not_in_channel(self):
        ban_match_result = BAN_REGEXP.match(self.event.event.payload)
        if ban_match_result:
            channel_name = next(
                (
                    channel.description
                    for channel in self.config.server.channels
                    if ban_match_result.group(1) == channel.name
                ),
                None,
            )
            if channel_name is None:
                logger.error(
                    "Channel name not found for %r", ban_match_result.group(1)
                )
                self._add_error_text("You are banned on channel.")
                return

            self._add_error_text(f"You are banned on {channel_name!r}.")

    def _handle_user_is_kicked(self):
        self._add_information_event(
            IncomingEvent.create_information_event(
                content=(
                    f"{self.event.event.payload['kicked_nick']} was kicked by "
                    f"{self.event.author}: "
                    f"{self.event.event.payload['reason']}"
                )
            )
        )
        kicked_nick = self.event.event.payload["kicked_nick"]
        remove_user_from_game(kicked_nick)
        with suppress(KeyError):
            self.state.chat_users.remove_user(kicked_nick)
        self._update_ui_user_list()
        if kicked_nick != self.state.nick:
            # same as PART/QUIT: a kicked partner can't finish the trade
            TradeUseCase.handle_user_left(kicked_nick)

    def _add_names(self, names, single=False):
        for name in names:
            user_mode, key_name = re.match(r"^([%&@*+]?)(.+)$", name).groups()
            if key_name in self.chat_users:
                continue

            logger.debug("Adding name: %r, %r, %r", name, user_mode, key_name)
            if name == self.state.nick:
                self.state.player.irc_mode = user_mode
                chat_user = self.state.player.create_chat_user()
                chat_user.faction = self.config.current_faction
                self.state.player.faction = self.config.current_faction
            else:
                chat_user = ChatUser(name=key_name, irc_mode=user_mode)

            if single is True and isinstance(self.event.author, IrcUser):
                chat_user.irc_user = self.event.author

            self.chat_users.add_user(key_name, chat_user)
        self._update_ui_user_list()

    def _ask_others_for_user_data(self):
        logger.debug("Asking others for user data")
        self.outgoing_queue.put_nowait(
            OutgoingCTCP(
                target=self.config.server.previous_channel,
                content="USERDATA",
                send_as=IrcEvents.PRIVMSG,
            )
        )

    def _send_user_data_as_privmsg(self):
        logger.debug("Sending USERDATA as privmsg to channel")
        self._send_amogus_message()
        self._send_saicsync_message()

    def _handle_message_of_the_day_start(self):
        if not self.config.show_less_information:
            self._add_information_text("Received response from the server.")

    def _handle_message_of_the_day_end(self):
        if not self.config.show_less_information:
            self._add_information_text("Finishing initialization.")
        for command in self.config.server.commands:
            logger.info("Sending server command: %r", command)
            self.outgoing_queue.put_nowait(
                OutgoingCommand(
                    command=command.format(nick=self.nick), args=[]
                )
            )
        # self.outgoing_queue.put_nowait(
        #     OutgoingCommand(
        #         command=IrcEvents.MODE,
        #         args=[f"{self.nick} +x"],
        #     )
        # )

    @inject.autoparams()
    def _handle_error_in_nickname(self, irc: PySaicIrcProtocol):
        logger.warning(
            "Received error in nickname: %r", self.event.event.payload
        )
        self.ui.disable_input()
        self.state.set_not_in_channel()
        previous_user = self.state.chat_users.pop(self.nick, None)
        # state.nick is backed by player.name
        self.state.nick = self.config.nick = random_name().replace(" ", "_")
        self.config.save_config()

        self._add_warning_text(
            "Error in nickname - changing it to a random one. Please wait."
        )
        self.outgoing_queue.put_nowait(
            OutgoingCommand.create_nick_command(self.nick)
        )
        if previous_user:
            remove_user_from_game(previous_user.name)
            previous_user.name = self.nick
            self.chat_users.add_user(self.nick, previous_user)
            add_user_update_to_game(previous_user)
        irc.nick = self.nick

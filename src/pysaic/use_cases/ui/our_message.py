import logging

from pysaic.controllers.game import (
    add_channel_message_to_game,
    add_dm_message_to_game,
)
from pysaic.entities import ChatUser, IncomingEvent, OutgoingMessage
from pysaic.enums import FactionsEnum, HistoryMessageEnum
from pysaic.history.types import MessageType
from pysaic.ui.history.renderer import ChatLine, render_messages
from pysaic.use_cases.irc_mode_to_user_type import parsed_mode_to_name
from pysaic.use_cases.text import make_content_malformed
from pysaic.use_cases.ui.utils import get_faction_actor

logger = logging.getLogger(__name__)


class TkinterMessageListController:
    @staticmethod
    def add_message(
        messages_list,
        hyperlinks,
        chat_user,
        content,
        created_at,
        use_static_nick_color: bool,
        target=None,
        target_tags=(),
    ):
        tags = [
            (
                chat_user.faction.name
                if chat_user.faction
                else FactionsEnum.Anonymous.name
            )
        ]
        if use_static_nick_color:
            tags.append("OwnMessage")
        render_messages(
            messages_list,
            hyperlinks,
            [
                ChatLine(
                    created_at=created_at,
                    content=content,
                    author=f"{chat_user.name}",
                    author_tags=tags,
                    # a private chat tab shows "nick -> partner"
                    target=target,
                    target_tags=list(target_tags),
                    normalize=False,
                )
            ],
        )


class OurMessageUseCase:
    @property
    def chat_users(self):
        return self.state.chat_users

    @property
    def messages_list(self):
        return self.ui.messages_list

    @property
    def hyperlinks(self):
        return self.ui.hyperlinks

    def __init__(self, state, config, ui, outgoing_queue, incoming_queue):
        self.state = state
        self.config = config
        self.ui = ui
        self.outgoing_queue = outgoing_queue
        self.incoming_queue = incoming_queue

    def _add_our_message(self, user: ChatUser, outgoing_message, target=""):
        logger.debug("Adding our message: %r", outgoing_message)

        tab_id = "main"
        if target:
            tab_id = target
            self.ui.tabbed_chat.add_tab(tab_id, tab_id, is_app_tab=True)

        tab = self.ui.tabbed_chat.get_tab(tab_id)

        TkinterMessageListController.add_message(
            tab.messages_list,
            tab.hyperlinks,
            user,
            outgoing_message.content,
            outgoing_message.created_at,
            user.name == self.state.player.name
            and self.config.use_static_nick_color,
            target=target or None,
            target_tags=[self._faction_tag_of(target)] if target else (),
        )

    def _faction_tag_of(self, nick):
        user = self.chat_users.get(nick)
        if user and user.faction:
            return user.faction.name
        return FactionsEnum.Anonymous.name

    def execute(self, content, target=""):
        logger.debug("Outgoing message: %r, target: %r", content, target)
        for word in self.config.blocked_words:
            if word in content:
                self.incoming_queue.put_nowait(
                    IncomingEvent.create_information_event(
                        "Blocked word found in message. %s", word
                    )
                )
                return

        if self.state.should_malform_messages:
            logger.debug(
                "Fake disconnect is enabled, making content malformed %r",
                content,
            )
            content = make_content_malformed(content)

        if target:
            outgoing_message = OutgoingMessage(target, content)
        else:
            outgoing_message = OutgoingMessage(
                self.config.server.previous_channel, content
            )

        self.outgoing_queue.put_nowait(outgoing_message)
        try:
            user = self.chat_users[self.state.nick]
        except KeyError:
            logger.exception("User not found when adding our message")
            user = self.state.player.create_chat_user()
            self.chat_users.add_user(user.name, user)

        self._add_our_message(user, outgoing_message, target)
        self.state.history.record(
            channel=target or self.config.server.previous_channel,
            msg_type=MessageType.pm if target else MessageType.chat,
            content=content,
            author=self.state.nick,
            faction=user.faction,
            created_at=outgoing_message.created_at,
            chat_user=user,
        )

        if target:
            self._add_our_dm_to_game(user, target, content)
            return

        self.state.add_message(HistoryMessageEnum.channel, user, content)
        add_channel_message_to_game(
            faction_actor=get_faction_actor(user),
            author=user.name,
            icon_id=user.avatar,
            reputation_author=user.reputation,
            rank_author=user.rank,
            highlight="False",
            user_type=parsed_mode_to_name(user.irc_mode),
            content=content,
        )

    def _add_our_dm_to_game(self, user: ChatUser, target, content):
        # same as /msg: the game shows it as "nick -> target" in whisper colour
        target_user = self.chat_users.get(target)
        if target_user:
            history_user = target_user.copy()
        else:
            history_user = self.state.player.create_chat_user()
        history_user.name = target
        self.state.add_message(HistoryMessageEnum.dm_to, history_user, content)
        add_dm_message_to_game(
            author_faction_actor=get_faction_actor(user),
            user_type=parsed_mode_to_name(user.irc_mode),
            author=user.name,
            icon_id=user.avatar,
            reputation_author=user.reputation,
            rank_author=user.rank,
            receiver=target,
            content=content,
        )

import logging

from pysaic.controllers.game import (
    add_dm_message_to_game,
    send_last_whisper_from_to_game,
)
from pysaic.enums import HistoryMessageEnum
from pysaic.history.types import MessageType
from pysaic.settings import END_OF_ACTOR_CHARACTER
from pysaic.ui.history.renderer import ChatLine
from pysaic.use_cases.irc_mode_to_user_type import parsed_mode_to_name
from pysaic.use_cases.ui.use_case import UiUseCase
from pysaic.use_cases.ui.utils import get_faction_actor, normalize_content

logger = logging.getLogger(__name__)


class AddDmMessage(UiUseCase):
    def __init__(self, state, config, ui, event):
        super().__init__(state, config, ui, event)
        self._tab = None

    @property
    def messages_list(self):
        if self._tab:
            return self._tab.messages_list
        return super().messages_list

    @property
    def hyperlinks(self):
        if self._tab:
            return self._tab.hyperlinks
        return super().hyperlinks

    def execute(self):
        if (
            self.event.author.nick not in self.state.chat_users
            and not self.event.service
        ):
            logger.debug(
                "Ignoring DM from %r because they are not in chat users",
                self.event.author.nick,
            )
            return

        self.state.last_private_message_from = self.event.author.nick
        if self.event.author.nick != self.state.nick:
            self.state.last_private_message_received_from = (
                self.event.author.nick
            )
            send_last_whisper_from_to_game(self.event.author.nick)

        tab_id = self.event.author.nick
        tab, created = self.ui.tabbed_chat.add_tab(
            tab_id, tab_id, is_app_tab=True
        )

        self.ui.tabbed_chat.notify_new_message(tab_id)

        if created:
            self._tab = self.ui.tabbed_chat.get_tab("main")
            self._add_dm_message()

        self._tab = tab
        self._add_dm_message()
        # after the tab opened, so its loaded history doesn't show it twice
        self._record()
        self._add_dm_message_to_game()

    def _add_dm_message(self):
        logger.debug("Adding dm message: %r", self.event)
        line = ChatLine(
            created_at=self.event.created_at,
            content=self._message_text(self.event),
            author=self.event.author.nick,
            author_tags=self._get_faction_color(self.event.author.nick),
            target=self.event.target,
            target_tags=self._get_faction_color(self.event.target),
        )
        self._mark_identity(line, self.event.author)
        self._render(line)
        if self.ui.should_show_popups:
            self._show_popup(self.event)

    def _record(self):
        self.history.record(
            channel=self.event.author.nick,
            msg_type=MessageType.pm,
            content=self._message_text(self.event),
            author=self.event.author,
            faction=self._author_faction(self.event.author.nick),
            created_at=self.event.created_at,
        )

    def _add_dm_message_to_game(self):
        try:
            content = self.event.content.split(END_OF_ACTOR_CHARACTER, 1)[1]
        except IndexError:
            content = self.event.content
        if self.event.author.nick == self.state.nick:
            user = self.state.player.create_chat_user()
        else:
            try:
                user = self.chat_users.get(
                    self.event.author.nick, self.chat_users[self.state.nick]
                )
            except KeyError:
                user = self.state.player.create_chat_user()

        history_user = user.copy()
        history_user.name = self.event.author.nick
        self.state.add_message(
            HistoryMessageEnum.dm_from, history_user, content
        )

        add_dm_message_to_game(
            author_faction_actor=get_faction_actor(user),
            user_type=parsed_mode_to_name(user.irc_mode),
            # self.event.author.nick is already cleared out of irc mode
            author=self.event.author.nick,
            icon_id=user.avatar,
            reputation_author=user.rank,
            rank_author=user.reputation,
            receiver=self.event.target,
            content=normalize_content(content),
        )

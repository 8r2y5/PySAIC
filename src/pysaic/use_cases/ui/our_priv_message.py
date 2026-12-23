import logging

from pysaic.controllers.game import add_dm_message_to_game
from pysaic.enums import FactionsEnum
from pysaic.history.types import MessageType
from pysaic.ui.history.renderer import ChatLine, render_messages
from pysaic.use_cases.irc_mode_to_user_type import parsed_mode_to_name

logger = logging.getLogger(__name__)


class OurPrivMessageUseCase:
    @property
    def hyperlinks(self):
        return self.ui.hyperlinks

    @property
    def messages_list(self):
        return self.ui.messages_list

    def __init__(
        self, chat_users, ui, outgoing_message, chat_user, history=None
    ):
        self.history = history
        self.chat_users = chat_users
        self.ui = ui
        self.outgoing_message = outgoing_message
        self.chat_user = chat_user

    def execute(self):
        self._add_our_priv_message()
        add_dm_message_to_game(
            author_faction_actor=self.chat_user.faction.value,
            user_type=parsed_mode_to_name(self.chat_user.irc_mode),
            author=self.chat_user.name,
            icon_id=self.chat_user.avatar,
            reputation_author=self.chat_user.reputation,
            rank_author=self.chat_user.rank,
            receiver=self.outgoing_message.target,
            content=self.outgoing_message.content,
        )

    def _add_our_priv_message(self):
        logger.info("Adding our priv message: %r", self.outgoing_message)
        target = self.outgoing_message.target
        render_messages(
            self.messages_list,
            self.hyperlinks,
            [
                ChatLine(
                    created_at=self.outgoing_message.created_at,
                    content=self.outgoing_message.content,
                    author=f"{self.chat_user.name}",
                    author_tags=[self.chat_user.faction.name],
                    target=f"{target}",
                    target_tags=[self._get_target_faction_name(target)],
                    normalize=False,
                )
            ],
        )
        if self.history is not None:
            self.history.record(
                channel=target,
                msg_type=MessageType.pm,
                content=self.outgoing_message.content,
                author=self.chat_user.name,
                faction=self.chat_user.faction,
                created_at=self.outgoing_message.created_at,
                chat_user=self.chat_user,
            )

    def _add_message_date(self):
        return self.outgoing_message.created_at.strftime("%H:%M:%S")

    def _get_target_faction_name(self, target):
        return (
            self.chat_users[target].faction.name
            if target in self.chat_users
            else FactionsEnum.Anonymous.name
        )

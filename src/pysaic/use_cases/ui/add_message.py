import logging

from pysaic.controllers.game import add_channel_message_to_game
from pysaic.entities import ChatUser
from pysaic.enums import FactionsEnum, HistoryMessageEnum
from pysaic.history.types import MessageType
from pysaic.settings import END_OF_ACTOR_CHARACTER, START_OF_ACTOR_CHARACTER
from pysaic.ui.history.renderer import ChatLine, faction_tag
from pysaic.use_cases.avatar import calculate_icon_based_on_faction_and_name
from pysaic.use_cases.irc_mode_to_user_type import parsed_mode_to_name
from pysaic.use_cases.text import make_content_malformed
from pysaic.use_cases.ui.use_case import UiUseCase
from pysaic.use_cases.ui.utils import get_faction_actor, normalize_content

logger = logging.getLogger(__name__)


class AddMessageUseCase(UiUseCase):
    _is_death_message: bool = False

    def execute(self):
        if START_OF_ACTOR_CHARACTER in self.event.content:
            self._is_death_message = True
        if self.state.should_malform_messages is True:
            self.event.content = make_content_malformed(self.event.content)
        self._add_channel_message()
        self._add_channel_message_to_game()

    def _add_channel_message(self):
        logger.debug("Adding channel message: %r", self.event)
        author_nick = self.event.author.nick
        highlight = (
            author_nick != self.state.nick
            and self.state.nick in self.event.content
        ) or author_nick == "NickServ"
        show_popup = self.ui.should_show_popups and highlight

        # tab_id = self.event.target  # multiple channels support?
        self.ui.tabbed_chat.notify_new_message("main")

        if START_OF_ACTOR_CHARACTER in self.event.content:
            line = self._death_line()
        else:
            line = ChatLine(
                created_at=self.event.created_at,
                content=self._message_text(self.event),
                author=author_nick,
                author_tags=self._get_faction_color(author_nick),
            )
        line.highlight = highlight
        self._mark_identity(line, self.event.author)
        self._render(line)
        if show_popup and not self._is_death_message:
            self._show_popup(self.event)
        self._record(line)

    def _death_line(self) -> ChatLine:
        author, faction_actor, content = (
            self._get_death_message_author_and_content()
        )
        if self.state.fake_disconnect is True:
            content = make_content_malformed(content)
        return ChatLine(
            created_at=self.event.created_at,
            content=content,
            author=author,
            author_tags=[faction_tag(faction_actor)],
        )

    def _record(self, line: ChatLine):
        if self._is_death_message:
            msg_type = MessageType.death
            faction = line.author_tags[0]
            display_name = line.author
            # told by a made-up stalker, not by the player who sent it
            chat_user = None
        else:
            msg_type = (
                MessageType.travel
                if self.event.history_type == MessageType.travel
                else MessageType.chat
            )
            faction = self._author_faction(self.event.author.nick)
            display_name = None
            chat_user = self.chat_users.get(self.event.author.nick)
        self.history.record(
            channel=self.event.target,
            msg_type=msg_type,
            content=line.content,
            author=self.event.author,
            faction=faction,
            display_name=display_name,
            created_at=self.event.created_at,
            chat_user=chat_user,
        )

    def _add_channel_message_to_game(self):
        if START_OF_ACTOR_CHARACTER in self.event.content:
            author, faction_actor, content = (
                self._get_death_message_author_and_content()
            )
            user = self._death_reporter(author, faction_actor)
            faction_actor = get_faction_actor(user)
        else:
            author, content = self.event.author.nick, normalize_content(
                self.event.content
            )
            try:
                faction_actor = get_faction_actor(self.chat_users[author])
            except KeyError:
                faction_actor = FactionsEnum.Anonymous.value

            if author == self.state.nick:
                user = self.state.player.create_chat_user()
            else:
                user = self.chat_users.get(author) or ChatUser(author)
                user.name = author
                user.avatar = calculate_icon_based_on_faction_and_name(
                    faction_actor, author
                )

        self.state.add_message(HistoryMessageEnum.channel, user, content)

        add_channel_message_to_game(
            faction_actor=faction_actor,
            author=author,
            icon_id=user.avatar,
            reputation_author=user.reputation,
            rank_author=user.rank,
            highlight=str(self.state.nick in self.event.content),
            user_type=parsed_mode_to_name(user.irc_mode),
            content=content,
        )

    @staticmethod
    def _death_reporter(name: str, faction_actor: str) -> ChatUser:
        """
        The made-up stalker who reports a death. Must not be based on us or
        on a real player: the message can be sent to the game again later
        (history, missed messages) with everything this user carries.
        """
        try:
            faction = FactionsEnum(faction_actor)
        except ValueError:
            # the text comes from other players, it can be anything
            faction = FactionsEnum.Anonymous
        return ChatUser(name, faction=faction)

    def _get_death_message_author_and_content(self):
        author = self.event.content.split(START_OF_ACTOR_CHARACTER, 1)[0]
        faction_actor = self.event.content.split(START_OF_ACTOR_CHARACTER, 1)[
            1
        ].split(END_OF_ACTOR_CHARACTER, 1)[0]
        content = self.event.content.split(END_OF_ACTOR_CHARACTER, 1)[1]
        return author, faction_actor, normalize_content(content)

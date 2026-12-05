import logging

from pysaic.entities import IncomingMessage
from pysaic.enums import FactionsEnum
from pysaic.settings import END_OF_ACTOR_CHARACTER
from pysaic.ui.history.renderer import ChatLine, render_messages
from pysaic.ui.hyper_links import HyperlinkManager
from pysaic.use_cases.ui.utils import normalize_content, prepare_date

logger = logging.getLogger(__name__)


class UiUseCase:
    @property
    def hyperlinks(self) -> HyperlinkManager:
        return self.ui.hyperlinks

    @property
    def messages_list(self):
        return self.ui.messages_list

    @property
    def chat_users(self):
        return self.state.chat_users

    @property
    def history(self):
        return self.state.history

    def __init__(self, state, config, ui, event):
        self.state = state
        self.event = event
        self.ui = ui
        self.config = config

    def execute(self):
        raise NotImplementedError

    def _mark_identity(self, line: ChatLine, irc_user):
        """Let hovering the author show their IRC address, and warn about
        a known nick written from an address hardly ever seen."""
        line.identity = self.history.identity_of(irc_user)
        if getattr(irc_user, "nick", None) != self.state.nick:
            line.unrecognised_host = self.history.is_unrecognised(irc_user)

    def _render(self, line: ChatLine):
        render_messages(self.messages_list, self.hyperlinks, [line])

    @staticmethod
    def _message_text(event: IncomingMessage) -> str:
        try:
            return event.content.split(END_OF_ACTOR_CHARACTER, 1)[1]
        except IndexError:
            return event.content

    def _author_faction(self, author):
        try:
            return self.chat_users[author].faction
        except (KeyError, AttributeError):
            return None

    def _show_popup(self, event: IncomingMessage):
        source_from = (
            "Private message" if event.target == self.state.nick else "Ping"
        )
        self.ui.show_popup(
            f"{source_from} from {event.author.nick}",
            f"{prepare_date(event)}: "
            f"{normalize_content(self._message_text(event))}",
        )

    def _get_faction_color(self, author) -> list[str]:
        if "NickServ" == author:
            try:
                return [self.chat_users[self.state.nick].faction.name]
            except (KeyError, ValueError, AttributeError):
                return [FactionsEnum.Anonymous.name]
        try:
            return [
                str(
                    self.chat_users[author].faction.name
                    or FactionsEnum.Anonymous.name
                )
            ] + (["OwnMessage"] if author == self.state.nick else [])
        except (KeyError, ValueError, AttributeError):
            return [FactionsEnum.Anonymous.name]

import logging
from tkinter import END, Scrollbar, Text

import inject

from pysaic.config import Config
from pysaic.controllers.ui.user_list import USER_LIST_ORDERS
from pysaic.ui.app import App
from pysaic.use_cases.ui.utils import enable_disable

logger = logging.getLogger(__name__)


class UpdateUsersUseCase:
    @property
    def scroll_bar(self) -> Scrollbar:
        return self.ui.users_list_scroll

    @property
    def users_list(self) -> Text:
        return self.ui.users_list

    @property
    def chat_users(self):
        return self.state.chat_users

    def __init__(self, state, ui: App):
        self.state = state
        self.ui = ui

    @inject.autoparams()
    def execute(self, config: Config):
        self.ui.position = self.scroll_bar.get()
        with enable_disable(self.users_list, tail=False):
            self.users_list.delete("0.0", END)

            USER_LIST_ORDERS[config.in_game_users_display_order](
                config, self.users_list, self.chat_users
            ).write()

        if len(self.ui.position) == 2:
            self.users_list.yview_moveto(self.ui.position[0])

import logging
from tkinter import BooleanVar, Frame, StringVar

from pysaic.config import InGameUserDisplayEnum, InGameUserDisplayOrderEnum
from pysaic.controllers.ui.user_list import DISPLAY_MODES_MAP
from pysaic.enums import UserListDisplayModeEnum
from pysaic.ui.options.base_tab import OptionsTab

logger = logging.getLogger(__name__)


class AppearanceTab(OptionsTab):
    def _setup_ui(self):
        self.section("Theme")
        self._create_theme()
        self.section("Chat")
        self._create_chat()
        self.section("Chat app user list")
        self._create_app_user_list()
        self.section("In-game user list")
        self._create_in_game_user_list()

    def _create_theme(self):
        buttons = Frame(self, background=self.options.background_color)
        self.options._theme_button = self.button(
            buttons, "Themes…", self.options._spawn_theme_options
        )
        self.options._theme_button.grid(row=0, column=0, padx=(0, 5))
        self.options._colors_button = self.button(
            buttons, "Colors…", self.options._spawn_colors_options
        )
        self.options._colors_button.grid(row=0, column=1, padx=(0, 5))
        self.options._font_button = self.button(
            buttons, "Font…", self.options._spawn_font_options
        )
        self.options._font_button.grid(row=0, column=2)
        self.add_row("Theme, colors and font", buttons)

    def _create_chat(self):
        self.turn_off_bold_font_chat_var = BooleanVar(
            value=self.config.font.turn_off_bold_font_username_in_chat
        )
        self.use_static_nick_color_var = BooleanVar(
            value=self.config.use_static_nick_color
        )
        self.show_less_information_var = BooleanVar(
            value=self.config.show_less_information
        )
        self.add_check(
            "Turn off bold names in chat", self.turn_off_bold_font_chat_var
        )
        self.add_check("Use static nick color", self.use_static_nick_color_var)
        self.add_check(
            "Show fewer info messages", self.show_less_information_var
        )

        @self.options.add_save_callback
        def save_chat_settings():
            logger.debug(
                "turn_off_bold_font_chat: %r",
                self.turn_off_bold_font_chat_var.get(),
            )
            self.config.font.turn_off_bold_font_username_in_chat = (
                self.turn_off_bold_font_chat_var.get()
            )
            logger.debug(
                "use_static_nick_color: %r",
                self.use_static_nick_color_var.get(),
            )
            self.config.use_static_nick_color = (
                self.use_static_nick_color_var.get()
            )
            logger.debug(
                "show_less_information: %r",
                self.show_less_information_var.get(),
            )
            self.config.show_less_information = (
                self.show_less_information_var.get()
            )

    def _create_app_user_list(self):
        self.user_list_display_var = StringVar(
            self, value=self.config.user_list_display
        )
        self.turn_off_bold_font_user_var = BooleanVar(
            value=self.config.font.turn_off_bold_font_username_in_list
        )
        self.enable_irc_user_display_var = BooleanVar(
            self, value=self.config.enable_irc_user_display
        )
        self.add_option_menu(
            "Display mode",
            self.user_list_display_var,
            [x.value for x in DISPLAY_MODES_MAP.keys()],
            30,
        )
        self.add_check(
            "Turn off bold names in user list",
            self.turn_off_bold_font_user_var,
        )
        self.add_check(
            "Show IRC user information", self.enable_irc_user_display_var
        )

        @self.options.add_save_callback
        def save_app_user_list():
            logger.debug(
                "user_list_display: %r", self.user_list_display_var.get()
            )
            self.config.user_list_display = UserListDisplayModeEnum(
                self.user_list_display_var.get()
            )
            logger.debug(
                "turn_off_bold_font_user: %r",
                self.turn_off_bold_font_user_var.get(),
            )
            self.config.font.turn_off_bold_font_username_in_list = (
                self.turn_off_bold_font_user_var.get()
            )
            logger.debug(
                "enable_irc_user_display: %r",
                self.enable_irc_user_display_var.get(),
            )
            self.config.enable_irc_user_display = (
                self.enable_irc_user_display_var.get()
            )

    def _create_in_game_user_list(self):
        self.in_game_display_var = StringVar(
            self, value=self.config.in_game_users_display
        )
        self.in_game_display_order_var = StringVar(
            self, value=self.config.in_game_users_display_order
        )
        self._faction_colored_nicks = BooleanVar(
            value=self.config.faction_colored_nicks
        )
        self._in_game_show_region = BooleanVar(
            value=self.config.in_game_show_region
        )
        self.add_option_menu(
            "Display type",
            self.in_game_display_var,
            [enum.value for enum in InGameUserDisplayEnum],
            18,
        )
        self.add_option_menu(
            "Sort order",
            self.in_game_display_order_var,
            [
                InGameUserDisplayOrderEnum.Nick.value,
                InGameUserDisplayOrderEnum.Faction.value,
                InGameUserDisplayOrderEnum.Faction_Counter.value,
                InGameUserDisplayOrderEnum.OnlineStatus.value,
            ],
            18,
        )
        self.add_check("Faction colored nicks", self._faction_colored_nicks)
        self.add_check(
            "Show map region instead of map", self._in_game_show_region
        )

        @self.options.add_save_callback
        def save_in_game_user_list():
            logger.debug(
                "in_game_users_display: %r", self.in_game_display_var.get()
            )
            self.config.in_game_users_display = InGameUserDisplayEnum(
                self.in_game_display_var.get()
            )
            logger.debug(
                "in_game_users_display_order: %r",
                self.in_game_display_order_var.get(),
            )
            self.config.in_game_users_display_order = (
                InGameUserDisplayOrderEnum(
                    self.in_game_display_order_var.get()
                )
            )
            logger.debug(
                "faction_colored_nicks: %r", self._faction_colored_nicks.get()
            )
            self.config.faction_colored_nicks = (
                self._faction_colored_nicks.get()
            )
            logger.debug(
                "in_game_show_region: %r", self._in_game_show_region.get()
            )
            self.config.in_game_show_region = self._in_game_show_region.get()

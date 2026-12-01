import logging
from tkinter import DISABLED, NORMAL, Entry, Radiobutton, StringVar

import inject

from pysaic.config import FactionSetting
from pysaic.entities import IncomingEvent, IncomingQueue
from pysaic.enums import FactionsEnum
from pysaic.ui.options.base_tab import OptionsTab
from pysaic.use_cases.nick import sanitize_nick

logger = logging.getLogger(__name__)


class ProfileTab(OptionsTab):
    def _setup_ui(self):
        self.section("Account")
        self._create_account()
        self.section("Faction")
        self._create_faction()
        self.section("Avatar")
        self._create_avatar()

    def _entry(self, value: str, **kwargs) -> Entry:
        entry = Entry(
            self,
            width=24,
            background=self.options.background_color,
            foreground=self.options.text_color,
            font=self.options.font_normal_size,
            insertbackground=self.config.colors.content.text,
            **kwargs,
        )
        entry.insert(0, value)
        return entry

    def _create_account(self):
        self.name_entry = self.add_row("Name", self._entry(self.config.nick))
        self.password_entry = self.add_row(
            "Password", self._entry(self.config.password, show="*")
        )

        @self.options.add_save_callback
        def save_account_details():
            logger.debug("Name: %r", self.name_entry.get())
            new_nick = sanitize_nick(self.name_entry.get())
            if new_nick != self.name_entry.get():
                inject.instance(IncomingQueue).put_nowait(
                    IncomingEvent.create_error_event(
                        f'Invalid nickname. Using old one: "{self.name_entry.get()}". '
                        "Available characters are a-zA-Z0-9_{}[]\\|^-"
                    )
                )
            else:
                self.config.nick = new_nick

            logger.debug("Password: %r", self.password_entry.get())
            self.config.password = self.password_entry.get()

    def _radio(self, text: str, value: str) -> Radiobutton:
        return Radiobutton(
            self,
            text=text,
            value=value,
            variable=self.faction_var,
            command=self._update_faction_ui,
            **self.options.default_style_kwargs,
        )

    def _create_faction(self):
        self.faction_var = StringVar(
            self.options.main_window, value=self.config.faction_setting
        )
        self.static_faction_var = StringVar(
            self.options.main_window,
            value=self.config.current_faction.name.replace("_", " "),
        )

        self._radio(
            "Sync with game faction", FactionSetting.GameSynced.value
        ).grid(row=self.next_row(), column=0, columnspan=2, sticky="w")

        row = self.next_row()
        self._radio("Static faction", FactionSetting.Static.value).grid(
            row=row, column=0, sticky="w"
        )
        factions = sorted(
            faction.name.replace("_", " ") for faction in FactionsEnum
        )
        self.faction_options_menu = self.options._create_option_menu(
            self, self.static_faction_var, factions, 18
        )
        self.faction_options_menu.grid(
            row=row, column=1, sticky="e", pady=2, padx=(5, 0)
        )
        self._update_faction_ui()

        @self.options.add_save_callback
        def save_faction_settings():
            logger.debug("Faction setting: %r", self.faction_var.get())
            self.config.faction_setting = FactionSetting(
                self.faction_var.get()
            )
            if self.config.faction_setting == FactionSetting.Static:
                logger.debug(
                    "Current faction: %r", self.static_faction_var.get()
                )
                self.config.current_faction = FactionsEnum[
                    self.static_faction_var.get().replace(" ", "_")
                ]

    def _update_faction_ui(self):
        selection = self.faction_var.get()
        logger.debug("Setting faction to %r", selection)
        self.faction_options_menu.config(
            state=(
                DISABLED
                if selection == FactionSetting.GameSynced.value
                else NORMAL
            )
        )

    def _create_avatar(self):
        self.options._avatar_button = self.add_row(
            "Player avatar",
            self.button(
                self, "Avatar Creator…", self.options._spawn_avatar_options
            ),
        )

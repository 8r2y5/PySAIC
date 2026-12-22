import logging
from tkinter import DISABLED, NORMAL, BooleanVar, StringVar, messagebox

from pysaic.config import (
    TRAVEL_MESSAGE_MIN_CHANCE,
    clamp_travel_message_chance,
)
from pysaic.enums import (
    DeathReportTypeEnum,
    DisconnectOnNetworkDestructionSetting,
)
from pysaic.history.db import format_size
from pysaic.history.types import (
    INITIAL_MESSAGES_MAX,
    INITIAL_MESSAGES_MIN,
    RETENTION_CHOICES,
    clamp_initial_messages,
)
from pysaic.ui.options.base_tab import OptionsTab, read_int
from pysaic.use_cases.bounty_rules import locked_seconds

logger = logging.getLogger(__name__)

DISCONNECT_VALUES = [
    record.value
    for record in (
        DisconnectOnNetworkDestructionSetting.Never,
        DisconnectOnNetworkDestructionSetting.MalformSignalOnly,
        DisconnectOnNetworkDestructionSetting.Always,
        DisconnectOnNetworkDestructionSetting.Random,
        DisconnectOnNetworkDestructionSetting.Weights,
    )
]


class GameplayTab(OptionsTab):
    def _setup_ui(self):
        self.section("Network")
        self._create_network()
        self.section("Hazards")
        self._create_hazards()
        self.section("Death reports")
        self._create_death_reports()
        self.section("Travel messages")
        self._create_travel_messages()

    def _create_network(self):
        self._disconnect_when_emission_var = StringVar(
            value=self.config.disconnect_when_emission
        )
        self._disconnect_when_underground_var = StringVar(
            value=self.config.disconnect_when_underground
        )
        self.add_option_menu(
            "Disconnect during emission",
            self._disconnect_when_emission_var,
            DISCONNECT_VALUES,
            20,
        )
        self.add_option_menu(
            "Disconnect underground",
            self._disconnect_when_underground_var,
            DISCONNECT_VALUES,
            20,
        )

        @self.options.add_save_callback
        def save_network_settings():
            logger.debug(
                "disconnect_when_emission: %r",
                self._disconnect_when_emission_var.get(),
            )
            self.config.disconnect_when_emission = (
                DisconnectOnNetworkDestructionSetting(
                    self._disconnect_when_emission_var.get()
                )
            )
            logger.debug(
                "disconnect_when_underground: %r",
                self._disconnect_when_underground_var.get(),
            )
            self.config.disconnect_when_underground = (
                DisconnectOnNetworkDestructionSetting(
                    self._disconnect_when_underground_var.get()
                )
            )

    def _create_hazards(self):
        self.sync_hazards_var = BooleanVar(value=self.config.sync_hazards)
        self.add_check(
            "Sync emissions and psy-storms from other players",
            self.sync_hazards_var,
            command=self._toggle_hazard_cooldown,
        )
        self.sync_hazards_cooldown_spinbox = self.add_spinbox(
            "Cooldown between synced hazards (minutes)",
            from_=1,
            to=1440,
            increment=5,
            value=self.config.sync_hazards_cooldown,
        )
        self._toggle_hazard_cooldown()

        @self.options.add_save_callback
        def save_sync_hazards_settings():
            logger.debug("sync_hazards: %r", self.sync_hazards_var.get())
            self.config.sync_hazards = self.sync_hazards_var.get()
            self.config.sync_hazards_cooldown = read_int(
                self.sync_hazards_cooldown_spinbox,
                self.config.sync_hazards_cooldown,
                logger,
                "sync hazard cooldown",
            )

    def _toggle_hazard_cooldown(self):
        self.sync_hazards_cooldown_spinbox.config(
            state=(NORMAL if self.sync_hazards_var.get() else DISABLED)
        )

    def _create_death_reports(self):
        self.report_death_var = BooleanVar(value=self.config.death_reports)
        self.death_report_type_var = StringVar(
            self, value=self.config.death_report_type
        )

        row = self.next_row()
        self.checkbox(
            self,
            "Report my death",
            self.report_death_var,
            command=self._toggle_death_report_type,
        ).grid(row=row, column=0, sticky="w")
        self.death_report_type_option = self.options._create_option_menu(
            self,
            self.death_report_type_var,
            [enum.value for enum in DeathReportTypeEnum],
            18,
        )
        self.death_report_type_option.grid(
            row=row, column=1, sticky="e", pady=2, padx=(5, 0)
        )
        self._toggle_death_report_type()

        @self.options.add_save_callback
        def save_death_report():
            logger.debug(
                "report death? %s, death_report_type: %r",
                self.report_death_var.get(),
                self.death_report_type_var.get(),
            )
            self.config.death_report_type = DeathReportTypeEnum(
                self.death_report_type_var.get()
            )
            self.config.death_reports = self.report_death_var.get()

    def _toggle_death_report_type(self):
        self.death_report_type_option.config(
            state=(NORMAL if self.report_death_var.get() else DISABLED)
        )

    def _create_travel_messages(self):
        self.travel_message_chance_spinbox = self.add_spinbox(
            "Announce my map change once in (map changes)",
            from_=TRAVEL_MESSAGE_MIN_CHANCE,
            to=1000,
            increment=5,
            value=self.config.travel_message_chance,
        )

        @self.options.add_save_callback
        def save_travel_message_chance():
            chance = clamp_travel_message_chance(
                read_int(
                    self.travel_message_chance_spinbox,
                    self.config.travel_message_chance,
                    logger,
                    "travel message chance",
                )
            )
            logger.debug("travel_message_chance: %r", chance)
            self.config.travel_message_chance = chance
            # show the value actually used (typed values below the minimum)
            self.travel_message_chance_spinbox.delete(0, "end")
            self.travel_message_chance_spinbox.insert(0, str(chance))


class PlayersTab(OptionsTab):
    def _setup_ui(self):
        self.section("Trading")
        self._create_trading()
        self.section("Bounty squads")
        self._create_bounty_squads()
        self.section("Blocking")
        self._create_blocking()

    def _create_trading(self):
        self.block_money_transfer_var = BooleanVar(
            value=self.config.block_money_transfer
        )
        self.add_check("Block money transfers", self.block_money_transfer_var)

        @self.options.add_save_callback
        def save_money_transfer():
            logger.debug(
                "block_money_transfer: %r", self.block_money_transfer_var.get()
            )
            self.config.block_money_transfer = (
                self.block_money_transfer_var.get()
            )

        self.block_trades_var = BooleanVar(value=self.config.block_trades)
        self.add_check("Block trades", self.block_trades_var)

        @self.options.add_save_callback
        def save_block_trades():
            logger.debug("block_trades: %r", self.block_trades_var.get())
            self.config.block_trades = self.block_trades_var.get()

    def _create_bounty_squads(self):
        self.bounty_enabled_var = BooleanVar(value=self.config.bounty_enabled)
        self.bounty_enabled_check = self.add_check(
            "Let other players send bounty squads after me (needed to send "
            "them too)",
            self.bounty_enabled_var,
        )
        # I sent a squad lately: I can't hide from them right away
        if self.config.bounty_enabled and locked_seconds(self.config):
            self.bounty_enabled_check.configure(state=DISABLED)
        # how many, how they come and what I refuse live in rule profiles
        self.bounty_rules_button = self.button(
            self,
            "Bounty rules",
            lambda: self.options.main_window.open_bounty_rules(),
        )
        self.add_row(
            "Squads, pauses and what I refuse (profiles)",
            self.bounty_rules_button,
        )
        self.bounty_prices_button = self.button(
            self,
            "Bounty prices",
            lambda: self.options.main_window.open_bounty_prices(),
        )
        self.add_row(
            "What squads sent after me cost (profiles)",
            self.bounty_prices_button,
        )

        @self.options.add_save_callback
        def save_bounty_squads():
            if self.config.bounty_enabled and locked_seconds(self.config):
                return
            self.config.bounty_enabled = self.bounty_enabled_var.get()
            logger.debug("bounty_enabled: %r", self.config.bounty_enabled)

    def _create_blocking(self):
        self.block_list_button = self.button(
            self,
            "Block list",
            lambda: self.options.main_window.open_block_list(),
        )
        self.add_row("Blocked players and words", self.block_list_button)


class ChatHistoryTab(OptionsTab):
    def _setup_ui(self):
        self.section("Chat history")
        self._create_chat_history()

    def _create_chat_history(self):
        labels = list(RETENTION_CHOICES)
        current = next(
            (
                label
                for label, days in RETENTION_CHOICES.items()
                if days == self.config.history_retention_days
            ),
            labels[0],
        )
        self.history_retention_var = StringVar(self, value=current)
        self.history_retention_label = self.label(
            self, self._history_retention_text()
        )
        self.place_row(
            self.history_retention_label,
            self.options._create_option_menu(
                self, self.history_retention_var, labels, 12
            ),
        )
        self.history_initial_spinbox = self.add_spinbox(
            "Messages shown at start",
            from_=INITIAL_MESSAGES_MIN,
            to=INITIAL_MESSAGES_MAX,
            increment=10,
            value=self.config.history_initial_messages,
        )
        self.clear_history_button = self.button(
            self, "Clear History", self._clear_history
        )
        self.add_row("Delete all saved messages", self.clear_history_button)

        @self.options.add_save_callback
        def save_chat_history():
            self.config.history_retention_days = RETENTION_CHOICES.get(
                self.history_retention_var.get(), 0
            )
            initial = clamp_initial_messages(
                read_int(
                    self.history_initial_spinbox,
                    self.config.history_initial_messages,
                    logger,
                    "history messages at start",
                )
            )
            self.config.history_initial_messages = initial
            self.history_initial_spinbox.delete(0, "end")
            self.history_initial_spinbox.insert(0, str(initial))
            logger.debug(
                "history_retention_days: %r, history_initial_messages: %r",
                self.config.history_retention_days,
                initial,
            )

    def _chat_history(self):
        main_window = getattr(self.options, "main_window", None)
        state = getattr(main_window, "pysaic_state", None)
        return getattr(state, "history", None)

    def _history_retention_text(self) -> str:
        history = self._chat_history()
        if history is None or history.path is None:
            return "Keep chat history"
        size = format_size(history.storage_size())
        return f"Keep chat history (current size: {size})"

    def _clear_history(self):
        confirmed = messagebox.askyesno(
            "Clear History",
            "Delete all saved chat messages? This can't be undone.",
            parent=self.winfo_toplevel(),
        )
        if not confirmed:
            return
        history = self.options.main_window.pysaic_state.history
        if history.clear():
            self.clear_history_button.config(text="Cleared", state=DISABLED)
        self.history_retention_label.config(
            text=self._history_retention_text()
        )

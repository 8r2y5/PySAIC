import logging
from tkinter import BooleanVar

from pysaic.ui.options.base_tab import OptionsTab, read_int

logger = logging.getLogger(__name__)


class NotificationsTab(OptionsTab):
    def _setup_ui(self):
        self.section("In-game news")
        self._create_news()
        self.section("Pings")
        self._create_pings()

    def _create_news(self):
        self.sound_notification_var = BooleanVar(value=self.config.news_sound)
        self.add_check("Play sound", self.sound_notification_var)
        self.news_duration_spinbox = self.add_spinbox(
            "Display duration (milliseconds)",
            from_=1000,
            to=20000,
            increment=25,
            value=self.config.news_duration,
        )

        @self.options.add_save_callback
        def save_news_settings():
            logger.debug(
                "sound_notification: %r", self.sound_notification_var.get()
            )
            self.config.news_sound = self.sound_notification_var.get()
            self.config.news_duration = read_int(
                self.news_duration_spinbox,
                self.config.news_duration,
                logger,
                "notification duration",
            )

    def _create_pings(self):
        self.notification_on_ping_var = BooleanVar(
            value=self.config.pop_up_on_ping
        )
        self.notification_popup_sound_var = BooleanVar(
            value=self.config.pop_up_sound
        )
        self.add_check("Show popup when pinged", self.notification_on_ping_var)
        self.add_check(
            "Play sound when pinged", self.notification_popup_sound_var
        )

        @self.options.add_save_callback
        def save_popup_settings():
            logger.debug(
                "notification_on_ping: %r",
                self.notification_on_ping_var.get(),
            )
            self.config.pop_up_on_ping = self.notification_on_ping_var.get()
            logger.debug(
                "notification_popup_sound: %r",
                self.notification_popup_sound_var.get(),
            )
            self.config.pop_up_sound = self.notification_popup_sound_var.get()

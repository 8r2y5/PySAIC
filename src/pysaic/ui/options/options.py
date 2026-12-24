import logging
import os
from pathlib import Path
from tkinter import (
    DISABLED,
    NORMAL,
    Button,
    Canvas,
    Entry,
    Frame,
    Label,
    OptionMenu,
    StringVar,
    Toplevel,
)
from tkinter.font import Font
from tkinter.ttk import Scrollbar

import inject

from pysaic.config import Config
from pysaic.entities import AppEvent, IncomingEvent, IncomingQueue
from pysaic.enums import AppEventEnum
from pysaic.ui.avatar_options import AvatarOptions
from pysaic.ui.colors import ColorsOptions
from pysaic.ui.constants import WM_DELETE_WINDOW
from pysaic.ui.font import FontOptions
from pysaic.ui.options.appearance_tab import AppearanceTab
from pysaic.ui.options.gameplay_tab import (
    ChatHistoryTab,
    GameplayTab,
    PlayersTab,
)
from pysaic.ui.options.notifications_tab import NotificationsTab
from pysaic.ui.options.profile_tab import ProfileTab
from pysaic.ui.theme_options import ThemeOptions
from pysaic.ui.utils import ContentFrame, apply_style_to_tkinter, update_style

logger = logging.getLogger(__name__)

PATH = Path(os.path.abspath(os.path.dirname(__file__)))

PAGES = {
    "Profile": ProfileTab,
    "Gameplay": GameplayTab,
    "Players": PlayersTab,
    "Chat history": ChatHistoryTab,
    "Notifications": NotificationsTab,
    "Appearance": AppearanceTab,
}


class Options:
    def __init__(self, config: Config, main_window):
        self.config = config
        self.main_window = main_window
        self._avatar_options: None | AvatarOptions = None
        self._colors_options: None | ColorsOptions = None
        self._font_options: None | FontOptions = None
        self._theme_options: None | ThemeOptions = None
        self.this_window = Toplevel(self.main_window)
        self.this_window.protocol(WM_DELETE_WINDOW, self.destroy_this_window)
        self.this_window.title("Options")

        self.background_color = self.config.colors.background.app
        self.text_color = self.config.colors.content.text

        self.this_window.configure(bg=self.background_color)
        height = 500
        width = 750
        self.this_window.minsize(width, height)
        self.icon_path = main_window.icon_path
        self.this_window.iconbitmap(self.icon_path)
        self.main_window.options_button.config(state=DISABLED)

        self.font_normal_size = Font(
            family=self.config.font.name, size=self.config.font.size - 1
        )
        self.default_style_kwargs = {
            "background": self.background_color,
            "foreground": self.text_color,
            "activebackground": self.background_color,
            "activeforeground": self.text_color,
            "selectcolor": self.background_color,
            "font": self.font_normal_size,
        }
        self._save_callbacks = []

        # kept here, so a theme change rebuilds the same view
        self._page_name = next(iter(PAGES))
        self._search_text = StringVar(self.this_window)
        self._search_text.trace_add("write", lambda *_: self._show_page())
        self.this_window.bind("<MouseWheel>", self.scroll_page)
        self.this_window.bind(
            "<Control-f>", lambda _event: self._search_entry.focus_set()
        )

    def main(self):
        for widget in self.this_window.winfo_children():
            if not isinstance(widget, Toplevel):
                widget.destroy()

        self.this_window.grid_columnconfigure(0, weight=1)
        self.this_window.grid_rowconfigure(0, weight=1)

        self._configure_style()
        self._save_callbacks.clear()

        main_frame = Frame(self.this_window, background=self.background_color)
        main_frame.grid(row=0, column=0, sticky="nsew", padx=10, pady=5)

        main_frame.grid_columnconfigure(0, weight=1)
        main_frame.grid_rowconfigure(1, weight=1)  # For pages

        self._create_search(main_frame, 0)
        self._create_pages(main_frame, 1)
        self._create_buttons(main_frame, 2)

        apply_style_to_tkinter(self.this_window, self.config)
        self._show_page()

    def _create_search(self, master, row):
        frame = Frame(master, background=self.background_color)
        frame.grid(row=row, column=0, sticky="ew", pady=(5, 8))
        frame.grid_columnconfigure(1, weight=1)

        Label(frame, text="Search").grid(row=0, column=0, padx=(0, 8))
        self._search_entry = Entry(frame, textvariable=self._search_text)
        self._search_entry.grid(row=0, column=1, sticky="ew", ipady=2)
        Button(
            frame, text="Clear", command=lambda: self._search_text.set("")
        ).grid(row=0, column=2, padx=(8, 0))

    def _create_pages(self, master, row):
        """Page names on the left, the scrolling page on the right."""
        frame = Frame(master, background=self.background_color)
        frame.grid(row=row, column=0, sticky="nsew")
        frame.grid_columnconfigure(1, weight=1)
        frame.grid_rowconfigure(0, weight=1)

        page_list = ContentFrame(frame)
        page_list.grid(row=0, column=0, sticky="ns", padx=(0, 6))

        self._canvas = Canvas(
            frame, background=self.background_color, highlightthickness=0
        )
        self._canvas.grid(row=0, column=1, sticky="nsew")
        scrollbar = Scrollbar(
            frame, orient="vertical", command=self._canvas.yview
        )
        scrollbar.grid(row=0, column=2, sticky="ns")
        self._canvas.configure(yscrollcommand=scrollbar.set)

        self._body = Frame(self._canvas, background=self.background_color)
        self._body.grid_columnconfigure(0, weight=1)
        self._body_item = self._canvas.create_window(
            (0, 0), window=self._body, anchor="nw"
        )
        self._canvas.bind("<Configure>", self._fit_scroll)
        self._body.bind("<Configure>", self._fit_scroll)

        self._pages = {}
        self._page_buttons = {}
        for name, page_class in PAGES.items():
            self._pages[name] = page_class(self._body, self)
            self._page_buttons[name] = Button(
                page_list,
                text=name,
                command=lambda name=name: self._select_page(name),
                anchor="w",
                width=14,
                padx=10,
                pady=4,
                relief="flat",
                borderwidth=0,
            )
            self._page_buttons[name].pack(fill="x")
        self._nothing_found_label = Label(self._body, text="No option found")

        # wide enough for the widest page, whatever the font
        self.this_window.update_idletasks()
        self._canvas.configure(
            width=max(page.winfo_reqwidth() for page in self._pages.values())
        )

    def _select_page(self, name: str):
        self._page_name = name
        self._search_text.set("")  # shows the page too

    def _show_page(self):
        """Show the picked page, or what the search finds on every page."""
        query = self._search_text.get().strip()
        anything_shown = False
        for row, (name, page) in enumerate(self._pages.items()):
            has_rows = page.filter_rows(name, query)
            is_shown = has_rows if query else name == self._page_name
            if is_shown:
                page.grid(row=row, column=0, sticky="ew")
                anything_shown = True
            else:
                page.grid_remove()

        if anything_shown:
            self._nothing_found_label.grid_remove()
        else:
            self._nothing_found_label.grid(
                row=len(self._pages), column=0, pady=20
            )

        self._style_page_buttons("" if query else self._page_name)
        self._canvas.yview_moveto(0)

    def _style_page_buttons(self, shown_name: str):
        colors = self.config.colors
        for name, button in self._page_buttons.items():
            background = colors.background.content
            foreground = colors.content.text
            if name == shown_name:
                background = colors.background.active_background
                foreground = colors.background.active_foreground
            button.configure(
                font=self.font_normal_size,
                background=background,
                foreground=foreground,
                activebackground=colors.background.active_background,
                activeforeground=colors.background.active_foreground,
            )

    def _fit_scroll(self, _event=None):
        width = self._canvas.winfo_width()
        # a page shorter than the window must not scroll
        height = max(self._body.winfo_reqheight(), self._canvas.winfo_height())
        self._canvas.itemconfigure(self._body_item, width=width)
        self._canvas.configure(scrollregion=(0, 0, width, height))

    def scroll_page(self, event) -> str:
        self._canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    def _configure_style(self):
        update_style(self.this_window, self.config)

    def _create_option_menu(self, master, var, options, width):
        option_menu = OptionMenu(master, var, *options)
        option_menu.config(
            bg=self.background_color,
            fg=self.text_color,
            activebackground=self.background_color,
            activeforeground=self.text_color,
            width=width,
            font=self.font_normal_size,
        )
        option_menu["menu"].config(
            bg=self.background_color,
            fg=self.text_color,
            activebackground=self.config.colors.background.active_background,
            activeforeground=self.config.colors.background.active_foreground,
        )
        return option_menu

    def _create_buttons(self, master, row):
        frame = Frame(
            master,
            background=self.background_color,
        )
        frame.grid(row=row, column=0, columnspan=2, sticky="we", pady=5)

        frame.grid_columnconfigure(0, weight=1)

        Button(
            frame,
            text="Join Discord",
            command=lambda: os.system("start https://discord.gg/9ef8NKjEjg"),
            background=self.background_color,
            foreground=self.text_color,
            font=self.font_normal_size,
        ).grid(row=0, column=0, sticky="w")

        Button(
            frame,
            text="Save",
            command=lambda: self.save_options(),
            background=self.background_color,
            foreground=self.text_color,
            font=self.font_normal_size,
        ).grid(row=0, column=1, sticky="e", padx=5)

        Button(
            frame,
            text="Cancel",
            command=self.destroy_this_window,
            background=self.background_color,
            foreground=self.text_color,
            font=self.font_normal_size,
        ).grid(row=0, column=2, sticky="e", padx=(5, 0))

    @inject.autoparams()
    def save_options(self, incoming_queue: IncomingQueue):
        logger.debug("Saving options")
        for callback in self._save_callbacks:
            callback()

        logger.debug("Saving config")
        self.config.save_config()
        incoming_queue.put_nowait(
            IncomingEvent(
                author="",
                target="",
                event=AppEvent(what=AppEventEnum.OPTIONS_UPDATED),
            )
        )
        self.destroy_this_window()

    def destroy_this_window(self):
        logger.debug("Destroying options window")
        for sub in (
            self._avatar_options,
            self._colors_options,
            self._font_options,
            self._theme_options,
        ):
            if sub:
                sub.destroy_this_window()
        self.this_window.destroy()
        self.main_window.options_closed()
        self.main_window.options_button.config(state=NORMAL)
        self.main_window.focus()

    def _spawn_avatar_options(self):
        self._avatar_button.config(state=DISABLED)
        self._avatar_options = AvatarOptions(self.config, self)
        self._avatar_options.main()

    def _spawn_colors_options(self):
        self._colors_button.config(state=DISABLED)
        self._colors_options = ColorsOptions(self, self.config)

    def _spawn_font_options(self):
        self._font_button.config(state=DISABLED)
        self._font_options = FontOptions(self, self.config)

    def _spawn_theme_options(self):
        self._theme_button.config(state=DISABLED)
        self._theme_options = ThemeOptions(self, self.config)

    def update_colors(self):
        self.background_color = self.config.colors.background.app
        self.text_color = self.config.colors.content.text
        self.this_window.configure(bg=self.background_color)

        self.default_style_kwargs = {
            "background": self.background_color,
            "foreground": self.text_color,
            "activebackground": self.background_color,
            "activeforeground": self.text_color,
            "selectcolor": self.background_color,
            "font": self.font_normal_size,
        }

        self.main()  # Recreate UI

        for sub in (
            self._avatar_options,
            self._font_options,
            self._theme_options,
        ):
            if sub:
                apply_style_to_tkinter(sub.this_window, self.config)
        if self._colors_options:
            self._colors_options.theme_changed()

    def clear(self, name):
        match name:
            case "colors":
                self._colors_options = None
                self._colors_button.config(state=NORMAL)
            case "font":
                self._font_options = None
                self._font_button.config(state=NORMAL)
            case "avatar":
                self._avatar_options = None
                self._avatar_button.config(state=NORMAL)
            case "theme":
                self._theme_options = None
                self._theme_button.config(state=NORMAL)
            case _:
                logger.error("%r unexpected name to clear", name)

    def add_save_callback(self, callback):
        self._save_callbacks.append(callback)

"""
The Color Options window: groups of colors on the left, the colors of the
picked group on the right, one row each.

The window has a fixed size and the rows scroll, so a new color is only one
more line in PAGES. Changes go to a copy of the colors: the app gets them on
Save, and Cancel leaves everything as it was.
"""

import re
from copy import deepcopy
from functools import partial
from tkinter import (
    END,
    Button,
    Canvas,
    Entry,
    Frame,
    Label,
    Toplevel,
    colorchooser,
)
from tkinter.font import BOLD, Font
from tkinter.ttk import Scrollbar
from typing import NamedTuple

import inject

from pysaic.config import ColorsConfig, Config
from pysaic.controllers.ui.user_list import (
    OFFLINE_ICON,
    ONLINE_ICON,
    SURGE_ICON,
    UNDERGROUND_ICON,
)
from pysaic.entities import IncomingEvent, IncomingQueue
from pysaic.enums import AppEventEnum, FactionsEnum
from pysaic.ui.constants import WM_DELETE_WINDOW

WINDOW_SIZE = "560x480"
MIN_WIDTH, MIN_HEIGHT = 480, 320
HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")

# how a row shows its color
TEXT = "text"  # the name is written in it
BEHIND_TEXT = "behind text"  # it is drawn behind the name
PLAIN = "plain"  # only on the button


class ColorRow(NamedTuple):
    title: str
    path: str  # where it is in ColorsConfig, "content.afk"
    preview: str = TEXT


PAGES = {
    "Chat": [
        ColorRow("Standard text", "content.text"),
        ColorRow("[13:37] time", "content.time"),
        ColorRow("Own nick", "content.static_nick"),
        ColorRow("-> DM", "content.direct_message"),
        ColorRow("Hyperlink", "content.hyper_link"),
        ColorRow("Information", "content.information"),
        ColorRow("Warning", "content.warning"),
        ColorRow("Error", "content.error"),
        ColorRow("Highlight", "content.highlight", BEHIND_TEXT),
        ColorRow("Find match", "content.find_match", BEHIND_TEXT),
        ColorRow("Current find match", "content.find_current", BEHIND_TEXT),
        ColorRow(
            "Picked search result", "content.selected_message", BEHIND_TEXT
        ),
    ],
    "Player status": [
        ColorRow(f"{ONLINE_ICON} Online", "content.online"),
        ColorRow(f"{OFFLINE_ICON} Offline", "content.offline"),
        ColorRow(f"{ONLINE_ICON} {OFFLINE_ICON} AFK", "content.afk"),
        ColorRow(f"{SURGE_ICON} Emission / Psy storm", "content.surge"),
        ColorRow(f"{UNDERGROUND_ICON} Underground", "content.underground"),
    ],
    "Factions": [
        ColorRow(
            faction.name.replace("_", " "), f"factions.{faction.name.lower()}"
        )
        for faction in sorted(FactionsEnum, key=lambda faction: faction.name)
    ],
    "Window": [
        ColorRow("App background", "background.app", PLAIN),
        ColorRow("Content background", "background.content", PLAIN),
        ColorRow("Active background", "background.active_background", PLAIN),
        ColorRow("Active text", "background.active_foreground", PLAIN),
        ColorRow("Scrollbar", "background.in_between", PLAIN),
        ColorRow("Scrollbar, pressed", "pressed", PLAIN),
        ColorRow("Scrollbar arrow", "slider_arrow", PLAIN),
        ColorRow("Scrollbar arrow, disabled", "slider_arrow_disabled", PLAIN),
    ],
}


class RowWidgets(NamedTuple):
    label: Label
    entry: Entry
    button: Button


class ColorsOptions:
    def __init__(self, parent, config: Config):
        self.parent = parent
        self.config = config
        self.rows: dict[str, RowWidgets] = {}

        self._setup_window()
        self._create_widgets()
        self._page_name = next(iter(PAGES))
        self.load_colors()
        self._select_page(self._page_name)

    def _setup_window(self):
        self.this_window = Toplevel(self.parent.this_window)
        self.this_window.protocol(WM_DELETE_WINDOW, self.destroy_this_window)
        self.this_window.title("Color Options")
        self.this_window.iconbitmap(self.parent.icon_path)
        self.this_window.geometry(WINDOW_SIZE)
        self.this_window.minsize(MIN_WIDTH, MIN_HEIGHT)
        self.this_window.bind("<MouseWheel>", self._scroll_page)

        font_name = self.config.font.name
        font_size = self.config.font.size - 1
        self.font = Font(family=font_name, size=font_size)
        self.font_bold = Font(family=font_name, size=font_size, weight=BOLD)

    def _create_widgets(self):
        self.this_window.grid_columnconfigure(1, weight=1)
        self.this_window.grid_rowconfigure(0, weight=1)

        self._page_list = Frame(self.this_window)
        self._page_list.grid(
            row=0, column=0, sticky="ns", padx=(10, 6), pady=(10, 0)
        )
        self._canvas = Canvas(self.this_window, highlightthickness=0)
        self._canvas.grid(row=0, column=1, sticky="nsew", pady=(10, 0))
        scrollbar = Scrollbar(
            self.this_window, orient="vertical", command=self._canvas.yview
        )
        scrollbar.grid(
            row=0, column=2, sticky="ns", padx=(0, 10), pady=(10, 0)
        )
        self._canvas.configure(yscrollcommand=scrollbar.set)

        self._body = Frame(self._canvas)
        self._body.grid_columnconfigure(0, weight=1)
        self._body_item = self._canvas.create_window(
            (0, 0), window=self._body, anchor="nw"
        )
        self._canvas.bind("<Configure>", self._fit_scroll)
        self._body.bind("<Configure>", self._fit_scroll)

        self._pages: dict[str, Frame] = {}
        self._page_buttons: dict[str, Button] = {}
        for name, color_rows in PAGES.items():
            self._create_page(name, color_rows)
        self._create_action_buttons()

    def _create_page(self, name: str, color_rows: list[ColorRow]):
        button = Button(
            self._page_list,
            text=name,
            command=partial(self._select_page, name),
            anchor="w",
            width=14,
            padx=10,
            pady=4,
            relief="flat",
            borderwidth=0,
            font=self.font,
        )
        button.pack(fill="x")
        self._page_buttons[name] = button

        page = Frame(self._body, padx=6, pady=4)
        page.grid_columnconfigure(0, weight=1)
        self._pages[name] = page
        for row, color_row in enumerate(color_rows):
            self._create_color_row(page, row, color_row)

    def _create_color_row(self, page: Frame, row: int, color_row: ColorRow):
        path = color_row.path
        is_faction = path.startswith("factions.")
        label = Label(
            page,
            text=color_row.title,
            font=self.font_bold if is_faction else self.font,
            padx=4,
        )
        entry = Entry(page, font=self.font, width=9)
        entry.bind("<Return>", lambda _event: self._read_entry(path))
        entry.bind("<FocusOut>", lambda _event: self._read_entry(path))
        button = Button(
            page,
            width=5,
            pady=0,
            font=self.font,
            command=partial(self._open_picker, color_row),
        )
        label.grid(row=row, column=0, padx=(0, 8), pady=3, sticky="w")
        entry.grid(row=row, column=1, padx=(0, 6), pady=3)
        button.grid(row=row, column=2, pady=3)
        self.rows[path] = RowWidgets(label, entry, button)

    def _create_action_buttons(self):
        self._buttons_frame = Frame(self.this_window)
        self._buttons_frame.grid(
            row=1, column=0, columnspan=3, padx=10, pady=10, sticky="ew"
        )
        self._cancel_button = Button(
            self._buttons_frame,
            text="Cancel",
            command=self.destroy_this_window,
            font=self.font,
        )
        self._cancel_button.pack(side="left")
        self._save_button = Button(
            self._buttons_frame,
            text="Save",
            command=self._save_config,
            font=self.font,
        )
        self._save_button.pack(side="right")

    def load_colors(self):
        """Start from the app's colors: on opening and after a theme change."""
        self._loaded_colors = self.config.colors
        self.colors: ColorsConfig = deepcopy(self.config.colors)
        self.update_colors()

    def theme_changed(self):
        # Options also redraws when the same colors are only applied again;
        # changes not saved yet must survive that
        if self.config.colors is not self._loaded_colors:
            self.load_colors()

    def _find_color(self, path: str) -> tuple[object, str]:
        """The object that holds the color, and its name there."""
        group, _, name = path.rpartition(".")
        return (getattr(self.colors, group) if group else self.colors), name

    def get_color(self, path: str) -> str:
        return getattr(*self._find_color(path))

    def set_color(self, path: str, color: str):
        setattr(*self._find_color(path), color)
        self.update_colors()

    def _read_entry(self, path: str):
        """Use the typed color, or put the old one back if it isn't one."""
        entry = self.rows[path].entry
        typed = entry.get().strip()
        if not typed.startswith("#"):
            typed = f"#{typed}"
        color = self.get_color(path)
        if HEX_COLOR.fullmatch(typed) and typed.lower() != color.lower():
            self.set_color(path, typed)
        else:
            self._show_in_entry(entry, color)

    @staticmethod
    def _show_in_entry(entry: Entry, color: str):
        if entry.get() != color:
            entry.delete(0, END)
            entry.insert(0, color)

    def _open_picker(self, color_row: ColorRow):
        _, color = colorchooser.askcolor(
            color=self.get_color(color_row.path),
            title=f"Choose color: {color_row.title}",
            parent=self.this_window,
        )
        if color:
            self.set_color(color_row.path, color)

    def _select_page(self, name: str):
        self._page_name = name
        for page_name, page in self._pages.items():
            if page_name == name:
                page.grid(row=0, column=0, sticky="ew")
            else:
                page.grid_remove()
        self._style_page_buttons()
        self._canvas.yview_moveto(0)

    def update_colors(self):
        """Draw the window in the colors picked so far."""
        background = self.colors.background
        for widget in (self.this_window, self._buttons_frame):
            widget.configure(background=background.app)
        for widget in (
            self._page_list,
            self._canvas,
            self._body,
            *self._pages.values(),
        ):
            widget.configure(background=background.content)
        for button in (self._cancel_button, self._save_button):
            button.configure(
                background=background.app,
                foreground=self.colors.content.text,
                activebackground=background.active_background,
                activeforeground=background.active_foreground,
            )
        for color_rows in PAGES.values():
            for color_row in color_rows:
                self._style_row(color_row)
        self._style_page_buttons()

    def _style_row(self, color_row: ColorRow):
        row = self.rows[color_row.path]
        color = self.get_color(color_row.path)
        text = self.colors.content.text
        content = self.colors.background.content
        row.label.configure(
            foreground=color if color_row.preview == TEXT else text,
            background=color if color_row.preview == BEHIND_TEXT else content,
        )
        row.entry.configure(
            foreground=text,
            background=self.colors.background.app,
            insertbackground=text,
        )
        self._show_in_entry(row.entry, color)
        row.button.configure(background=color, activebackground=color)

    def _style_page_buttons(self):
        background = self.colors.background
        for name, button in self._page_buttons.items():
            is_shown = name == self._page_name
            button.configure(
                background=(
                    background.active_background
                    if is_shown
                    else background.content
                ),
                foreground=(
                    background.active_foreground
                    if is_shown
                    else self.colors.content.text
                ),
                activebackground=background.active_background,
                activeforeground=background.active_foreground,
            )

    def _fit_scroll(self, _event=None):
        width = self._canvas.winfo_width()
        # a page shorter than the window must not scroll
        height = max(self._body.winfo_reqheight(), self._canvas.winfo_height())
        self._canvas.itemconfigure(self._body_item, width=width)
        self._canvas.configure(scrollregion=(0, 0, width, height))

    def _scroll_page(self, event) -> str:
        self._canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")
        return "break"

    @inject.autoparams()
    def _save_config(self, incoming_queue: IncomingQueue):
        # clicking Save doesn't take the focus from a color still being typed
        for path in self.rows:
            self._read_entry(path)
        self.config.colors = self.colors
        self.config.save_config()
        incoming_queue.put_nowait(
            IncomingEvent.create_app_event(
                what=AppEventEnum.OPTIONS_UPDATED, payload=self.config.colors
            )
        )
        self.destroy_this_window()

    def destroy_this_window(self):
        self.this_window.destroy()
        self.parent.this_window.focus()
        self.parent.clear("colors")

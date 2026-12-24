"""
The Color Options window: every color in one view, in three columns, so a
new background is seen behind all the text at once.

A new color is one more line in COLUMNS. If the columns ever get taller than
MAX_HEIGHT (or the font is big), they scroll instead of growing the window.
Changes go to a copy of the colors: the app gets them on Save, and Cancel
leaves everything as it was.
"""

import re
from copy import deepcopy
from enum import Enum, auto
from functools import partial
from tkinter import (
    END,
    Button,
    Canvas,
    Entry,
    Frame,
    Label,
    Misc,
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

MAX_WIDTH, MAX_HEIGHT = 1200, 600  # fits a 720p screen
MIN_WIDTH, MIN_HEIGHT = 480, 320
MIN_BRIGHTNESS_GAP = 125  # between a background and its negative
HEX_COLOR = re.compile(r"#[0-9a-fA-F]{6}")


class ColorPreview(Enum):
    """How a row shows its color."""

    TEXT = auto()  # the name is written in it
    BEHIND_TEXT = auto()  # behind the name, which is in the text color
    NEGATIVE = auto()  # behind the name, which is in its negative


class ColorRow(NamedTuple):
    title: str
    path: str  # where it is in ColorsConfig, "content.afk"
    preview: ColorPreview = ColorPreview.TEXT


# sections of each column, from left to right
COLUMNS = [
    {
        "Chat": [
            ColorRow("Standard text", "content.text"),
            ColorRow("[13:37] time", "content.time"),
            ColorRow("Own nick", "content.static_nick"),
            ColorRow("-> DM", "content.direct_message"),
            ColorRow("Hyperlink", "content.hyper_link"),
            ColorRow("Information", "content.information"),
            ColorRow("Warning", "content.warning"),
            ColorRow("Error", "content.error"),
            ColorRow(
                "Highlight", "content.highlight", ColorPreview.BEHIND_TEXT
            ),
            ColorRow(
                "Find match", "content.find_match", ColorPreview.BEHIND_TEXT
            ),
            ColorRow(
                "Current find match",
                "content.find_current",
                ColorPreview.BEHIND_TEXT,
            ),
            ColorRow(
                "Picked search result",
                "content.selected_message",
                ColorPreview.BEHIND_TEXT,
            ),
        ],
    },
    {
        "Factions": [
            ColorRow(
                faction.name.replace("_", " "),
                f"factions.{faction.name.lower()}",
            )
            for faction in sorted(
                FactionsEnum, key=lambda faction: faction.name
            )
        ],
    },
    {
        "Player status": [
            ColorRow(f"{ONLINE_ICON} Online", "content.online"),
            ColorRow(f"{OFFLINE_ICON} Offline", "content.offline"),
            ColorRow(f"{ONLINE_ICON} {OFFLINE_ICON} AFK", "content.afk"),
            ColorRow(f"{SURGE_ICON} Emission / Psy storm", "content.surge"),
            ColorRow(f"{UNDERGROUND_ICON} Underground", "content.underground"),
        ],
        "Window": [
            ColorRow(
                "App background", "background.app", ColorPreview.NEGATIVE
            ),
            ColorRow(
                "Content background",
                "background.content",
                ColorPreview.NEGATIVE,
            ),
            ColorRow(
                "Active background",
                "background.active_background",
                ColorPreview.NEGATIVE,
            ),
            ColorRow(
                "Active text",
                "background.active_foreground",
                ColorPreview.NEGATIVE,
            ),
            ColorRow(
                "Scrollbar", "background.in_between", ColorPreview.NEGATIVE
            ),
            ColorRow("Scrollbar, pressed", "pressed", ColorPreview.NEGATIVE),
            ColorRow("Scrollbar arrow", "slider_arrow", ColorPreview.NEGATIVE),
            ColorRow(
                "Scrollbar arrow, disabled",
                "slider_arrow_disabled",
                ColorPreview.NEGATIVE,
            ),
        ],
    },
]


def negative(window: Misc, color: str) -> str:
    """The opposite color, for text that is readable on `color`.

    The opposite of a middle gray is nearly the same gray, so colors like
    that get black or white instead.
    """
    red, green, blue = (part // 256 for part in window.winfo_rgb(color))
    brightness = (299 * red + 587 * green + 114 * blue) / 1000
    if abs(255 - 2 * brightness) < MIN_BRIGHTNESS_GAP:
        return "#000000" if brightness > 127 else "#ffffff"
    return f"#{255 - red:02x}{255 - green:02x}{255 - blue:02x}"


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
        self.load_colors()
        self._fit_window()

    def _setup_window(self):
        self.this_window = Toplevel(self.parent.this_window)
        self.this_window.protocol(WM_DELETE_WINDOW, self.destroy_this_window)
        self.this_window.title("Color Options")
        self.this_window.iconbitmap(self.parent.icon_path)
        self.this_window.minsize(MIN_WIDTH, MIN_HEIGHT)
        self.this_window.bind("<MouseWheel>", self._scroll_columns)

        font_name = self.config.font.name
        font_size = self.config.font.size - 1
        self.font = Font(family=font_name, size=font_size)
        self.font_bold = Font(family=font_name, size=font_size, weight=BOLD)

    def _create_widgets(self):
        self.this_window.grid_columnconfigure(0, weight=1)
        self.this_window.grid_rowconfigure(0, weight=1)

        self._canvas = Canvas(self.this_window, highlightthickness=0)
        self._canvas.grid(
            row=0, column=0, sticky="nsew", padx=(10, 0), pady=(10, 0)
        )
        self._scrollbar = Scrollbar(
            self.this_window, orient="vertical", command=self._canvas.yview
        )
        self._scrollbar.grid(
            row=0, column=1, sticky="ns", padx=(0, 10), pady=(10, 0)
        )
        self._canvas.configure(yscrollcommand=self._scrollbar.set)

        self._body = Frame(self._canvas)
        self._body_item = self._canvas.create_window(
            (0, 0), window=self._body, anchor="nw"
        )
        self._canvas.bind("<Configure>", self._fit_scroll)
        self._body.bind("<Configure>", self._fit_scroll)

        self._columns: list[Frame] = []
        self._titles: list[Label] = []
        for column, sections in enumerate(COLUMNS):
            self._create_column(column, sections)
        self._create_action_buttons()

    def _create_column(self, column: int, sections: dict[str, list[ColorRow]]):
        frame = Frame(self._body, padx=8, pady=4)
        frame.grid(row=0, column=column, sticky="nsew")
        frame.grid_columnconfigure(0, weight=1)
        self._body.grid_columnconfigure(column, weight=1)
        self._columns.append(frame)

        row = 0
        for title, color_rows in sections.items():
            label = Label(frame, text=title, font=self.font, pady=3)
            label.grid(row=row, column=0, columnspan=3, sticky="ew", pady=3)
            self._titles.append(label)
            row += 1
            for color_row in color_rows:
                self._create_color_row(frame, row, color_row)
                row += 1

    def _create_color_row(self, column: Frame, row: int, color_row: ColorRow):
        path = color_row.path
        is_faction = path.startswith("factions.")
        label = Label(
            column,
            text=color_row.title,
            font=self.font_bold if is_faction else self.font,
            padx=4,
        )
        entry = Entry(column, font=self.font, width=9)
        entry.bind("<Return>", lambda _event: self._read_entry(path))
        entry.bind("<FocusOut>", lambda _event: self._read_entry(path))
        button = Button(
            column,
            width=3,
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
            row=1, column=0, columnspan=2, padx=10, pady=10, sticky="ew"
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

    def update_colors(self):
        """Draw the window in the colors picked so far."""
        background = self.colors.background
        for widget in (self.this_window, self._buttons_frame):
            widget.configure(background=background.app)
        for widget in (
            self._canvas,
            self._body,
            *self._columns,
        ):
            widget.configure(background=background.content)
        # negative, not the text color: a background that hides the text
        # must not hide the controls needed to change it back
        control_text = negative(self.this_window, background.app)
        for button in (self._cancel_button, self._save_button):
            button.configure(
                background=background.app,
                foreground=control_text,
                activebackground=background.active_background,
                activeforeground=negative(
                    self.this_window, background.active_background
                ),
            )
        for title in self._titles:
            title.configure(background=background.app, foreground=control_text)
        for row in self.rows.values():
            row.entry.configure(
                background=background.app,
                foreground=control_text,
                insertbackground=control_text,
            )
        for sections in COLUMNS:
            for color_rows in sections.values():
                for color_row in color_rows:
                    self._style_row(color_row)

    def _style_row(self, color_row: ColorRow):
        row = self.rows[color_row.path]
        color = self.get_color(color_row.path)
        match color_row.preview:
            case ColorPreview.TEXT:
                foreground = color
                background = self.colors.background.content
            case ColorPreview.BEHIND_TEXT:
                foreground = self.colors.content.text
                background = color
            case ColorPreview.NEGATIVE:
                foreground = negative(self.this_window, color)
                background = color
        row.label.configure(foreground=foreground, background=background)
        self._show_in_entry(row.entry, color)
        row.button.configure(background=color, activebackground=color)

    def _fit_window(self):
        """Open with every color in sight, or as many as the limits allow."""
        self.this_window.update_idletasks()
        self._canvas.configure(
            width=self._body.winfo_reqwidth(),
            height=self._body.winfo_reqheight(),
        )
        self.this_window.update_idletasks()
        width = min(self.this_window.winfo_reqwidth(), MAX_WIDTH)
        height = min(self.this_window.winfo_reqheight(), MAX_HEIGHT)
        self.this_window.geometry(f"{width}x{height}")

    def _fit_scroll(self, _event=None):
        width = self._canvas.winfo_width()
        # columns shorter than the window must not scroll
        height = max(self._body.winfo_reqheight(), self._canvas.winfo_height())
        self._canvas.itemconfigure(self._body_item, width=width)
        self._canvas.configure(scrollregion=(0, 0, width, height))

    def _scroll_columns(self, event) -> str:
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

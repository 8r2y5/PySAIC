"""
The export window: save the chat loaded in a tab, the history search
results, or messages picked by date, author and faction, as .txt or .md.
"""

import logging
from pathlib import Path
from tkinter import (
    BooleanVar,
    Button,
    Checkbutton,
    Entry,
    Frame,
    Label,
    Listbox,
    OptionMenu,
    Radiobutton,
    StringVar,
    Toplevel,
    filedialog,
)
from typing import Callable, Optional

from pysaic.history.export import (
    MD,
    TXT,
    ExportEntry,
    default_file_name,
    describe_filter,
    entry_from_line,
    entry_from_row,
    render,
)
from pysaic.history.types import SearchFilter
from pysaic.ui.history.author_autocomplete import AuthorAutocomplete
from pysaic.ui.history.interactions import message_at
from pysaic.ui.history.search_panel import (
    ALL_FACTIONS,
    DATE_HINT,
    FACTIONS_BY_LABEL,
    parse_day,
)

logger = logging.getLogger(__name__)

SCOPE_TAB = "tab"
SCOPE_SEARCH = "search"
SCOPE_CUSTOM = "custom"
FILE_TYPES = {
    TXT: ("Plain text", "*.txt"),
    MD: ("Markdown", "*.md"),
}


def entries_from_chat(widget) -> list[ExportEntry]:
    """Every message shown in a chat tab, top to bottom."""
    entries = []
    last_line = int(widget.index("end-1c").split(".")[0])
    for line in range(1, last_line + 1):
        ref = message_at(widget, f"{line}.0")
        if ref is None:
            continue
        entries.append(
            entry_from_line(
                ref.day,
                ref.time,
                ref.text,
                ref.author,
                ref.faction,
                ref.identity,
            )
        )
    return entries


class ExportWindow:
    def __init__(
        self,
        parent,
        pysaic_config,
        history_provider: Callable[[], object],
        own_nick: Callable[[], str],
        tab_name: str,
        tab_entries: Callable[[], list[ExportEntry]],
        search_filter: Optional[SearchFilter] = None,
        scope: Optional[str] = None,
        export_format: Optional[str] = None,
        ask_path: Callable[..., str] = filedialog.asksaveasfilename,
    ):
        self.pysaic_config = pysaic_config
        self.history_provider = history_provider
        self.own_nick = own_nick
        self.tab_name = tab_name
        self.tab_entries = tab_entries
        self.search_filter = search_filter
        self.ask_path = ask_path

        if scope == SCOPE_SEARCH and search_filter is None:
            scope = None
        self.scope_var = StringVar(value=scope or SCOPE_TAB)
        self.format_var = StringVar(
            value=export_format if export_format in (TXT, MD) else TXT
        )
        self.address_var = BooleanVar(value=False)
        self.from_var = StringVar()
        self.to_var = StringVar()
        self.author_var = StringVar()
        self.faction_var = StringVar(value=ALL_FACTIONS)
        self.events_var = BooleanVar(value=True)

        self.window = Toplevel(parent)
        self.window.title("Export chat")
        self.window.transient(parent)
        self.window.resizable(False, False)
        self.window.bind("<Escape>", lambda _event: self.close())
        self._build()
        self.apply_styles()
        self.autocomplete = AuthorAutocomplete(
            self.author_entry,
            self.suggestion_list,
            self.author_var,
            lambda prefix, limit: self.history_provider().author_suggestions(
                prefix, limit
            ),
        )
        for var in (
            self.from_var,
            self.to_var,
            self.author_var,
            self.faction_var,
            self.events_var,
        ):
            var.trace_add("write", self._custom_changed)
        self.scope_var.trace_add("write", self._scope_changed)
        self._scope_changed()

    # layout

    def _build(self):
        frame = Frame(self.window, padx=10, pady=8)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)
        self.frame = frame
        self.labels = []
        self.radios = []
        self.checks = []

        self._heading(0, "What to export")
        self._radio(1, f"Chat loaded in {self.tab_name}", SCOPE_TAB)
        self.search_radio = self._radio(
            2, "History search results (all matches)", SCOPE_SEARCH
        )
        if self.search_filter is None:
            self.search_radio.configure(state="disabled")
        self._radio(3, "Messages from the history:", SCOPE_CUSTOM)

        self.from_entry = self._entry(4, "From", self.from_var)
        self.to_entry = self._entry(5, "To", self.to_var)
        self.date_hint = Label(frame, text=DATE_HINT, anchor="w")
        self.date_hint.grid(row=6, column=1, sticky="w")
        self.author_entry = self._entry(7, "Author", self.author_var)
        self.suggestion_list = Listbox(
            frame, height=4, activestyle="dotbox", exportselection=False
        )
        self.suggestion_list.grid(row=8, column=1, sticky="ew")
        self.suggestion_list.grid_remove()
        label = Label(frame, text="Faction", anchor="w")
        label.grid(row=9, column=0, sticky="w", padx=(20, 6))
        self.labels.append(label)
        self.faction_menu = OptionMenu(
            frame, self.faction_var, ALL_FACTIONS, *sorted(FACTIONS_BY_LABEL)
        )
        self.faction_menu.grid(row=9, column=1, sticky="ew", pady=1)
        self.events_check = self._check(
            10, "Deaths, travels and notices", self.events_var, indent=20
        )

        self._heading(11, "Options")
        self._check(
            12, "Add user@host after names (for reports)", self.address_var
        )
        self._heading(13, "Format")
        self._radio(14, "Plain text (.txt)", TXT, self.format_var)
        self._radio(15, "Markdown (.md)", MD, self.format_var)

        self.status = Label(frame, text="", anchor="w", justify="left")
        self.status.grid(row=16, column=0, columnspan=2, sticky="ew", pady=4)
        buttons = Frame(frame)
        buttons.grid(row=17, column=0, columnspan=2, sticky="e")
        self.buttons_frame = buttons
        self.export_button = Button(
            buttons, text="Export…", command=self.export, width=10
        )
        self.export_button.pack(side="left", padx=(0, 6))
        self.close_button = Button(
            buttons, text="Close", command=self.close, width=10
        )
        self.close_button.pack(side="left")

    def _heading(self, row: int, text: str):
        label = Label(self.frame, text=text, anchor="w")
        label.grid(row=row, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.labels.append(label)

    def _radio(self, row, text, value, variable=None) -> Radiobutton:
        radio = Radiobutton(
            self.frame,
            text=text,
            value=value,
            variable=variable or self.scope_var,
            anchor="w",
        )
        radio.grid(row=row, column=0, columnspan=2, sticky="ew")
        self.radios.append(radio)
        return radio

    def _check(self, row, text, variable, indent=0) -> Checkbutton:
        check = Checkbutton(
            self.frame, text=text, variable=variable, anchor="w"
        )
        check.grid(
            row=row, column=0, columnspan=2, sticky="ew", padx=(indent, 0)
        )
        self.checks.append(check)
        return check

    def _entry(self, row: int, text: str, variable: StringVar) -> Entry:
        label = Label(self.frame, text=text, anchor="w")
        label.grid(row=row, column=0, sticky="w", padx=(20, 6))
        self.labels.append(label)
        entry = Entry(self.frame, textvariable=variable, width=28)
        entry.grid(row=row, column=1, sticky="ew", pady=1)
        return entry

    def apply_styles(self):
        config = self.pysaic_config
        colors = config.colors
        font = (config.font.name, max(config.font.size - 1, 8))
        small = (config.font.name, max(config.font.size - 2, 8))
        app_bg = colors.background.app
        text = colors.content.text
        for widget in (self.window, self.frame, self.buttons_frame):
            widget.configure(background=app_bg)
        for label in self.labels + [self.status]:
            label.configure(background=app_bg, foreground=text, font=font)
        self.date_hint.configure(
            background=app_bg, foreground=colors.content.time, font=small
        )
        for toggle in self.radios + self.checks:
            toggle.configure(
                background=app_bg,
                foreground=text,
                activebackground=app_bg,
                activeforeground=text,
                selectcolor=colors.background.content,
                disabledforeground=colors.background.active_background,
                font=font,
            )
        for entry in (self.from_entry, self.to_entry, self.author_entry):
            entry.configure(
                background=colors.background.content,
                foreground=text,
                insertbackground=text,
                disabledbackground=app_bg,
                font=font,
            )
        self.suggestion_list.configure(
            background=colors.background.content,
            foreground=text,
            selectbackground=colors.background.active_background,
            selectforeground=colors.background.active_foreground,
            font=small,
        )
        self.faction_menu.configure(
            background=app_bg,
            foreground=text,
            activebackground=app_bg,
            activeforeground=text,
            highlightthickness=0,
            font=small,
        )
        self.faction_menu["menu"].configure(
            background=app_bg,
            foreground=text,
            activebackground=colors.background.active_background,
            activeforeground=colors.background.active_foreground,
        )
        for button in (self.export_button, self.close_button):
            button.configure(
                background=app_bg,
                foreground=text,
                activebackground=colors.background.active_background,
                activeforeground=colors.background.active_foreground,
                font=font,
            )

    # state

    def _scope_changed(self, *_args):
        self.status.configure(text="")

    def _custom_changed(self, *_args):
        # filling in a field picks "Messages from the history"
        if self.scope_var.get() != SCOPE_CUSTOM:
            self.scope_var.set(SCOPE_CUSTOM)
        error = self.pysaic_config.colors.content.error
        text = self.pysaic_config.colors.content.text
        for entry, var in (
            (self.from_entry, self.from_var),
            (self.to_entry, self.to_var),
        ):
            _, ok = parse_day(var.get())
            entry.configure(foreground=text if ok else error)

    def custom_filter(self) -> tuple[Optional[SearchFilter], str]:
        """The custom filter, or None and why it can't be used."""
        date_from, from_ok = parse_day(self.from_var.get())
        date_to, to_ok = parse_day(self.to_var.get())
        if not (from_ok and to_ok):
            return None, f"Dates must look like {DATE_HINT}"
        return (
            SearchFilter(
                author=self.author_var.get(),
                faction=FACTIONS_BY_LABEL.get(self.faction_var.get()),
                date_from=date_from,
                date_to=date_to,
                include_events=self.events_var.get(),
            ),
            "",
        )

    def collect(self) -> tuple[list[ExportEntry], list[str], str]:
        """(entries, summary lines for .md, problem) for the chosen scope."""
        scope = self.scope_var.get()
        if scope == SCOPE_TAB:
            return (
                self.tab_entries(),
                [f"Scope: chat loaded in {self.tab_name}"],
                "",
            )
        if scope == SCOPE_SEARCH:
            search = self.search_filter
            summary = ["Scope: history search results"]
        else:
            search, problem = self.custom_filter()
            if search is None:
                return [], [], problem
            summary = ["Scope: chat history"]
        rows = self.history_provider().export_rows(search)
        nick = self.own_nick()
        entries = [entry_from_row(row, nick) for row in rows]
        return entries, summary + describe_filter(search), ""

    # saving

    def export(self) -> Optional[Path]:
        entries, summary, problem = self.collect()
        if problem:
            self.status.configure(text=problem)
            return None
        if not entries:
            self.status.configure(text="Nothing to export")
            return None
        export_format = self.format_var.get()
        file_name = self.ask_path(
            parent=self.window,
            title="Export chat",
            initialfile=default_file_name(export_format),
            defaultextension=f".{export_format}",
            filetypes=[FILE_TYPES[export_format], ("All files", "*.*")],
        )
        if not file_name:
            return None
        path = Path(file_name)
        content = render(
            entries, export_format, self.address_var.get(), summary
        )
        try:
            path.write_text(content, encoding="utf-8")
        except OSError as error:
            logger.exception("Could not export chat to %s", path)
            self.status.configure(text=f"Could not save: {error.strerror}")
            return None
        count = len(entries)
        noun = "message" if count == 1 else "messages"
        self.status.configure(text=f"Saved {count} {noun} to {path.name}")
        logger.info("Exported %s messages to %s", count, path)
        return path

    def close(self):
        self.window.destroy()

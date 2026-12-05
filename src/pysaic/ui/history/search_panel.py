"""
History search (Ctrl+Shift+F): takes the place of the user list on the
right and searches every message saved in the chat history.
"""

import logging
from datetime import date, datetime
from tkinter import (
    BooleanVar,
    Button,
    Checkbutton,
    Entry,
    Frame,
    IntVar,
    Label,
    Listbox,
    OptionMenu,
    StringVar,
    TclError,
    Text,
)
from tkinter.ttk import Scrollbar
from typing import Callable, Optional

from pysaic.enums import FactionsEnum
from pysaic.history.types import AuthorSuggestion, HistoryRow, SearchFilter
from pysaic.ui.history.find_bar import MATCH_TAG
from pysaic.ui.history.interactions import ChatInteractions, IdentityLookup
from pysaic.ui.history.renderer import (
    clear_messages,
    render_messages,
    row_to_line,
)
from pysaic.ui.history.window import TARGET_TAG
from pysaic.ui.hyper_links import HyperlinkManager
from pysaic.ui.utils import apply_color_tags_to_text

logger = logging.getLogger(__name__)

RESULT_LIMIT = 200
SUGGESTION_LIMIT = 8
SEARCH_DELAY_MS = 300
ALL_FACTIONS = "All factions"
DATE_FORMAT = "%Y-%m-%d"
DATE_HINT = "YYYY-MM-DD"
TK_BREAK = "break"


def faction_label(name: str) -> str:
    """What the faction list shows: "Clear Sky", not "Clear_Sky"."""
    return name.replace("_", " ")


# shown name -> FactionsEnum name (what the history stores)
FACTIONS_BY_LABEL = {
    faction_label(faction.name): faction.name for faction in FactionsEnum
}


def parse_day(text: str) -> tuple[Optional[date], bool]:
    """(day, ok): an empty field is fine and means no limit."""
    text = text.strip()
    if not text:
        return None, True
    try:
        return datetime.strptime(text, DATE_FORMAT).date(), True
    except ValueError:
        return None, False


def results_text(count: int, more: bool) -> str:
    if more:
        return f"Newest {count} results shown, narrow the search for more"
    if count == 1:
        return "1 result"
    return f"{count} results" if count else "Nothing found"


class HistorySearchPanel(Frame):
    def __init__(
        self,
        master,
        pysaic_config,
        history_provider: Callable[[], object],
        current_channel: Callable[[], str],
        own_nick: Callable[[], str],
        identity_lookup: IdentityLookup,
        on_show_in_chat: Callable[[HistoryRow], None],
        on_close: Callable[[], None],
    ):
        super().__init__(master)
        self.pysaic_config = pysaic_config
        self.history_provider = history_provider
        self.current_channel = current_channel
        self.own_nick = own_nick
        self.on_show_in_chat = on_show_in_chat
        self.on_close = on_close
        self.rows_by_line: dict[int, HistoryRow] = {}
        self.suggestions: list[AuthorSuggestion] = []
        self._search_job = None
        self._hide_suggestions_job = None
        self._filling_author = False

        self.text_var = StringVar()
        self.author_var = StringVar()
        self.faction_var = StringVar(value=ALL_FACTIONS)
        self.from_var = StringVar()
        self.to_var = StringVar()
        self.all_channels_var = BooleanVar(value=True)
        self.events_var = BooleanVar(value=True)
        self.hidden_var = BooleanVar(value=False)

        self._build()
        self.apply_styles()
        self.interactions = ChatInteractions(
            self.results,
            pysaic_config,
            identity_lookup,
            on_filter_author=self.filter_by_author,
            extra_items=self._result_menu_items,
        )

        for var in (
            self.text_var,
            self.faction_var,
            self.from_var,
            self.to_var,
            self.all_channels_var,
            self.events_var,
            self.hidden_var,
        ):
            var.trace_add("write", self._schedule_search)
        self.author_var.trace_add("write", self._author_changed)

    # layout

    def _build(self):
        self.columnconfigure(1, weight=1)
        self.rowconfigure(11, weight=1)

        self.title = Label(self, text="History search", anchor="w")
        self.title.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.close_button = Button(
            self, text="✕", command=self.close, relief="flat", width=2
        )
        self.close_button.grid(row=0, column=2, sticky="e")

        self.labels = []
        self.text_entry = self._entry_row(1, "Text", self.text_var)
        self.author_entry = self._entry_row(2, "Author", self.author_var)
        self.suggestion_list = Listbox(
            self, height=4, activestyle="dotbox", exportselection=False
        )
        self.suggestion_list.grid(row=3, column=1, columnspan=2, sticky="ew")
        self.suggestion_list.grid_remove()

        label = Label(self, text="Faction", anchor="w")
        label.grid(row=4, column=0, sticky="w", padx=(0, 4))
        self.labels.append(label)
        self.faction_menu = OptionMenu(
            self,
            self.faction_var,
            ALL_FACTIONS,
            *sorted(FACTIONS_BY_LABEL),
        )
        self.faction_menu.grid(
            row=4, column=1, columnspan=2, sticky="ew", pady=1
        )

        self.from_entry = self._entry_row(5, "From", self.from_var)
        self.to_entry = self._entry_row(6, "To", self.to_var)
        self.date_hint = Label(self, text=DATE_HINT, anchor="w")
        self.date_hint.grid(row=7, column=1, columnspan=2, sticky="w")

        self.checks = []
        for row, (text, var) in enumerate(
            (
                ("All channels (off: this tab only)", self.all_channels_var),
                ("Deaths, travels and notices", self.events_var),
                ("Blocked users and words", self.hidden_var),
            ),
            start=8,
        ):
            check = Checkbutton(self, text=text, variable=var, anchor="w")
            check.grid(row=row, column=0, columnspan=3, sticky="ew")
            self.checks.append(check)

        results_frame = Frame(self)
        results_frame.grid(
            row=11, column=0, columnspan=3, sticky="nsew", pady=(2, 0)
        )
        results_frame.columnconfigure(0, weight=1)
        results_frame.rowconfigure(1, weight=1)
        self.results_frame = results_frame
        self.status = Label(results_frame, text="", anchor="w", justify="left")
        self.status.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.results_scroll = Scrollbar(results_frame)
        self.results = Text(
            results_frame,
            wrap="word",
            width=1,
            cursor="hand2",
            yscrollcommand=self.results_scroll.set,
            state="disabled",
        )
        self.results.grid(row=1, column=0, sticky="nsew")
        self.results_scroll.config(command=self.results.yview)
        self.results_scroll.grid(row=1, column=1, sticky="ns")
        self.hyperlinks = HyperlinkManager(self.results)

        for entry in (
            self.text_entry,
            self.author_entry,
            self.from_entry,
            self.to_entry,
        ):
            entry.bind("<Return>", self._search_now)
            entry.bind("<Escape>", self._escape)
        self.results.bind("<Escape>", self._escape)
        self.results.bind("<Button-1>", self._result_clicked)
        self.author_entry.bind("<Down>", self._focus_suggestions)
        self.author_entry.bind("<FocusOut>", self._author_focus_out)
        self.suggestion_list.bind("<Return>", self._pick_suggestion)
        self.suggestion_list.bind("<ButtonRelease-1>", self._pick_suggestion)
        self.suggestion_list.bind("<Escape>", self._suggestions_escape)
        self.suggestion_list.bind("<FocusOut>", self._author_focus_out)

    def _entry_row(self, row: int, text: str, var: StringVar) -> Entry:
        label = Label(self, text=text, anchor="w")
        label.grid(row=row, column=0, sticky="w", padx=(0, 4))
        self.labels.append(label)
        entry = Entry(self, textvariable=var)
        entry.grid(row=row, column=1, columnspan=2, sticky="ew", pady=1)
        return entry

    def apply_styles(self):
        config = self.pysaic_config
        colors = config.colors
        font = (config.font.name, max(config.font.size - 1, 8))
        small = (config.font.name, max(config.font.size - 2, 8))
        app_bg = colors.background.app
        self.configure(background=app_bg)
        self.results_frame.configure(background=app_bg)
        for label in self.labels + [self.title, self.status]:
            label.configure(
                background=app_bg, foreground=colors.content.text, font=font
            )
        self.date_hint.configure(
            background=app_bg, foreground=colors.content.time, font=small
        )
        self.status.configure(font=small)
        self.close_button.configure(
            background=app_bg,
            foreground=colors.content.text,
            activebackground=colors.background.active_background,
            activeforeground=colors.background.active_foreground,
            font=font,
        )
        for entry in (
            self.text_entry,
            self.author_entry,
            self.from_entry,
            self.to_entry,
        ):
            entry.configure(
                background=colors.background.content,
                foreground=colors.content.text,
                insertbackground=colors.content.text,
                font=font,
            )
        self.suggestion_list.configure(
            background=colors.background.content,
            foreground=colors.content.text,
            selectbackground=colors.background.active_background,
            selectforeground=colors.background.active_foreground,
            font=small,
        )
        self.faction_menu.configure(
            background=app_bg,
            foreground=colors.content.text,
            activebackground=app_bg,
            activeforeground=colors.content.text,
            highlightthickness=0,
            font=small,
        )
        self.faction_menu["menu"].configure(
            background=app_bg,
            foreground=colors.content.text,
            activebackground=colors.background.active_background,
            activeforeground=colors.background.active_foreground,
        )
        for check in self.checks:
            check.configure(
                background=app_bg,
                foreground=colors.content.text,
                activebackground=app_bg,
                activeforeground=colors.content.text,
                selectcolor=colors.background.content,
                font=small,
            )
        self.results.configure(background=colors.background.content, font=font)
        apply_color_tags_to_text(
            self.results,
            colors,
            not config.font.turn_off_bold_font_username_in_chat,
            config.use_static_nick_color,
        )
        self._mark_dates()

    # opening and closing

    def open(self, author: Optional[str] = None):
        if author:
            # a fresh search for everything this author wrote
            self.text_var.set("")
            self.faction_var.set(ALL_FACTIONS)
            self.from_var.set("")
            self.to_var.set("")
            self._filling_author = True
            self.author_var.set(author)
            self._filling_author = False
            self._hide_suggestions()
            self.run_search()
        self.text_entry.focus_set()
        self.text_entry.select_range(0, "end")

    def close(self):
        self._cancel_search()
        self._hide_suggestions()
        self.on_close()

    def _escape(self, _event=None):
        self.close()
        return TK_BREAK

    def filter_by_author(self, author: str):
        self.open(author=author)

    # searching

    def build_filter(self) -> tuple[SearchFilter, bool]:
        """The filter from the fields, and whether the dates are valid."""
        date_from, from_ok = parse_day(self.from_var.get())
        date_to, to_ok = parse_day(self.to_var.get())
        faction = self.faction_var.get()
        search = SearchFilter(
            text=self.text_var.get(),
            author=self.author_var.get(),
            faction=FACTIONS_BY_LABEL.get(faction),
            date_from=date_from,
            date_to=date_to,
            channel=(
                None if self.all_channels_var.get() else self.current_channel()
            ),
            include_events=self.events_var.get(),
            include_hidden=self.hidden_var.get(),
        )
        return search, from_ok and to_ok

    def _schedule_search(self, *_args):
        self._cancel_search()
        self._search_job = self.after(SEARCH_DELAY_MS, self.run_search)

    def _cancel_search(self):
        if self._search_job is not None:
            self.after_cancel(self._search_job)
            self._search_job = None

    def _search_now(self, _event=None):
        self._hide_suggestions()
        self.run_search()
        return TK_BREAK

    def _mark_dates(self):
        error = self.pysaic_config.colors.content.error
        text = self.pysaic_config.colors.content.text
        for entry, var in (
            (self.from_entry, self.from_var),
            (self.to_entry, self.to_var),
        ):
            _, ok = parse_day(var.get())
            entry.configure(foreground=text if ok else error)

    def run_search(self):
        self._search_job = None
        search, dates_ok = self.build_filter()
        self._mark_dates()
        if search.is_empty:
            self.show_rows([], more=False)
            self.status.configure(
                text=(
                    "Check the dates: " + DATE_HINT
                    if not dates_ok
                    else "Type a word, an author, a faction or a date"
                )
            )
            return
        rows = self.history_provider().search(search, RESULT_LIMIT + 1)
        more = len(rows) > RESULT_LIMIT
        self.show_rows(rows[:RESULT_LIMIT], more)
        status = results_text(min(len(rows), RESULT_LIMIT), more)
        if not dates_ok:
            status = f"{status} (a date isn't {DATE_HINT}, it was left out)"
        self.status.configure(text=status)

    def show_rows(self, rows: list[HistoryRow], more: bool):
        """Newest first, with a date line where the day changes."""
        widget = self.results
        clear_messages(widget)
        self.rows_by_line = {}
        nick = self.own_nick()
        for index, row in enumerate(rows):
            render_messages(
                widget,
                self.hyperlinks,
                [row_to_line(row, nick)],
                tail=False,
                divider_before_first=index == 0,
                from_history=True,
            )
            line = int(widget.index("end-1c").split(".")[0])
            self.rows_by_line[line] = row
        widget.tag_remove("Highlight", "1.0", "end")
        self._mark_matches(self.text_var.get().strip())
        widget.yview_moveto(0.0)

    def _mark_matches(self, text: str):
        widget = self.results
        widget.tag_remove(MATCH_TAG, "1.0", "end")
        if not text:
            return
        start = "1.0"
        count = IntVar(widget)
        while True:
            found = widget.search(
                text, start, stopindex="end", nocase=True, count=count
            )
            if not found or not count.get():
                break
            end = f"{found}+{count.get()}c"
            widget.tag_add(MATCH_TAG, found, end)
            start = end

    # results

    def row_at(self, index: str) -> Optional[HistoryRow]:
        line = int(self.results.index(index).split(".")[0])
        return self.rows_by_line.get(line)

    def _result_clicked(self, event):
        try:
            index = self.results.index(f"@{event.x},{event.y}")
        except TclError:
            return None
        self.show_in_chat(index)
        return None

    def show_in_chat(self, index: str):
        row = self.row_at(index)
        if row is None:
            return
        self.results.tag_remove(TARGET_TAG, "1.0", "end")
        start = self.results.index(f"{index} linestart")
        self.results.tag_add(TARGET_TAG, start, f"{start} lineend +1c")
        try:
            self.on_show_in_chat(row)
        except Exception:
            logger.exception("Could not show message %s in chat", row.id)

    def _result_menu_items(self, ref):
        if self.row_at(ref.line_start) is None:
            return []
        return [("Show in chat", lambda: self.show_in_chat(ref.line_start))]

    # author autocomplete

    def _author_changed(self, *_args):
        self._schedule_search()
        if self._filling_author:
            return
        prefix = self.author_var.get().strip()
        suggestions = (
            self.history_provider().author_suggestions(
                prefix, SUGGESTION_LIMIT
            )
            if prefix
            else []
        )
        if (
            len(suggestions) == 1
            and suggestions[0].nick == prefix
            and suggestions[0].address_count <= 1
        ):
            suggestions = []
        self.suggestions = suggestions
        self.suggestion_list.delete(0, "end")
        if not suggestions:
            self._hide_suggestions()
            return
        for suggestion in suggestions:
            self.suggestion_list.insert("end", suggestion.label)
        self.suggestion_list.configure(height=min(len(suggestions), 6))
        self.suggestion_list.grid()

    def _focus_suggestions(self, _event=None):
        if not self.suggestions:
            return None
        self.suggestion_list.focus_set()
        self.suggestion_list.selection_clear(0, "end")
        self.suggestion_list.selection_set(0)
        self.suggestion_list.activate(0)
        return TK_BREAK

    def _pick_suggestion(self, _event=None):
        selection = self.suggestion_list.curselection()
        if not selection:
            return TK_BREAK
        suggestion = self.suggestions[selection[0]]
        self._filling_author = True
        self.author_var.set(suggestion.nick)
        self._filling_author = False
        self._hide_suggestions()
        self.author_entry.focus_set()
        self.author_entry.icursor("end")
        self.run_search()
        return TK_BREAK

    def _suggestions_escape(self, _event=None):
        self._hide_suggestions()
        self.author_entry.focus_set()
        return TK_BREAK

    def _author_focus_out(self, _event=None):
        if self._hide_suggestions_job is not None:
            self.after_cancel(self._hide_suggestions_job)
        self._hide_suggestions_job = self.after(150, self._hide_unless_focused)

    def _hide_unless_focused(self):
        self._hide_suggestions_job = None
        focused = self.focus_get()
        if focused not in (self.author_entry, self.suggestion_list):
            self._hide_suggestions()

    def _hide_suggestions(self):
        self.suggestion_list.grid_remove()

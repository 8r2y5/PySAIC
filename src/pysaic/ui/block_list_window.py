"""
The block list window (/block or /blockword alone). Left: blocked players
and a nick pattern tester that lists the players from the chat history it
would block. Right: blocked words and a tester that marks where a word
pattern matches a sample message. Patterns can be checked before they
are added.
"""

from tkinter import (
    END,
    Button,
    Entry,
    Frame,
    Label,
    Listbox,
    StringVar,
    Text,
    Toplevel,
)
from tkinter.ttk import Scrollbar
from typing import Callable, Optional

from pysaic.history.types import AuthorSuggestion
from pysaic.ui.history.author_autocomplete import AuthorAutocomplete
from pysaic.use_cases.block_patterns import (
    blocked_nick_entry,
    find_all_matches,
    matches_whole,
)

MATCH_TAG = "FindMatch"
# the pattern being tested, over the blocked words' marks
PATTERN_TAG = "FindCurrent"
PATTERN_HINT = "* any text   ? any character   [abc] one of   [!abc] none of"
NICK_HINT = "Empty: players from your history that are blocked now."
WORD_HINT = "Empty: test the message against all blocked words."
NOTHING_BLOCKED = "(none)"
# rows shown in the nick tester; the history can know thousands
MAX_NICK_ROWS = 200


class BlockListWindow:
    def __init__(
        self,
        parent,
        pysaic_config,
        known_identities: Callable[[], list[tuple[str, str, str, int]]],
        suggest_nicks: Optional[
            Callable[[str, int], list[AuthorSuggestion]]
        ] = None,
        run_command: Callable[[str], None] = lambda _command: None,
    ):
        self.pysaic_config = pysaic_config
        # changes go through /block and /blockword, so they check and
        # report the same way as typed commands
        self.run_command = run_command
        self.known_identities = known_identities
        # read from the history once per refresh, not on every key
        self.identities: list[tuple[str, str, str, int]] = []
        self.nick_pattern_var = StringVar()
        self.pattern_var = StringVar()

        self.window = Toplevel(parent)
        self.window.title("Block list")
        self.window.transient(parent)
        self.window.bind("<Escape>", lambda _event: self.close())
        self._build()
        self.apply_styles()
        self.refresh()
        self.nick_pattern_var.trace_add("write", self._nick_pattern_changed)
        self.pattern_var.trace_add("write", self._word_pattern_changed)
        self.sample_text.bind("<<Modified>>", self._sample_modified)
        self.users_list.bind("<<ListboxSelect>>", self._user_selected)
        self.words_list.bind("<<ListboxSelect>>", self._word_selected)
        self.nick_autocomplete = AuthorAutocomplete(
            self.nick_pattern_entry,
            self.nick_suggestions,
            self.nick_pattern_var,
            suggest_nicks or (lambda _prefix, _limit: []),
        )
        self.pattern_entry.focus_set()

    # layout

    def _build(self):
        frame = Frame(self.window, padx=10, pady=8)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(0, weight=1, uniform="side")
        frame.columnconfigure(1, weight=1, uniform="side")
        frame.rowconfigure(1, weight=1)
        frame.rowconfigure(7, weight=1)
        self.frame = frame
        self.labels = []
        self.hints = []
        self.holders = []
        self.buttons = []

        self._label(0, 0, "Blocked players")
        self._label(0, 1, "Blocked words")
        self.users_list = self._list(1, 0)
        self.words_list = self._list(1, 1)
        self._list_buttons(2, 0, "/block add <nick>", self.remove_user)
        self._list_buttons(2, 1, "/blockword add <word>", self.remove_word)

        self._label(3, 0, "Test a nick pattern")
        self._label(3, 1, "Test a word pattern")
        self.nick_pattern_entry = self._entry(
            4, 0, self.nick_pattern_var, self.block_nick_pattern
        )
        self.pattern_entry = self._entry(
            4, 1, self.pattern_var, self.block_word_pattern
        )
        self._hint(5, 0, f"{PATTERN_HINT}\n{NICK_HINT}")
        self._hint(5, 1, f"{PATTERN_HINT}\n{WORD_HINT}")

        self._label(6, 0, "Players it blocks")
        self._label(6, 1, "Sample message")
        self.nicks_list = self._list(7, 0)
        holder = self._holder(7, 1)
        self.sample_text = Text(
            holder, height=8, width=40, wrap="word", undo=True
        )
        self.sample_text.pack(fill="both", expand=True)

        self.nick_status = self._status(8, 0)
        self.word_status = self._status(8, 1)
        self.close_button = Button(
            frame, text="Close", command=self.close, width=10
        )
        self.close_button.grid(row=9, column=1, sticky="e")

        # nicks from the history while typing a nick; made last so it lies
        # over the "Players it blocks" list instead of moving the layout
        self.nick_suggestions = Listbox(
            frame, height=4, activestyle="dotbox", exportselection=False
        )
        self.nick_suggestions.grid(row=7, column=0, sticky="new", padx=(0, 10))
        self.nick_suggestions.grid_remove()

    def _label(self, row: int, column: int, text: str):
        label = Label(self.frame, text=text, anchor="w")
        label.grid(row=row, column=column, sticky="w", pady=(6, 0))
        self.labels.append(label)

    def _hint(self, row: int, column: int, text: str):
        hint = Label(self.frame, text=text, anchor="w", justify="left")
        hint.grid(row=row, column=column, sticky="w")
        self.hints.append(hint)

    def _status(self, row: int, column: int) -> Label:
        status = Label(self.frame, text="", anchor="w", justify="left")
        status.grid(row=row, column=column, sticky="ew", pady=4)
        self.labels.append(status)
        return status

    def _holder(self, row: int, column: int) -> Frame:
        holder = Frame(self.frame)
        holder.grid(
            row=row, column=column, sticky="nsew", padx=(0, 10 * (1 - column))
        )
        self.holders.append(holder)
        return holder

    def _list_buttons(self, row: int, column: int, command: str, remove):
        """Under a list: how to add by command, and a Remove button."""
        holder = self._holder(row, column)
        hint = Label(holder, text=f"or {command}", anchor="w")
        hint.pack(side="left")
        self.hints.append(hint)
        button = Button(holder, text="Remove", command=remove, width=8)
        button.pack(side="right", pady=(2, 0))
        self.buttons.append(button)

    def _entry(
        self, row: int, column: int, variable: StringVar, block
    ) -> Entry:
        """Pattern box with a Block button that adds the pattern."""
        holder = self._holder(row, column)
        entry = Entry(holder, textvariable=variable)
        entry.pack(side="left", fill="x", expand=True)
        entry.bind("<Control-Return>", lambda _event: block())
        button = Button(holder, text="Block", command=block, width=8)
        button.pack(side="left", padx=(6, 0))
        self.buttons.append(button)
        return entry

    def _list(self, row: int, column: int) -> Listbox:
        holder = self._holder(row, column)
        listbox = Listbox(
            holder,
            height=8,
            width=40,
            activestyle="none",
            exportselection=False,
        )
        scrollbar = Scrollbar(holder, command=listbox.yview)
        listbox.configure(yscrollcommand=scrollbar.set)
        listbox.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="left", fill="y")
        return listbox

    def apply_styles(self):
        config = self.pysaic_config
        colors = config.colors
        font = (config.font.name, max(config.font.size - 1, 8))
        small = (config.font.name, max(config.font.size - 2, 8))
        app_bg = colors.background.app
        text = colors.content.text
        for widget in [self.window, self.frame] + self.holders:
            widget.configure(background=app_bg)
        for label in self.labels:
            label.configure(background=app_bg, foreground=text, font=font)
        for hint in self.hints:
            hint.configure(
                background=app_bg, foreground=colors.content.time, font=small
            )
        for listbox in (
            self.users_list,
            self.words_list,
            self.nicks_list,
            self.nick_suggestions,
        ):
            listbox.configure(
                background=colors.background.content,
                foreground=text,
                selectbackground=colors.background.active_background,
                selectforeground=colors.background.active_foreground,
                disabledforeground=colors.content.time,
                font=font,
            )
        for entry in (self.nick_pattern_entry, self.pattern_entry):
            entry.configure(
                background=colors.background.content,
                foreground=text,
                insertbackground=text,
                font=font,
            )
        self.sample_text.configure(
            background=colors.background.content,
            foreground=text,
            insertbackground=text,
            font=font,
        )
        self.sample_text.tag_configure(
            MATCH_TAG, background=colors.content.find_match
        )
        self.sample_text.tag_configure(
            PATTERN_TAG, background=colors.content.find_current
        )
        self.sample_text.tag_raise(PATTERN_TAG, MATCH_TAG)
        for button in self.buttons + [self.close_button]:
            button.configure(
                background=app_bg,
                foreground=text,
                activebackground=colors.background.active_background,
                activeforeground=colors.background.active_foreground,
                font=font,
            )
        self.check_nick_pattern()
        self.check_word_pattern()

    # state

    def refresh(self):
        """Show the current block lists (after /block or /blockword add)."""
        self._fill(self.users_list, sorted(self.pysaic_config.blocked_users))
        self._fill(self.words_list, list(self.pysaic_config.blocked_words))
        self.identities = list(self.known_identities())
        self.check_nick_pattern()
        self.check_word_pattern()

    @staticmethod
    def _fill(listbox: Listbox, items: list[str]):
        listbox.configure(state="normal")
        listbox.delete(0, END)
        for item in items or [NOTHING_BLOCKED]:
            listbox.insert(END, item)
        listbox.configure(state="normal" if items else "disabled")

    # changes

    def block_nick_pattern(self):
        pattern = self.nick_pattern_var.get().strip().lstrip("@")
        if pattern:
            self.run_command(f"block add {pattern}")

    def block_word_pattern(self):
        pattern = self.pattern_var.get().strip()
        if pattern:
            self.run_command(f"blockword add {pattern}")

    @staticmethod
    def _selected(listbox: Listbox) -> str | None:
        selection = listbox.curselection()
        if not selection or str(listbox.cget("state")) == "disabled":
            return None
        return listbox.get(selection[0])

    def remove_user(self):
        if (nick := self._selected(self.users_list)) is not None:
            self.run_command(f"block del {nick}")

    def remove_word(self):
        if (word := self._selected(self.words_list)) is not None:
            self.run_command(f"blockword del {word}")

    def _user_selected(self, _event=None):
        if (nick := self._selected(self.users_list)) is not None:
            self.nick_autocomplete.set(nick)

    def _word_selected(self, _event=None):
        if (word := self._selected(self.words_list)) is not None:
            self.pattern_var.set(word)

    def _sample_modified(self, _event=None):
        if self.sample_text.edit_modified():
            self.sample_text.edit_modified(False)
            self.check_word_pattern()

    def _nick_pattern_changed(self, *_args):
        self.check_nick_pattern()

    def _word_pattern_changed(self, *_args):
        self.check_word_pattern()

    def sample(self) -> str:
        return self.sample_text.get("1.0", "end-1c")

    # nick tester

    def _blocked_reason(self, nick: str, host: str) -> str | None:
        """The /block entry that blocks nick!...@host now, or None."""
        blocked_users = self.pysaic_config.blocked_users
        entry = blocked_nick_entry(blocked_users, nick)
        if entry is not None:
            return entry
        for entry, hosts in blocked_users.items():
            if host in hosts:
                return f"address of {entry}"
        return None

    def check_nick_pattern(self):
        """
        List the players from the history the nick pattern would block,
        marking the ones the block list already blocks. Without a pattern,
        list only those.
        """
        pattern = self.nick_pattern_var.get().strip().lstrip("@")
        rows = []
        already_blocked = 0
        for nick, username, host, _hits in self.identities:
            if pattern and not matches_whole(pattern, nick):
                continue
            reason = self._blocked_reason(nick, host)
            if reason is None and not pattern:
                continue
            row = f"{nick}  {username}@{host}"
            if reason is not None:
                already_blocked += 1
                row += (
                    "  (blocked)"
                    if reason == nick
                    else f"  (blocked by {reason})"
                )
            rows.append(row)

        self.nicks_list.delete(0, END)
        for row in rows[:MAX_NICK_ROWS]:
            self.nicks_list.insert(END, row)
        colors = self.pysaic_config.colors
        if not rows:
            text = (
                "No player in your history matches."
                if pattern
                else "Nobody from your history is blocked."
            )
        else:
            text = f"{len(rows)} nick and address pairs"
            if pattern:
                text += f", {already_blocked} blocked already"
            if len(rows) > MAX_NICK_ROWS:
                text += f", first {MAX_NICK_ROWS} shown"
        self.nick_status.configure(
            text=text,
            foreground=colors.content.warning if rows else colors.content.text,
        )

    # word tester

    def _mark(self, tag: str, pattern: str, sample: str) -> bool:
        """Mark where pattern matches the sample; True if it does."""
        matches = find_all_matches(pattern, sample)
        for start, end in matches:
            self.sample_text.tag_add(tag, f"1.0+{start}c", f"1.0+{end}c")
        return bool(matches)

    def check_word_pattern(self):
        """
        Mark what the blocked words find in the sample, and what the
        pattern being tested finds, in a stronger color on top.
        """
        pattern = self.pattern_var.get()
        sample = self.sample()
        for tag in (MATCH_TAG, PATTERN_TAG):
            self.sample_text.tag_remove(tag, "1.0", END)
        colors = self.pysaic_config.colors
        if not sample:
            self.word_status.configure(
                text="Type a message to test.", foreground=colors.content.text
            )
            return

        blocked_words = list(self.pysaic_config.blocked_words)
        blocked_by = [
            word
            for word in blocked_words
            if self._mark(MATCH_TAG, word, sample)
        ]
        if not blocked_words:
            now = "Not blocked by current patterns."
        elif blocked_by:
            now = "Blocked now by: " + ", ".join(blocked_by)
        else:
            now = "Not blocked by any word now."

        lines = [now]
        pattern_matches = False
        if pattern:
            pattern_matches = self._mark(PATTERN_TAG, pattern, sample)
            lines.insert(
                0,
                (
                    f"{pattern} matches: this message would be blocked."
                    if pattern_matches
                    else f"{pattern} doesn't match."
                ),
            )
        self.word_status.configure(
            text="\n".join(lines),
            foreground=(
                colors.content.warning
                if blocked_by or pattern_matches
                else colors.content.text
            ),
        )

    def close(self):
        self.window.destroy()

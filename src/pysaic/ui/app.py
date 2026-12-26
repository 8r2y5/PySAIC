import ctypes
import logging
import os
import re
from asyncio import Queue
from functools import partial
from pathlib import Path
from tkinter import (
    END,
    INSERT,
    Button,
    Entry,
    Frame,
    Label,
    OptionMenu,
    StringVar,
    TclError,
    Text,
    Tk,
    Toplevel,
)
from tkinter.ttk import Scrollbar

from winotify import Notification, audio

from pysaic.config import Config
from pysaic.entities import AppEvent, IncomingEvent
from pysaic.enums import AppEventEnum
from pysaic.history.types import HistoryRow, MessageType
from pysaic.settings import APP_IDENTITY, DEBUG
from pysaic.state import State
from pysaic.ui.block_list_window import BlockListWindow
from pysaic.ui.bounty_prices_window import BountyPricesWindow
from pysaic.ui.bounty_rules_window import BountyRulesWindow
from pysaic.ui.constants import WM_DELETE_WINDOW
from pysaic.ui.history.export_window import (
    SCOPE_SEARCH,
    ExportWindow,
    entries_from_chat,
)
from pysaic.ui.history.interactions import ChatInteractions
from pysaic.ui.history.renderer import (
    ChatLine,
    clear_messages,
    prepend_messages,
    render_messages,
    row_to_line,
)
from pysaic.ui.history.scrollback import Scrollback
from pysaic.ui.history.search_panel import HistorySearchPanel
from pysaic.ui.history.window import leave_history_window, show_history_window
from pysaic.ui.options import Options
from pysaic.ui.tabbed_chat import TabbedChat
from pysaic.ui.utils import (
    ContentFrame,
    UserListText,
    apply_color_tags_to_text,
    update_style,
)
from pysaic.use_cases.ui.input_mode import (
    MAX_NICK_LENGTH,
    InputModeAction,
    InputModeCommand,
    is_valid_nick,
    mode_command_on_space,
    parse_input_mode_command,
    prefix_text,
)
from pysaic.use_cases.ui.utils import enable_disable

logger = logging.getLogger(__name__)

WIDTH = 1080
HEIGHT = 550

MIN_WIDTH = 400
MIN_HEIGHT = 300
USER_LIST_MIN_WIDTH = 210
SEARCH_PANEL_MIN_WIDTH = 330
# messages shown before and after a search result picked in the panel
CONTEXT_AROUND = 50

TK_BREAK = "break"
# PowerShell also ends a string at curly double quotes
POWERSHELL_SPECIAL_REGEXP = re.compile('[`$"\u201c\u201d\u201e]')

PATH = Path(os.path.abspath(os.path.dirname(__file__)))
# a nick being typed at the cursor: letters, digits and the other characters
# IRC allows in nicks ([ ] \ ` ^ { | } -), so "Anatoli-[DCSF]" is one word
AUTO_COMPLETE_REGEXP = re.compile(r"(@)?([\w\[\]\\`^{|}-]+)$")
DELETION_STOP_CHARS = {" ", ",", ".", ":", ";", "@", "!", "(", ")"}


class AltFontSize:
    def __init__(self, widget, delta):
        self.widget = widget
        self.delta = delta

    def config(self, **kwargs):
        if "font" in kwargs:
            font = kwargs["font"]
            if isinstance(font, (list, tuple)) and len(font) > 1:
                font = (font[0], max(font[1] + self.delta, 9))
                kwargs["font"] = font

        self.widget.config(**kwargs)


def escape_popup_text(text: str) -> str:
    """winotify pastes the text into a PowerShell script, so a message with
    $(command) in it would run that command."""
    return POWERSHELL_SPECIAL_REGEXP.sub(
        r"`\g<0>", text.replace("]]>", "]] >")
    )


class App(Tk):
    @property
    def is_focused(self) -> bool:
        return bool(self.focus_get())

    @property
    def should_show_popups(self) -> bool:
        return (
            self.pysaic_config.pop_up_on_ping
            and not self.is_focused
            and self.pysaic_state.is_game_running is not True
        )

    @property
    def messages_list(self):
        return self.tabbed_chat.get_tab("main").messages_list

    @property
    def hyperlinks(self):
        return self.tabbed_chat.get_tab("main").hyperlinks

    def __init__(
        self,
        state: State,
        config: Config,
        incoming_queue: Queue,
        outgoing_queue: Queue,
    ):
        ctypes.windll.gdi32.AddFontResourceExW(
            str(PATH / "JetBrainsMono-Regular.ttf"), 0x10, 0
        )
        super().__init__()
        self.pysaic_config = config
        self.pysaic_state = state
        self.title(APP_IDENTITY)
        self.minsize(MIN_WIDTH + 210, MIN_HEIGHT + 32)
        # self.resizable(False, False)
        self.protocol(WM_DELETE_WINDOW, self.on_close)
        self.incoming_queue = incoming_queue
        self.outgoing_queue = outgoing_queue
        self.create_widgets()
        update_style(self, config)
        # self.after(250, self.process_incoming_events)
        self.icon_path = PATH / "pysaic_icon.ico"
        self.iconbitmap(self.icon_path)
        self.disable_input()
        self._options_window: None | Options = None
        self.tabbed_chat.on_tab_created = self.load_tab_history
        self.load_tab_history("main", self.tabbed_chat.get_tab("main"))
        # the Say / whisper prefix follows the open tab
        self.tabbed_chat.notebook.bind(
            "<<NotebookTabChanged>>", self.update_input_mode, add="+"
        )
        self.update_input_mode()
        self.bind_all("<Control-f>", self._open_find_bar)
        # Ctrl+Shift+F
        self.bind_all("<Control-F>", self._open_search_shortcut)

    def on_close(self):
        self.pysaic_state.shutting_down.set()
        self.destroy()
        self.outgoing_queue.put_nowait(None)
        self.incoming_queue.put_nowait(None)

    def history_channel(self, tab_id: str) -> str:
        """Where a tab's messages are stored: the channel or the nick."""
        if tab_id == "main":
            return self.pysaic_config.server.previous_channel
        return tab_id

    def _lines(self, rows: list[HistoryRow]) -> list:
        return [
            row_to_line(
                row, self.pysaic_state.nick, self.pysaic_state.chat_users
            )
            for row in rows
        ]

    def _older_page_loader(self, channel: str):
        history = self.pysaic_state.history
        page_size = self.pysaic_config.history_initial_messages

        def load_page(before):
            older = history.older_than(channel, before, page_size)
            return self._lines(older), (older[0].id if older else before)

        return load_page

    def load_tab_history(self, tab_id: str, tab):
        """
        Show the latest stored messages in a freshly opened tab and let the
        user scroll further back.
        """
        self._attach_interactions(tab)
        history = self.pysaic_state.history
        channel = self.history_channel(tab_id)
        page_size = self.pysaic_config.history_initial_messages
        rows = history.recent(channel, page_size)
        before_id = rows[0].id if rows else history.next_message_id()
        if rows:
            render_messages(
                tab.messages_list,
                tab.hyperlinks,
                self._lines(rows),
                divider_before_first=True,
            )

        tab.scrollback = Scrollback(
            tab.messages_list,
            lambda lines: prepend_messages(
                tab.messages_list, tab.hyperlinks, lines
            ),
            self._older_page_loader(channel),
            before_id,
        )

    def _attach_interactions(self, tab):
        if getattr(tab, "interactions", None) is not None:
            return
        tab.interactions = ChatInteractions(
            tab.messages_list,
            self.pysaic_config,
            self._identity_info,
            on_filter_author=lambda author: self.open_search(author=author),
            more_items=[("Export chat…", self.open_export)],
        )

    def _identity_info(self, nick, username=None, host=None):
        return self.pysaic_state.history.identity_info(nick, username, host)

    # history search (Ctrl+Shift+F)

    def _open_search_shortcut(self, event):
        if event.widget.winfo_toplevel() is not self:
            return None
        self.open_search()
        return TK_BREAK

    def open_search(self, author: str | None = None):
        """Show the history search where the user list is."""
        if self.search_panel is None:
            self.search_panel = HistorySearchPanel(
                self.right_bottom_frame,
                self.pysaic_config,
                history_provider=lambda: self.pysaic_state.history,
                current_channel=lambda: self.history_channel(
                    self.tabbed_chat.get_current_tab_id()
                ),
                own_nick=lambda: self.pysaic_state.nick,
                identity_lookup=self._identity_info,
                on_show_in_chat=self.show_in_chat,
                on_close=self.close_search,
                on_export=lambda: self.open_export(scope=SCOPE_SEARCH),
            )
        if not self.search_panel.winfo_ismapped():
            self.users_list.pack_forget()
            self.users_list_scroll.pack_forget()
            self.search_panel.pack(side="left", expand=True, fill="both")
            self.main_frame.columnconfigure(1, minsize=SEARCH_PANEL_MIN_WIDTH)
        self.search_panel.open(author=author)

    def close_search(self):
        """Bring the user list back."""
        if self.search_panel is None:
            return
        self.search_panel.pack_forget()
        self.users_list.pack(side="left", expand=True, fill="both")
        self.users_list_scroll.pack(side="left", fill="y")
        self.main_frame.columnconfigure(1, minsize=USER_LIST_MIN_WIDTH)
        self.input_message.focus_set()

    # export (button, right-click menu, /export)

    def open_export(
        self, scope: str | None = None, export_format: str | None = None
    ):
        """Open the export window (or bring the open one to the front)."""
        if self.export_window is not None:
            try:
                if self.export_window.window.winfo_exists():
                    self.export_window.window.lift()
                    self.export_window.window.focus_set()
                    return
            except TclError:
                pass
        tab_id = self.tabbed_chat.get_current_tab_id()
        tab = self.tabbed_chat.get_tab(tab_id)
        tab_name = "Main" if tab_id == "main" else tab_id
        search_filter = (
            self.search_panel.last_filter if self.search_panel else None
        )
        self.export_window = ExportWindow(
            self,
            self.pysaic_config,
            history_provider=lambda: self.pysaic_state.history,
            own_nick=lambda: self.pysaic_state.nick,
            tab_name=tab_name,
            tab_entries=lambda: entries_from_chat(tab.messages_list),
            search_filter=search_filter,
            scope=scope,
            export_format=export_format,
        )

    def open_block_list(self):
        """Open the block list (or refresh and bring the open one forward)."""
        if self._block_list_open():
            self.block_list_window.refresh()
            self.block_list_window.window.lift()
            self.block_list_window.window.focus_set()
            return
        self.block_list_window = BlockListWindow(
            self,
            self.pysaic_config,
            known_identities=lambda: (
                self.pysaic_state.history.known_identities()
            ),
            suggest_nicks=lambda prefix, limit: (
                self.pysaic_state.history.author_suggestions(prefix, limit)
            ),
            run_command=lambda command: self._queue_input(f"/{command}", ""),
        )

    def open_bounty_rules(self):
        """Open the bounty rules (or bring the open window forward)."""
        if self._window_open(self.bounty_rules_window):
            self.bounty_rules_window.window.lift()
            self.bounty_rules_window.window.focus_set()
            return
        self.bounty_rules_window = BountyRulesWindow(
            self,
            self.pysaic_config,
            save_config=self.pysaic_config.save_config,
            known_identities=lambda: (
                self.pysaic_state.history.known_identities()
            ),
            suggest_nicks=lambda prefix, limit: (
                self.pysaic_state.history.author_suggestions(prefix, limit)
            ),
            open_prices=self.open_bounty_prices,
        )

    def open_bounty_prices(self, base_price: int | None = None):
        """Open the bounty prices (a new one, so a Price preview from a rule
        shows that rule's base price)."""
        if self._window_open(self.bounty_prices_window):
            self.bounty_prices_window.close()
        self.bounty_prices_window = BountyPricesWindow(
            self,
            self.pysaic_config,
            save_config=self.pysaic_config.save_config,
            player=self._bounty_player,
            base_price=base_price,
        )

    def _bounty_player(self):
        """My game's rank, reputation, real faction and the factions'
        relations to me for the price preview, None while it is away."""
        state = self.pysaic_state
        if not state.is_game_running:
            return None
        info = state.bounty_info
        return (
            state.player.rank,
            state.player.reputation,
            info.base_faction if info is not None else None,
            dict(info.standings) if info is not None else {},
        )

    def refresh_block_list(self):
        """After /block or /blockword changed the lists."""
        if self._block_list_open():
            self.block_list_window.refresh()

    def _tab_for_row(self, row: HistoryRow) -> tuple[str, object]:
        """The chat tab a stored message belongs in (opened if needed)."""
        if row.msg_type != MessageType.pm:
            return "main", self.tabbed_chat.get_tab("main")
        partner = row.channel
        if row.nick and row.nick != self.pysaic_state.nick:
            partner = row.nick  # keeps the nick's capital letters
        return self.direct_message_tab(partner)

    def direct_message_tab(self, partner: str) -> tuple[str, object]:
        """The private chat tab with partner (opened if needed)."""
        for tab_id in self.tabbed_chat.tabs:
            if tab_id != "main" and tab_id.lower() == partner.lower():
                return tab_id, self.tabbed_chat.get_tab(tab_id)
        partner = self.pysaic_state.chat_users.listed_nick(partner)
        tab, _ = self.tabbed_chat.add_tab(partner, partner, is_app_tab=True)
        return partner, tab

    def show_in_chat(self, row: HistoryRow):
        """Show a search result with the messages around it in its tab."""
        history = self.pysaic_state.history
        rows = history.context(row.id, CONTEXT_AROUND)
        target = next(
            (index for index, item in enumerate(rows) if item.id == row.id),
            None,
        )
        if target is None:
            return
        tab_id, tab = self._tab_for_row(row)
        self.tabbed_chat.notebook.select(tab)
        channel = row.channel
        page_size = self.pysaic_config.history_initial_messages

        def load_newer(after):
            newer = history.newer_than(channel, after, page_size)
            newest = newer[-1].id if newer else after
            return self._lines(newer), newest, len(newer) < page_size

        def append(lines):
            render_messages(
                tab.messages_list,
                tab.hyperlinks,
                lines,
                tail=False,
                from_history=True,
            )

        scrollback = Scrollback(
            tab.messages_list,
            lambda lines: prepend_messages(
                tab.messages_list, tab.hyperlinks, lines
            ),
            self._older_page_loader(channel),
            rows[0].id,
            append=append,
            load_newer_page=load_newer,
            after_id=rows[-1].id,
            on_reached_present=lambda: leave_history_window(tab),
        )
        show_history_window(
            tab,
            self._lines(rows),
            target,
            scrollback,
            back_to_present=lambda: self._back_to_present(tab_id, tab),
        )

    def reload_main_tab(self):
        """Show the stored messages of the channel we just switched to."""
        self._back_to_present("main", self.tabbed_chat.get_tab("main"))

    def _back_to_present(self, tab_id: str, tab):
        leave_history_window(tab)
        clear_messages(tab.messages_list)
        self.load_tab_history(tab_id, tab)
        tab.find_bar.text_changed()

    def _open_find_bar(self, event):
        if event.widget.winfo_toplevel() is not self:
            return None
        tab = self.tabbed_chat.get_tab(self.tabbed_chat.get_current_tab_id())
        if tab is not None:
            tab.open_find()
        return TK_BREAK

    def lift_and_focus(self):
        # makes app light up on the taskbar
        self.lift()

        # bring window to the front, this actually lifts it above all other windows
        self.attributes("-topmost", True)

        # disable topmost so other windows can be focused later
        self.after_idle(self.attributes, "-topmost", False)

        # focus on input bar, making it ready for typing
        self.focus_force()

    def create_widgets(self):
        self.configure(background=self.pysaic_config.colors.background.app)
        self.main_frame = Frame(
            self, background=self.pysaic_config.colors.background.app
        )
        self.main_frame.pack(expand=True, fill="both", pady=(1, 0))

        self._configure_grid()
        self._prepare_left_frame()
        self._prepare_right_frame()
        self._prepare_bottom_frame()

        self._update_fonts_on_widgets()
        self.set_color_tags()
        if DEBUG:
            self._create_irc_window()

    def show_chat_lines(self, lines: list[ChatLine]):
        """Adds lines at the bottom of the main chat."""
        render_messages(self.messages_list, self.hyperlinks, lines)

    def scroll_chat_to_end(self):
        self.messages_list.see(END)

    def append_irc_log(self, line: str):
        """Adds a line to the raw IRC window (only exists in DEBUG)."""
        with enable_disable(self.irc_messages_list):
            self.irc_messages_list.insert(END, line, ["Text"])

    def disable_input(self):
        self._set_input_state("disabled")

    def enable_input(self):
        self._set_input_state("normal")

    def _prepare_left_frame(self):
        left_frame = Frame(
            self.main_frame,
            background=self.pysaic_config.colors.background.app,
        )
        left_frame.grid(
            row=0,
            column=0,
            sticky="nsew",
            padx=(4, 1),
            pady=3,
        )
        left_frame.columnconfigure(0, weight=1)
        left_frame.rowconfigure(0, weight=1)

        self.tabbed_chat = TabbedChat(left_frame, self.pysaic_config)
        self.tabbed_chat.grid(row=0, column=0, sticky="nsew")

    def _prepare_right_frame(self):
        right_frame = Frame(
            self.main_frame,
            background=self.pysaic_config.colors.background.app,
        )
        right_frame.grid(
            row=0,
            column=1,
            sticky="nsew",
            padx=(0, 3),
            pady=3,
        )
        right_top_frame = Frame(
            right_frame, background=self.pysaic_config.colors.background.app
        )
        right_top_frame.pack(fill="x")
        right_bottom_frame = Frame(
            right_frame, background=self.pysaic_config.colors.background.app
        )
        right_bottom_frame.pack(fill="both", expand=True, pady=(0, 2))
        # the user list and the history search take turns in here
        self.right_bottom_frame = right_bottom_frame
        self.search_panel: HistorySearchPanel | None = None
        self.export_window: ExportWindow | None = None
        self.block_list_window: BlockListWindow | None = None
        self.bounty_rules_window: BountyRulesWindow | None = None
        self.bounty_prices_window: BountyPricesWindow | None = None

        channels_and_option_section = Frame(
            right_top_frame,
            background=self.pysaic_config.colors.background.app,
        )
        channels_and_option_section.columnconfigure(0, weight=1)
        channels_and_option_section.columnconfigure(1, weight=1, minsize=10)
        irc_channels_to_name_map = {
            channel.name: channel.description
            for channel in self.pysaic_config.server.channels
        }
        name_to_irc_channels_map = {
            channel.description: channel.name
            for channel in self.pysaic_config.server.channels
        }
        selected_channel = StringVar(
            value=irc_channels_to_name_map[
                self.pysaic_config.server.previous_channel
            ],
        )
        self.channels_dropbox = OptionMenu(
            channels_and_option_section,
            selected_channel,
            *[
                channel.description
                for channel in self.pysaic_config.server.channels
            ],
            command=lambda _: self.incoming_queue.put_nowait(
                IncomingEvent(
                    author="",
                    target="",
                    event=AppEvent(
                        what=AppEventEnum.CHANGE_CHANNEL,
                        payload=name_to_irc_channels_map[
                            selected_channel.get()
                        ],
                    ),
                )
            ),
        )
        selected_channel.set(
            irc_channels_to_name_map[
                self.pysaic_config.server.previous_channel
            ]
        )
        self.channels_dropbox.config(
            bg=self.pysaic_config.colors.background.app,
            fg=self.pysaic_config.colors.content.text,
            activebackground=self.pysaic_config.colors.background.app,
            activeforeground=self.pysaic_config.colors.content.text,
            highlightbackground=self.pysaic_config.colors.background.app,
            highlightcolor=self.pysaic_config.colors.background.app,
            highlightthickness=0,
            width=22,
        )
        self.channels_dropbox["menu"].config(
            bg=self.pysaic_config.colors.background.app,
            fg=self.pysaic_config.colors.content.text,
            activebackground=self.pysaic_config.colors.background.active_background,
            activeforeground=self.pysaic_config.colors.background.active_foreground,
            relief="flat",
            borderwidth=1,
            activeborderwidth=1,
            selectcolor=self.pysaic_config.colors.background.app,
        )
        self.channels_dropbox.grid(row=0, column=0, sticky="ew", pady=(0, 2))

        self.options_button = Button(
            channels_and_option_section,
            text="Options",
            command=self._spawn_options,
            background=self.pysaic_config.colors.background.app,
            foreground=self.pysaic_config.colors.content.text,
            width=10,
        )
        self.options_button.grid(row=0, column=1, sticky="ew", padx=(5, 0))

        channels_and_option_section.pack(side="left", fill="x")

        self.users_list_scroll = Scrollbar(
            right_bottom_frame,
        )
        self.users_list = UserListText(
            right_bottom_frame,
            pysaic_state=self.pysaic_state,
            pysaic_config=self.pysaic_config,
            yscrollcommand=self.users_list_scroll.set,
            width=22,
            background=self.pysaic_config.colors.background.content,
        )
        self.users_list.pack(side="left", expand=True, fill="both")
        self.users_list_scroll.config(command=self.users_list.yview)
        self.users_list_scroll.pack(side="left", fill="y")

    def _prepare_bottom_frame(self):
        self.bottom_frame = Frame(
            self.main_frame,
            background=self.pysaic_config.colors.background.app,
        )
        self.bottom_frame.grid(
            row=1,
            column=0,
            columnspan=2,
            sticky="nsew",
            pady=(2, 1),
            padx=(3, 0),
        )
        # the "[Say]" / "[nick]" prefix and the entry share one box, so the
        # prefix reads as the start of the input line
        self.input_box = ContentFrame(
            self.bottom_frame,
            background=self.pysaic_config.colors.background.content,
            relief="sunken",
            borderwidth=1,
        )
        self.input_box.pack(
            expand=True, fill="both", side="left", padx=3, pady=(0, 3)
        )
        self.input_mode_label = Label(
            self.input_box,
            background=self.pysaic_config.colors.background.content,
            borderwidth=0,
            padx=2,
        )
        self.input_mode_label.pack(side="left", fill="y")
        self.input_message = Entry(
            self.input_box,
            background=self.pysaic_config.colors.background.content,
            foreground=self.pysaic_config.colors.content.text,
            disabledbackground=self.pysaic_config.colors.background.app,
            insertbackground=self.pysaic_config.colors.content.text,
            borderwidth=0,
            highlightthickness=0,
        )
        self.input_message.pack(expand=True, fill="both", side="left")
        input_function = partial(
            self._send_message, input_entry=self.input_message
        )
        self.input_message.bind("<Return>", input_function)
        self.send_button = Button(
            self.bottom_frame,
            text="Send",
            command=input_function,
            foreground=self.pysaic_config.colors.content.text,
            background=self.pysaic_config.colors.background.app,
        )
        self.input_message.bind("<Tab>", self._nick_auto_complete)
        self.input_message.bind("<space>", self._switch_input_mode_on_space)
        self.input_message.bind(
            "<Control-Key-A>",
            lambda _: self.input_message.select_range(0, "end"),
        )
        self.input_message.bind(
            "<Control-BackSpace>", self._delete_till_previous_word
        )

        self.send_button.pack(side="left", padx=3, pady=(0, 3), fill="both")

    def show_popup(self, title: str, message: str):
        logger.info("Showing popup: %r: %r", title, message)
        toast = Notification(
            app_id="PySAIC",
            title=escape_popup_text(title),
            msg=escape_popup_text(message),
            duration="long",
            icon=str(self.icon_path),
            launch="pysaic://open",
        )
        logger.debug(
            "Popup sound is set to %r", self.pysaic_config.pop_up_sound
        )
        if self.pysaic_config.pop_up_sound:
            logger.debug("Playing popup sound")
            toast.set_audio(audio.Default, loop=False)

        toast.show()

    def _nick_auto_complete(self, _event):
        self.input_message.focus_set()
        cursor_position = self.input_message.index(INSERT)
        text_before_cursor = self.input_message.get()[:cursor_position]

        match = AUTO_COMPLETE_REGEXP.search(text_before_cursor)
        if not match:
            return TK_BREAK

        prefix, partial_nick = match.groups()
        start_pos = match.start()

        if len(partial_nick) < 2:
            return TK_BREAK

        users = sorted(self.pysaic_state.chat_users.keys())

        if partial_nick in users:
            found_user = self._cycle_through_users(users, partial_nick)
        else:
            found_user = next(
                (
                    user
                    for user in users
                    if user.lower().startswith(partial_nick.lower())
                ),
                None,
            )

        if found_user:
            completion = f"@{found_user}" if prefix else found_user

            self.input_message.delete(start_pos, cursor_position)
            self.input_message.insert(start_pos, completion)

        return TK_BREAK

    def _configure_grid(self):
        self.main_frame.rowconfigure(0, minsize=MIN_HEIGHT, weight=1)
        self.main_frame.rowconfigure(1, minsize=18, weight=0)
        # self.rowconfigure(2, minsize=18, weight=1)

        self.main_frame.columnconfigure(0, minsize=MIN_WIDTH, weight=8)
        self.main_frame.columnconfigure(
            1, minsize=USER_LIST_MIN_WIDTH, weight=1
        )
        # self.columnconfigure(1, minsize=10, weight=0)

    def _send_message(self, *_args, input_entry):
        content = input_entry.get().replace("\n", "").strip(" ")
        if not content:
            return

        input_mode_command = parse_input_mode_command(content)
        if input_mode_command is not None:
            input_entry.delete(0, "end")
            self._switch_input_mode(input_mode_command)
            return

        target = self.tabbed_chat.get_current_tab_id()
        if target == "main":
            target = ""
        self._queue_input(content, target)
        input_entry.delete(0, "end")

    def _switch_input_mode(self, command: InputModeCommand):
        match command.action:
            case InputModeAction.SAY:
                self._start_say(command.message)
            case InputModeAction.WHISPER:
                self._start_whisper(command.nick, command.message)
            case InputModeAction.REPLY:
                self._start_reply(command.message)
            case InputModeAction.BAD_NICK:
                self._refuse_whisper_nick()

    def _start_say(self, message: str):
        """/s: back to the channel (Main tab), sending message if given."""
        self.tabbed_chat.notebook.select(self.tabbed_chat.get_tab("main"))
        self.update_input_mode()
        if message:
            self._queue_input(message, "")

    def _start_whisper(self, nick: str, message: str):
        """/w nick: whisper nick (their private tab), sending message if given."""
        tab_id, tab = self.direct_message_tab(nick)
        self.tabbed_chat.notebook.select(tab)
        self.update_input_mode()
        if message:
            self._queue_input(message, tab_id)

    def _switch_input_mode_on_space(self, _event):
        """Typing "/w Popov" or "/s" and then space switches right away."""
        text = self.input_message.get()
        if self.input_message.index(INSERT) != len(text):
            return None
        command = mode_command_on_space(text)
        if command is None:
            return None
        self.input_message.delete(0, "end")
        self._switch_input_mode(command)
        return TK_BREAK

    def _start_reply(self, message: str):
        """/r: whisper the last private chat partner, like /reply does."""
        nick = self.pysaic_state.last_private_message_from
        if not isinstance(nick, str) or not is_valid_nick(nick):
            # nobody yet: the /reply command explains that
            self._queue_input(f"/r {message}".strip(), "")
            return
        self._start_whisper(nick, message)

    def _refuse_whisper_nick(self):
        self.incoming_queue.put_nowait(
            IncomingEvent.create_warning_event(
                "Whisper needs a valid nick: letters, digits and"
                f" [ ] \\ ` _ ^ {{ | }} - only, up to {MAX_NICK_LENGTH} characters."
            )
        )

    def update_input_mode(self, _event=None):
        """Shows "[Say]" or "[<nick>]" at the start of the chat input."""
        tab_id = self.tabbed_chat.get_current_tab_id()
        whisper_target = None if tab_id == "main" else tab_id
        colors = self.pysaic_config.colors
        # same background as the entry, disabled one included
        background = (
            colors.background.app
            if str(self.input_message.cget("state")) == "disabled"
            else colors.background.content
        )
        self.input_box.config(background=background)
        self.input_mode_label.config(
            text=prefix_text(whisper_target),
            foreground=(
                colors.content.direct_message
                if whisper_target
                else colors.content.text
            ),
            background=background,
            font=self.input_message.cget("font"),
        )

    def _queue_input(self, content: str, target: str):
        """Sends a command, or a message to target ("" = the channel)."""
        if content.startswith("/"):
            app_event = AppEvent(
                what=AppEventEnum.COMMAND, payload=content[1:]
            )
        else:
            app_event = AppEvent(
                what=AppEventEnum.OUR_MESSAGE,
                payload={"content": content, "target": target},
            )
        self.incoming_queue.put_nowait(
            IncomingEvent(
                author="",
                target="",
                event=app_event,
            )
        )

    def _cycle_through_users(self, users, current_nick) -> str:
        try:
            current_index = users.index(current_nick)
            next_index = (current_index + 1) % len(users)
            return users[next_index]
        except ValueError:
            return next(iter(users), "")

    def _delete_till_previous_word(self, _):
        cursor_position = self.input_message.index("insert")
        text = self.input_message.get()
        if cursor_position == 0:
            return TK_BREAK

        # if the character before the cursor is a stop char just delete it
        if text[cursor_position - 1] in DELETION_STOP_CHARS:
            self.input_message.delete(cursor_position - 1, cursor_position)
            return TK_BREAK

        substring = text[:cursor_position]

        last_stop_index = -1
        for char in DELETION_STOP_CHARS:
            index = substring.rfind(char)
            if index > last_stop_index:
                last_stop_index = index

        delete_start = last_stop_index + 1

        self.input_message.delete(delete_start, cursor_position)
        return TK_BREAK

    # noinspection PyTypeChecker
    def _set_input_state(self, value: str):
        self.channels_dropbox.config(state=value)
        self.input_message.config(state=value)
        self.send_button.config(state=value)
        self.update_input_mode()

    def _create_irc_window(self):
        self.irc_window = Toplevel(self)
        self.irc_window.title("IRC Window")
        self.irc_window.geometry(f"{WIDTH}x{HEIGHT}")
        self.irc_window.minsize(MIN_WIDTH, MIN_HEIGHT)
        self.irc_window.protocol(WM_DELETE_WINDOW, self.on_close)
        self.irc_window.iconbitmap(PATH / "pysaic_icon.ico")
        self.irc_window.configure(
            background=self.pysaic_config.colors.background.app
        )
        self.irc_messages_list = Text(
            self.irc_window,
            background=self.pysaic_config.colors.background.content,
            wrap="word",
        )
        self.irc_messages_list.pack(expand=True, fill="both", padx=3, pady=3)
        self.irc_messages_list.tag_config(
            "Text", foreground=self.pysaic_config.colors.content.text
        )
        self.irc_messages_list.config(
            font=(self.pysaic_config.font.name, self.pysaic_config.font.size)
        )
        self.irc_messages_list.config(state="disabled")

    def _update_fonts_on_widgets(self):
        for widget in (
            self.users_list,
            AltFontSize(self.input_message, -1),
            self.input_message,
            AltFontSize(self.send_button, -1),
            AltFontSize(self.channels_dropbox, -2),
            AltFontSize(self.options_button, -2),
        ):
            widget.config(
                font=(
                    self.pysaic_config.font.name,
                    self.pysaic_config.font.size,
                )
            )
        self.update_input_mode()
        self.tabbed_chat.update_styles()

    def set_color_tags(self):
        apply_color_tags_to_text(
            self.users_list,
            self.pysaic_config.colors,
            not self.pysaic_config.font.turn_off_bold_font_username_in_list,
            self.pysaic_config.use_static_nick_color,
        )
        self.tabbed_chat.update_styles()
        if getattr(self, "search_panel", None) is not None:
            self.search_panel.apply_styles()

    def update_colors(self):
        update_style(self, self.pysaic_config)
        self.update_input_mode()
        self.tabbed_chat.update_styles()
        if self.search_panel is not None:
            self.search_panel.apply_styles()
        if self._block_list_open():
            self.block_list_window.apply_styles()
        if self._window_open(self.bounty_rules_window):
            self.bounty_rules_window.apply_styles()
        if self._window_open(self.bounty_prices_window):
            self.bounty_prices_window.apply_styles()
        if self._options_window:
            self._options_window.update_colors()

    def _block_list_open(self) -> bool:
        return self._window_open(self.block_list_window)

    @staticmethod
    def _window_open(child) -> bool:
        try:
            return child is not None and bool(child.window.winfo_exists())
        except TclError:
            return False

    def _spawn_options(self):
        self._options_window = Options(self.pysaic_config, self)
        self._options_window.main()

    def options_closed(self):
        """The Options window is gone, so colour updates must skip it."""
        self._options_window = None

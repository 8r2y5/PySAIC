import logging
from tkinter import Frame, Menu
from tkinter.ttk import Notebook, Scrollbar

from pysaic.config import Config
from pysaic.ui.history.find_bar import FindBar
from pysaic.ui.history.renderer import LINES_ADDED_CALLBACK, is_at_bottom
from pysaic.ui.history.scrollback import JumpToPresentButton, Scrollback
from pysaic.ui.hyper_links import HyperlinkManager
from pysaic.ui.utils import MessagesListText, apply_color_tags_to_text

logger = logging.getLogger(__name__)


class ChatTab(Frame):
    def __init__(self, master, pysaic_config: Config, *args, **kwargs):
        super().__init__(master, *args, **kwargs)
        self.pysaic_config = pysaic_config
        self.columnconfigure(0, weight=1)
        self.columnconfigure(1, weight=0, minsize=16)
        self.rowconfigure(0, weight=1)
        self.configure(background=self.pysaic_config.colors.background.app)

        self.chat_scroll = Scrollbar(self)
        self.messages_list = MessagesListText(
            self,
            yscrollcommand=self._on_view_changed,
            background=self.pysaic_config.colors.background.content,
            wrap="word",
        )
        self.messages_list.grid(row=0, column=0, sticky="nsew")
        self.chat_scroll.config(command=self._on_scrollbar)
        self.chat_scroll.grid(row=0, column=1, sticky="ns")
        self.hyperlinks = HyperlinkManager(self.messages_list)

        # set by the app once it knows where this tab's history lives
        self.scrollback: Scrollback | None = None
        self.jump_button = JumpToPresentButton(self, self.messages_list)
        self.find_bar = FindBar(
            self,
            self.messages_list,
            self.pysaic_config.colors,
            font=(
                self.pysaic_config.font.name,
                self.pysaic_config.font.size - 1,
            ),
        )
        self.find_bar.grid(row=1, column=0, columnspan=2, sticky="ew")
        self.find_bar.grid_remove()
        self.find_bar.on_close = self.messages_list.focus_set
        setattr(self.messages_list, LINES_ADDED_CALLBACK, self.lines_added)

        for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
            self.messages_list.bind(sequence, self._on_wheel, add="+")
        self.messages_list.bind("<Prior>", self._on_scrolled_up, add="+")
        self.messages_list.bind(
            "<Control-Home>", self._on_scrolled_up, add="+"
        )
        self.messages_list.bind("<Next>", self._on_scrolled_down, add="+")
        self.messages_list.bind(
            "<Control-End>", self._on_scrolled_down, add="+"
        )

        self.apply_styles()

    def _on_view_changed(self, first, last):
        self.chat_scroll.set(first, last)
        self.jump_button.view_changed()

    def _on_scrollbar(self, *args):
        self.messages_list.yview(*args)
        self._on_scrolled_up()
        self._on_scrolled_down()

    def _on_wheel(self, event):
        delta = getattr(event, "delta", 0)
        if event.num == 4 or delta > 0:
            self._on_scrolled_up()
        elif event.num == 5 or delta < 0:
            self._on_scrolled_down()

    def _on_scrolled_down(self, _event=None):
        self.after_idle(self._load_newer_if_at_bottom)

    def _load_newer_if_at_bottom(self):
        if self.scrollback is None or self.scrollback.after_id is None:
            return
        if is_at_bottom(self.messages_list) and self.scrollback.load_newer():
            self.find_bar.text_changed()

    def _on_scrolled_up(self, _event=None):
        # after Tk has applied the scroll
        self.after_idle(self._load_older_if_at_top)

    def _load_older_if_at_top(self):
        if self.scrollback is None:
            return
        if self.scrollback.at_top() and self.scrollback.load_older():
            self.find_bar.text_changed()

    def open_find(self):
        self.find_bar.open()

    def lines_added(self):
        """New messages were appended at the bottom."""
        self.find_bar.text_changed()

    def apply_styles(self):
        self.messages_list.configure(
            background=self.pysaic_config.colors.background.content,
            font=(self.pysaic_config.font.name, self.pysaic_config.font.size),
        )
        apply_color_tags_to_text(
            self.messages_list,
            self.pysaic_config.colors,
            bold_font=not self.pysaic_config.font.turn_off_bold_font_username_in_chat,
            own_above_faction=self.pysaic_config.use_static_nick_color,
        )
        colors = self.pysaic_config.colors
        font = (self.pysaic_config.font.name, self.pysaic_config.font.size - 1)
        self.jump_button.config(
            background=colors.background.active_background,
            foreground=colors.background.active_foreground,
            activebackground=colors.background.in_between,
            activeforeground=colors.content.text,
            font=font,
        )


class TabbedChat(Frame):
    def __init__(self, master, pysaic_config: Config, *args, **kwargs):
        super().__init__(master, *args, **kwargs)
        self.pysaic_config = pysaic_config
        self.notebook = Notebook(self)
        self.notebook.pack(fill="both", expand=True)
        self.configure(background=self.pysaic_config.colors.background.app)

        self.tabs = {}
        # called with (tab_id, tab) when a new tab opens, e.g. to show its
        # history; "main" exists before anyone can set it
        self.on_tab_created = None
        self.add_tab("main", "Main")

        self.notebook.bind("<Button-3>", self.show_context_menu)
        self.notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self.context_menu = Menu(
            self,
            tearoff=0,
            background=self.pysaic_config.colors.background.app,
            foreground=self.pysaic_config.colors.content.text,
        )
        self.context_menu.add_command(
            label="Close Tab", command=self.close_current_tab
        )

    def _open_tab_id(self, tab_id: str) -> str:
        """The player's open private tab, however their nick was typed."""
        for open_tab_id in self.tabs:
            if open_tab_id != "main" and open_tab_id.lower() == tab_id.lower():
                return open_tab_id
        return tab_id

    def add_tab(
        self, tab_id: str, title: str, is_app_tab: bool = False
    ) -> tuple[ChatTab, bool]:
        tab_id = self._open_tab_id(tab_id)
        if tab_id in self.tabs:
            return (self.tabs[tab_id]["widget"], False)

        tab = ChatTab(self.notebook, self.pysaic_config)
        self.notebook.add(tab, text=title)
        self.tabs[tab_id] = {
            "widget": tab,
            "is_app_tab": is_app_tab,
            "original_title": title,
            "has_unread_messages": False,
        }
        self._update_tab_style(tab_id)
        if self.on_tab_created is not None:
            try:
                self.on_tab_created(tab_id, tab)
            except Exception:
                logger.exception("Could not prepare new tab %r", tab_id)
        return (tab, True)

    def get_tab(self, tab_id: str) -> ChatTab | None:
        tab_info = self.tabs.get(self._open_tab_id(tab_id))
        return tab_info["widget"] if tab_info else None

    def get_current_tab_id(self) -> str:
        current_tab_widget = self.notebook.nametowidget(self.notebook.select())
        for tab_id, tab_info in self.tabs.items():
            if tab_info["widget"] == current_tab_widget:
                return tab_id
        return "main"

    def close_tab(self, tab_id: str):
        if tab_id == "main":
            return  # Cannot close main tab

        if tab_id in self.tabs:
            self.notebook.forget(self.tabs[tab_id]["widget"])
            del self.tabs[tab_id]
            self._on_tab_changed()

    def show_context_menu(self, event):
        try:
            index = self.notebook.index(f"@{event.x},{event.y}")
            self.notebook.select(index)
            tab_id = self.get_current_tab_id()
            if tab_id != "main":
                self.context_menu.post(event.x_root, event.y_root)
        except Exception:
            pass

    def close_current_tab(self):
        tab_id = self.get_current_tab_id()
        self.close_tab(tab_id)

    def notify_new_message(self, tab_id: str):
        tab_id = self._open_tab_id(tab_id)
        if tab_id not in self.tabs:
            return

        current_selected_tab_widget = self.notebook.nametowidget(
            self.notebook.select()
        )
        tab_info = self.tabs[tab_id]

        if tab_info["widget"] != current_selected_tab_widget:
            tab_info["has_unread_messages"] = True
            self._update_tab_style(tab_id)

    def _on_tab_changed(self, _event=None):
        selected_tab_id = self.get_current_tab_id()
        if selected_tab_id in self.tabs:
            self.tabs[selected_tab_id]["has_unread_messages"] = False

        for tab_id in self.tabs:
            self._update_tab_style(tab_id)

    def _update_tab_style(self, tab_id: str):
        tab_info = self.tabs.get(tab_id)
        if not tab_info:
            return

        tab_widget = tab_info["widget"]
        original_title = tab_info["original_title"]
        has_unread_messages = tab_info["has_unread_messages"]
        current_selected_tab_widget = self.notebook.nametowidget(
            self.notebook.select()
        )

        if has_unread_messages and tab_widget != current_selected_tab_widget:
            self.notebook.tab(tab_widget, text=f"🔴 {original_title}")
        else:
            self.notebook.tab(tab_widget, text=original_title)

    def update_styles(self):
        for tab_info in self.tabs.values():
            tab_info["widget"].apply_styles()
        self._on_tab_changed()

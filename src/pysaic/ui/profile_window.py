"""
A window of named profiles (bounty rules, bounty prices).

A fixed profile bar at the top (pick, New, Rename, Delete, asked inline in
the window's own colours), one narrow column that scrolls, and a fixed
status line with Close at the bottom. The window never grows with its
content: it opens smaller than the main window and can't be shrunk past
the point where its buttons fit. The built-in Default profile is
read-only; New copies the profile on screen.

A subclass sets profiles/active and gives refresh(), _save(),
_copy_profile(), valid_name() and the name rules.
"""

from tkinter import (
    DISABLED,
    END,
    NORMAL,
    Button,
    Canvas,
    Entry,
    Frame,
    Label,
    Listbox,
    OptionMenu,
    Spinbox,
    StringVar,
    Toplevel,
)
from tkinter.ttk import Scrollbar

from pysaic.use_cases.bounty_rules import locked_seconds

DEFAULT_PROFILE = "Default"
WINDOW_SIZE = "600x500"
MIN_WIDTH, MIN_HEIGHT = 430, 330
WRAP = 380  # labels in the scrolling column


class ProfileWindow:
    max_profiles = 20
    name_rule = "up to 32 characters"

    def _open(self, parent, title: str):
        self.editing = ""  # "new", "rename", "delete" or "" when hidden
        self.window = Toplevel(parent)
        self.window.title(title)
        self.window.transient(parent)
        self.window.geometry(WINDOW_SIZE)
        self.window.minsize(MIN_WIDTH, MIN_HEIGHT)
        self.window.bind("<Escape>", lambda _event: self.close())
        self._build()

    # what a subclass gives

    def refresh(self, keep_place: bool = False):
        raise NotImplementedError

    def _save(self, message: str = ""):
        raise NotImplementedError

    def _copy_profile(self):
        raise NotImplementedError

    def valid_name(self, name) -> bool:
        raise NotImplementedError

    def _profile_deleted(self, name: str):
        """Called before a profile is dropped."""

    def _profile_renamed(self, old: str, new: str):
        """Called before a profile gets its new name."""

    @property
    def read_only(self) -> bool:
        return self.active == DEFAULT_PROFILE or self.locked

    @property
    def locked(self) -> bool:
        """I sent a squad lately: my own bounty settings can't change."""
        return locked_seconds(self.pysaic_config) > 0

    def _refresh_bar(self):
        """The profile list and which buttons work."""
        menu = self.profile_menu["menu"]
        menu.delete(0, END)
        for name in self.profiles:
            menu.add_command(
                label=name, command=lambda name=name: self.choose(name)
            )
        self.profile_var.set(self.active)
        state = DISABLED if self.read_only else NORMAL
        self.rename_button.configure(state=state)
        self.delete_button.configure(state=state)
        locked = DISABLED if self.locked else NORMAL
        self.new_button.configure(state=locked)
        self.profile_menu.configure(state=locked)

    def _top_hints(self, default_hint: str):
        """Why nothing can be changed, at the top of the column."""
        if self.locked:
            minutes = -(-locked_seconds(self.pysaic_config) // 60)
            self._hint(
                self.body,
                f"Locked for {minutes} more min: you sent a squad, so your "
                "own bounty settings stay as they are until then.",
            ).pack(anchor="w", fill="x")
        elif self.active == DEFAULT_PROFILE:
            self._hint(self.body, default_hint).pack(anchor="w", fill="x")

    def _build(self):
        """Fixed frame: profile bar, scrolling column, status and Close."""
        self.profile_var = StringVar(value=self.active)
        self.top = Frame(self.window, padx=8, pady=6)
        self.top.pack(side="top", fill="x")
        self.top_label = Label(self.top, text="Profile")
        self.top_label.pack(side="left")
        self.profile_menu = OptionMenu(self.top, self.profile_var, "")
        self.profile_menu.configure(width=14)
        self.profile_menu.pack(side="left", padx=4)
        self.new_button = Button(
            self.top, text="New", command=self.new_profile
        )
        self.rename_button = Button(
            self.top, text="Rename", command=self.rename_profile
        )
        self.delete_button = Button(
            self.top, text="Delete", command=self.delete_profile
        )
        for button in (
            self.new_button,
            self.rename_button,
            self.delete_button,
        ):
            button.pack(side="left", padx=2)
        self._build_profile_editor()

        self.bottom = Frame(self.window, padx=8, pady=6)
        self.bottom.pack(side="bottom", fill="x")
        self.close_button = Button(
            self.bottom, text="Close", command=self.close
        )
        self.close_button.pack(side="right")
        self.status = Label(
            self.bottom, text="", anchor="w", justify="left", wraplength=440
        )
        self.status.pack(side="left", fill="x", expand=True)

        middle = Frame(self.window)
        middle.pack(side="top", fill="both", expand=True)
        self.middle = middle
        self.canvas = Canvas(middle, highlightthickness=0)
        self.scrollbar = Scrollbar(
            middle, orient="vertical", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = Frame(self.canvas, padx=8, pady=4)
        self.body_item = self.canvas.create_window(
            (0, 0), window=self.body, anchor="nw"
        )
        self.body.bind("<Configure>", lambda _event: self._fit_scroll())
        self.canvas.bind("<Configure>", self._canvas_resized)
        self.window.bind("<MouseWheel>", self._wheel)
        self.window.bind("<Button-4>", lambda _event: self._scroll(-1))
        self.window.bind("<Button-5>", lambda _event: self._scroll(1))

    def _build_profile_editor(self):
        """New / Rename / Delete ask here, in the window's own colours."""
        self.profile_editor = Frame(self.window, padx=8)
        self.editor_label = Label(self.profile_editor, text="")
        self.editor_label.pack(side="top", anchor="w")
        self.name_var = StringVar()
        self.name_entry = Entry(
            self.profile_editor, textvariable=self.name_var, width=30
        )
        self.name_entry.bind("<Return>", lambda _event: self.confirm_edit())
        self.name_entry.bind("<Escape>", lambda _event: self.cancel_edit())
        self.cancel_button = Button(
            self.profile_editor, text="Cancel", command=self.cancel_edit
        )
        self.confirm_button = Button(
            self.profile_editor, text="OK", command=self.confirm_edit
        )
        self.cancel_button.pack(side="right", padx=2)
        self.confirm_button.pack(side="right", padx=2)

    def _canvas_resized(self, event):
        self.canvas.itemconfigure(self.body_item, width=event.width)
        self._fit_scroll()

    def _content_fits(self) -> bool:
        return self.body.winfo_reqheight() <= self.canvas.winfo_height()

    def _fit_scroll(self):
        """Scroll only as far as the content goes: when it all fits there
        is nothing to scroll, and never empty space above or below it."""
        height = max(self.body.winfo_reqheight(), self.canvas.winfo_height())
        self.canvas.configure(
            scrollregion=(0, 0, self.canvas.winfo_width(), height)
        )
        if self._content_fits():
            self.canvas.yview_moveto(0.0)

    def _wheel(self, event):
        # a list under the mouse scrolls itself
        if isinstance(event.widget, Listbox):
            return
        self._scroll(-1 if event.delta > 0 else 1)

    def _scroll(self, units: int):
        if not self._content_fits():
            self.canvas.yview_scroll(units, "units")

    def _heading(self, text: str):
        Label(self.body, text=text, anchor="w").pack(anchor="w", pady=(8, 2))

    def _hint(self, parent, text: str) -> Label:
        hint = Label(
            parent, text=text, anchor="w", justify="left", wraplength=WRAP
        )
        hint.is_hint = True
        return hint

    def apply_styles(self):
        config = self.pysaic_config
        colors = config.colors
        font = (config.font.name, max(config.font.size - 1, 8))
        small = (config.font.name, max(config.font.size - 2, 8))
        app_bg = colors.background.app
        content_bg = colors.background.content
        text = colors.content.text
        active = dict(
            activebackground=colors.background.active_background,
            activeforeground=colors.background.active_foreground,
        )
        for widget in (self.window, self.canvas):
            widget.configure(background=app_bg)
        self.status.configure(background=app_bg, font=small)
        stack = [
            self.top,
            self.bottom,
            self.middle,
            self.profile_editor,
            self.body,
        ]
        while stack:
            widget = stack.pop()
            stack.extend(widget.winfo_children())
            match widget:
                case OptionMenu():
                    widget.configure(
                        background=content_bg,
                        foreground=text,
                        disabledforeground=colors.content.time,
                        highlightthickness=0,
                        font=font,
                        **active,
                    )
                    widget["menu"].configure(
                        background=content_bg,
                        foreground=text,
                        font=font,
                        **active,
                    )
                case Button():
                    widget.configure(
                        background=app_bg,
                        foreground=text,
                        disabledforeground=colors.content.time,
                        font=font,
                        **active,
                    )
                case Label() if widget is not self.status:
                    hint = getattr(widget, "is_hint", False)
                    widget.configure(
                        background=app_bg,
                        foreground=colors.content.time if hint else text,
                        font=small if hint else font,
                    )
                case Listbox():
                    widget.configure(
                        background=content_bg,
                        foreground=text,
                        selectbackground=colors.background.active_background,
                        selectforeground=colors.background.active_foreground,
                        disabledforeground=colors.content.time,
                        font=font,
                    )
                case Spinbox():
                    widget.configure(
                        background=content_bg,
                        foreground=text,
                        insertbackground=text,
                        buttonbackground=app_bg,
                        disabledbackground=app_bg,
                        disabledforeground=colors.content.time,
                        font=font,
                    )
                case Entry():
                    widget.configure(
                        background=content_bg,
                        foreground=text,
                        insertbackground=text,
                        font=font,
                    )
                case Frame():
                    widget.configure(background=app_bg)
                    if getattr(widget, "is_box", False):
                        widget.configure(
                            highlightbackground=colors.content.time,
                            highlightcolor=colors.content.time,
                        )

    def show_status(self, message: str, warning: bool = False):
        colors = self.pysaic_config.colors
        self.status.configure(
            text=message,
            foreground=(
                colors.content.warning if warning else colors.content.text
            ),
        )

    def choose(self, name: str):
        if name in self.profiles and not self.locked:
            self.active = name
            self._save(f"Using {name}.")
            self.refresh()

    def _open_editor(self, mode: str, question: str, initial: str = ""):
        self.editing = mode
        self.editor_label.configure(text=question)
        self.name_var.set(initial)
        if mode == "delete":
            self.name_entry.pack_forget()
        else:
            self.name_entry.pack(side="left", fill="x", expand=True)
        self.confirm_button.configure(
            text="Delete" if mode == "delete" else "OK"
        )
        self.profile_editor.pack(side="top", fill="x", after=self.top)
        self.apply_styles()
        if mode == "delete":
            self.cancel_button.focus_set()
        else:
            self.name_entry.focus_set()
            self.name_entry.select_range(0, END)

    def cancel_edit(self):
        self.editing = ""
        self.profile_editor.pack_forget()

    def confirm_edit(self):
        mode = self.editing
        if mode == "delete":
            self.cancel_edit()
            self._profile_deleted(self.active)
            del self.profiles[self.active]
            self.active = DEFAULT_PROFILE
            self._save("Profile deleted. Using Default.")
            self.refresh()
            return
        name = self.name_var.get().strip()
        initial = self.active if mode == "rename" else ""
        if not self.valid_name(name):
            self.show_status("That name can't be used.", warning=True)
            return
        if name in self.profiles and name != initial:
            self.show_status(f"{name} already exists.", warning=True)
            return
        self.cancel_edit()
        if mode == "new":
            self.profiles[name] = self._copy_profile()
            self.active = name
            self._save(f"{name} made from a copy. You can change it now.")
        elif mode == "rename" and name != self.active:
            self._profile_renamed(self.active, name)
            self.profiles = {
                (name if old == self.active else old): profile
                for old, profile in self.profiles.items()
            }
            self.active = name
            self._save(f"Renamed to {name}.")
        self.refresh()

    def new_profile(self):
        if self.locked:
            return
        if len(self.profiles) - 1 >= self.max_profiles:  # Default not counted
            self.show_status(
                f"Up to {self.max_profiles} profiles.", warning=True
            )
            return
        self._open_editor(
            "new",
            f"Name for a copy of {self.active} " f"({self.name_rule})",
        )

    def rename_profile(self):
        if not self.read_only:
            self._open_editor("rename", "New name", self.active)

    def delete_profile(self):
        if not self.read_only:
            self._open_editor("delete", f"Delete {self.active}?")

    def close(self):
        self.window.destroy()

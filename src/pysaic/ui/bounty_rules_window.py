"""
The bounty rules window (Options > Gameplay > Bounty rules).

A profile is an ordered list of rules: "Refuse when" or "Accept when" plus
lines joined by "and" / "or", and a last "Everything else" box. Accepting
brings its own settings (how many squads, one after another, pauses,
refund), shown in the box. The built-in Default profile is read-only; New
copies the profile on screen.

The window never grows with its content: the rules are stacked in one
narrow column that scrolls, between a fixed profile bar at the top and
a fixed status line with Close at the bottom. It opens smaller than the
main window and can't be shrunk past the point where its buttons fit.
Everything is checked by use_cases/bounty_rules before it is saved.
"""

from dataclasses import dataclass, field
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
from typing import Callable, Optional

from pysaic.enums import LocationEnum, ReputationEnum
from pysaic.history.types import AuthorSuggestion
from pysaic.ui.history.author_autocomplete import AuthorAutocomplete
from pysaic.use_cases.bounty import FACTION_NAMES
from pysaic.use_cases.bounty_rules import (
    DEFAULT_PROFILE,
    FIELDS,
    MAX_ADDRESSES,
    MAX_BLOCKED,
    MAX_CONDITIONS,
    MAX_PROFILE_NAME,
    MAX_PROFILES,
    MAX_RULES,
    SETTING_LIMITS,
    STAR,
    Action,
    Condition,
    Operator,
    Profile,
    ProfileSettings,
    Rule,
    RuleField,
    active_name,
    address_tokens,
    load_profiles,
    save_profiles,
    takes_many,
    valid_blocked_entry,
    valid_profile_name,
)

WINDOW_SIZE = "600x500"
MIN_WIDTH, MIN_HEIGHT = 430, 330
WRAP = 380  # labels in the scrolling column
LIST_ROWS = 5

FIELD_NAMES = {
    RuleField.map: "Map",
    RuleField.squad: "Squad",
    RuleField.faction: "Faction",
    RuleField.size: "Squad size",
    RuleField.follow: "Follow",
    RuleField.my_rank: "My rank",
    RuleField.my_reputation: "My reputation",
}
OPERATOR_NAMES = {
    Operator.is_: "is",
    Operator.is_not: "is not",
    Operator.at_least: "is at least",
    Operator.below: "is below",
    Operator.more_than: "is more than",
    Operator.less_than: "is less than",
}
ACTION_NAMES = {Action.refuse: "Refuse", Action.accept: "Accept"}
ALL_AT_ONCE = "All at once"
ONE_AFTER_ANOTHER = "One after another"
# setting -> label, in the order shown
SETTING_NAMES = {
    "max_contracts": "Squads after me at once",
    "all_at_once": "How they come",
    "next_squad_seconds": "One after another: next squad after (seconds)",
    "cooldown_minutes": "Pause after a squad is gone (minutes)",
    "ttl_minutes": "Refund a squad that can't find me after (minutes)",
    "wave_size": "Members per wave (the squad comes in waves this big)",
    "base_price": "Base price (RU, before rank, faction, map and so on)",
}
JOIN_NAMES = ("and", "or")
STEPS = {
    "next_squad_seconds": 5,
    "base_price": 1000,
}  # arrow step; any value can be typed
RULES_HINT = (
    "Rules are read from the top: the first one that is true decides. If "
    'none is, "Everything else" decides. "and" is read before "or": '
    "A and B or C means (A and B) or C. Several picks in one list mean any "
    "of them. The player who asked only hears that nobody took the "
    "contract. Squads already accepted never change."
)
BLOCKED_HINT = (
    "No squads from them, whatever the rules say. Pick a player from your "
    "chat history: their nick, user and IP are blocked, so a new nick "
    "doesn't help (anyone sharing that IP is blocked too). * stands for "
    "any letters: Wolf* blocks Wolf and Wolf_2. Chat isn't affected."
)
ALLOWED_HINT = (
    "Leave it empty to let anyone send squads. With names on it, only they "
    "can. A nick is tied to the user and IP your history knows (or the "
    "first it comes from), so someone else taking it isn't let in."
)
DEFAULT_HINT = (
    "Default can't be changed. Press New to make your own copy of it."
)


def value_name(field: RuleField, value: str) -> str:
    """The name a player sees for a stored value."""
    match field:
        case RuleField.map:
            location = LocationEnum.__members__.get(value)
            return str(location.value) if location is not None else value
        case RuleField.faction:
            return FACTION_NAMES.get(value, value)
        case RuleField.my_reputation:
            return str(ReputationEnum[value].value)
        case RuleField.squad | RuleField.my_rank:
            return value.capitalize()
    return value


def choices(field: RuleField) -> list[str]:
    """Stored values in the order the drop-down shows them."""
    values = list(FIELDS[field][1]())
    if field in (RuleField.map, RuleField.faction):
        values.sort(key=lambda value: value_name(field, value))
    return values


def describe(rule: Rule) -> str:
    """One line, for status messages and tests."""
    text = f"{ACTION_NAMES[rule.action]} when"
    for position, item in enumerate(rule.conditions):
        if position:
            text += " or" if item.or_before else " and"
        text += (
            f" {FIELD_NAMES[item.field]} {OPERATOR_NAMES[item.operator]} "
            + ", ".join(value_name(item.field, value) for value in item.values)
        )
    return text


@dataclass
class DraftCondition:
    """A condition being edited: its list may still be empty."""

    field: RuleField
    operator: Operator
    values: list[str]
    or_before: bool = False

    @classmethod
    def new(cls, field: RuleField) -> "DraftCondition":
        operator = FIELDS[field][0][0]
        values = [] if takes_many(field, operator) else [choices(field)[0]]
        return cls(field, operator, values)

    def condition(self) -> Condition | None:
        return Condition.from_dict(
            {
                "field": str(self.field),
                "operator": str(self.operator),
                "values": list(self.values),
                "join": "or" if self.or_before else "and",
            }
        )


@dataclass
class DraftRule:
    action: Action = Action.refuse
    conditions: list[DraftCondition] = field(default_factory=list)
    # kept while the rule says Refuse, so switching back keeps them
    settings: ProfileSettings = field(default_factory=ProfileSettings)

    @classmethod
    def from_rule(cls, rule: Rule) -> "DraftRule":
        return cls(
            rule.action,
            [
                DraftCondition(
                    item.field,
                    item.operator,
                    list(item.values),
                    item.or_before,
                )
                for item in rule.conditions
            ],
            rule.settings or ProfileSettings(),
        )

    def rule(self) -> Rule | None:
        conditions = [item.condition() for item in self.conditions]
        if not conditions or any(item is None for item in conditions):
            return None
        return Rule(tuple(conditions), self.action, self.settings)


class BountyRulesWindow:
    def __init__(
        self,
        parent,
        pysaic_config,
        save_config: Callable[[], None] = lambda: None,
        known_identities: Callable[
            [], list[tuple[str, str, str, int]]
        ] = lambda: [],
        suggest_nicks: Optional[
            Callable[[str, int], list[AuthorSuggestion]]
        ] = None,
    ):
        self.pysaic_config = pysaic_config
        self.save_config = save_config
        # players from the chat history: (nick, user, host, hits)
        self.known_identities = known_identities
        self.suggest_nicks = suggest_nicks or (lambda _prefix, _limit: [])
        self.profiles: dict[str, Profile] = load_profiles(pysaic_config)
        self.active = active_name(pysaic_config, self.profiles)
        self.drafts: list[DraftRule] = []
        self.editing = ""  # "new", "rename", "delete" or "" when hidden
        # "blocked" / "allowed" -> (its list or None, the typed nick)
        self.player_lists: dict[str, tuple[Listbox | None, StringVar]] = {}

        self.window = Toplevel(parent)
        self.window.title("Bounty rules")
        self.window.transient(parent)
        self.window.geometry(WINDOW_SIZE)
        self.window.minsize(MIN_WIDTH, MIN_HEIGHT)
        self.window.bind("<Escape>", lambda _event: self.close())
        self._build()
        self.refresh()

    @property
    def profile(self) -> Profile:
        return self.profiles[self.active]

    @property
    def read_only(self) -> bool:
        return self.active == DEFAULT_PROFILE

    # fixed frame: profile bar, scrolling column, status and Close

    def _build(self):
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

    # the scrolling column, rebuilt from the profile

    def refresh(self, keep_place: bool = False):
        """Rebuild the column; keep_place keeps the scroll position and the
        rules being edited (else they are read from the profile)."""
        position = self.canvas.yview()[0] if keep_place else 0.0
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
        # one per settings block: (rule or None for Everything else,
        # its spinboxes, its "How they come" variable); emptied first so
        # the old boxes losing focus don't write anywhere
        self.setting_blocks: list[
            tuple[DraftRule | None, dict[str, Spinbox], StringVar]
        ] = []
        self.player_lists = {}
        self.autocompletes: dict[str, AuthorAutocomplete] = {}
        for child in self.body.winfo_children():
            child.destroy()
        self.rule_widgets: list[dict] = []
        if not keep_place:
            self.drafts = [
                DraftRule.from_rule(rule) for rule in self.profile.rules
            ]
        if self.read_only:
            self._hint(self.body, DEFAULT_HINT).pack(anchor="w", fill="x")
        self._build_rules()
        self._build_otherwise()
        self.apply_styles()
        self.window.update_idletasks()
        self._fit_scroll()
        if not self._content_fits():
            self.canvas.yview_moveto(position)

    def _heading(self, text: str):
        Label(self.body, text=text, anchor="w").pack(anchor="w", pady=(8, 2))

    def _hint(self, parent, text: str) -> Label:
        hint = Label(
            parent, text=text, anchor="w", justify="left", wraplength=WRAP
        )
        hint.is_hint = True
        return hint

    def _build_settings(self, box, draft: DraftRule | None):
        """The settings an accepted squad comes with, inside its box."""
        settings = self.profile.settings if draft is None else draft.settings
        state = DISABLED if self.read_only else NORMAL
        holder = Frame(box, padx=12)
        holder.pack(anchor="w", fill="x", pady=(4, 0))
        spinboxes: dict[str, Spinbox] = {}
        how_var = StringVar(
            value=ALL_AT_ONCE if settings.all_at_once else ONE_AFTER_ANOTHER
        )
        for name, text in SETTING_NAMES.items():
            Label(
                holder,
                text=text,
                anchor="w",
                justify="left",
                wraplength=WRAP - 30,
            ).pack(anchor="w")
            if name == "all_at_once":
                widget = OptionMenu(
                    holder,
                    how_var,
                    ALL_AT_ONCE,
                    ONE_AFTER_ANOTHER,
                    command=lambda _name: self.settings_changed(),
                )
                widget.configure(width=16, state=state)
            else:
                low, high = SETTING_LIMITS[name]
                widget = Spinbox(
                    holder,
                    from_=low,
                    to=high,
                    increment=STEPS.get(name, 1),
                    width=8,
                    command=self.settings_changed,
                )
                widget.delete(0, END)
                widget.insert(0, str(getattr(settings, name)))
                widget.bind("<FocusOut>", lambda _e: self.settings_changed())
                widget.bind("<Return>", lambda _e: self.settings_changed())
                spinboxes[name] = widget
                widget.configure(state=state)
            widget.pack(anchor="w", padx=(16, 0), pady=(0, 4))
        if settings.all_at_once:
            spinboxes["next_squad_seconds"].configure(state=DISABLED)
        self.setting_blocks.append((draft, spinboxes, how_var))

    def _build_rules(self):
        self._heading("Rules")
        self._hint(self.body, RULES_HINT).pack(anchor="w", fill="x")
        for index, draft in enumerate(self.drafts):
            self._build_rule(index, draft)
        if not self.read_only:
            # new rules go above Everything else
            Button(self.body, text="+ Add rule", command=self.add_rule).pack(
                anchor="w", pady=6
            )

    def _build_rule(self, index: int, draft: DraftRule):
        state = DISABLED if self.read_only else NORMAL
        box = Frame(self.body, highlightthickness=1, padx=6, pady=4)
        box.is_box = True
        box.pack(fill="x", pady=4)
        widgets = {"box": box}
        Label(box, text=f"Rule {index + 1}", anchor="w").pack(anchor="w")
        action_var = StringVar(value=ACTION_NAMES[draft.action])
        action = OptionMenu(
            box,
            action_var,
            *ACTION_NAMES.values(),
            command=lambda name, draft=draft: self._set_action(draft, name),
        )
        action.configure(width=8, state=state)
        action.pack(anchor="w")
        Label(box, text="when", anchor="w").pack(anchor="w")
        for position, condition in enumerate(draft.conditions):
            if position:
                self._build_join(box, condition)
            self._build_condition(box, draft, condition)
        if draft.action == Action.accept:
            self._build_settings(box, draft)
        if not self.read_only:
            buttons = Frame(box)
            buttons.pack(anchor="w", pady=(4, 0))
            for text, command in (
                ("+ line", lambda: self.add_condition(draft)),
                ("▲", lambda: self.move_rule(index, -1)),
                ("▼", lambda: self.move_rule(index, 1)),
                ("Remove rule", lambda: self.remove_rule(index)),
            ):
                Button(buttons, text=text, command=command).pack(
                    side="left", padx=(0, 4)
                )
        self.rule_widgets.append(widgets)

    def _build_join(self, box, condition: DraftCondition):
        """ "and" / "or" between two lines."""
        join_var = StringVar(value="or" if condition.or_before else "and")
        join = OptionMenu(
            box,
            join_var,
            *JOIN_NAMES,
            command=lambda name: self._set_join(condition, name),
        )
        join.configure(width=4, state=DISABLED if self.read_only else NORMAL)
        join.pack(anchor="w", padx=12, pady=2)

    def _build_otherwise(self):
        """The last box: what happens when no rule is true."""
        state = DISABLED if self.read_only else NORMAL
        box = Frame(self.body, highlightthickness=1, padx=6, pady=4)
        box.is_box = True
        box.pack(fill="x", pady=4)
        Label(box, text="Everything else", anchor="w").pack(anchor="w")
        action_var = StringVar(value=ACTION_NAMES[self.profile.otherwise])
        action = OptionMenu(
            box,
            action_var,
            *ACTION_NAMES.values(),
            command=self._set_otherwise,
        )
        action.configure(width=8, state=state)
        action.pack(anchor="w")
        if self.profile.otherwise == Action.accept:
            self._build_settings(box, None)
        self._build_blocked(box)

    def _build_blocked(self, box):
        """Players whose squads are always refused, and the players who
        alone may send them (bounties only)."""
        for kind, title, hint in (
            ("blocked", "Blocked players", BLOCKED_HINT),
            ("allowed", "Who can attack", ALLOWED_HINT),
        ):
            Label(box, text=title, anchor="w").pack(anchor="w", pady=(6, 0))
            self._hint(box, hint).pack(anchor="w", fill="x")
            if self.read_only:
                self._hint(box, "Make your own copy to change this.").pack(
                    anchor="w"
                )
                continue
            self._build_player_list(box, kind)

    def _build_player_list(self, box, kind: str):
        players: dict[str, list[str]] = getattr(self.profile, kind)
        entries = list(players)
        player_list = None
        if entries:
            lists = Frame(box, padx=12)
            lists.pack(anchor="w")
            player_list = Listbox(
                lists,
                exportselection=False,
                height=min(LIST_ROWS, len(entries)),
                width=26,
            )
            for entry in entries:
                found = len(players[entry])
                player_list.insert(
                    END, f"{entry} (+{found} address)" if found else entry
                )
            if len(entries) > LIST_ROWS:
                scrollbar = Scrollbar(
                    lists, orient="vertical", command=player_list.yview
                )
                player_list.configure(yscrollcommand=scrollbar.set)
                scrollbar.pack(side="right", fill="y")
            player_list.pack(side="left")
        variable = StringVar()
        self.player_lists[kind] = (player_list, variable)
        typed = Entry(box, textvariable=variable, width=26)
        typed.pack(anchor="w", padx=12, pady=(4, 0))
        typed.bind("<Return>", lambda _event: self.add_player(kind))
        # nicks from the chat history while typing
        suggestions_holder = Frame(box, padx=12)
        suggestions_holder.pack(anchor="w")
        suggestions = Listbox(
            suggestions_holder,
            height=4,
            width=26,
            activestyle="dotbox",
            exportselection=False,
        )
        suggestions.grid(row=0, column=0, sticky="w")
        suggestions.grid_remove()
        self.autocompletes[kind] = AuthorAutocomplete(
            typed, suggestions, variable, self.suggest_nicks
        )
        buttons = Frame(box, padx=12)
        buttons.pack(anchor="w", pady=(4, 0))
        Button(
            buttons,
            text="Block" if kind == "blocked" else "Add",
            command=lambda: self.add_player(kind),
        ).pack(side="left", padx=(0, 4))
        if entries:
            Button(
                buttons,
                text="Remove",
                command=lambda: self.remove_player(kind),
            ).pack(side="left")

    def _build_condition(
        self, box, draft: DraftRule, condition: DraftCondition
    ):
        state = DISABLED if self.read_only else NORMAL
        holder = Frame(box, padx=12)
        holder.pack(anchor="w", fill="x")
        line = Frame(holder)
        line.pack(anchor="w")
        field_var = StringVar(value=FIELD_NAMES[condition.field])
        field_menu = OptionMenu(
            line,
            field_var,
            *FIELD_NAMES.values(),
            command=lambda name: self._set_field(condition, name),
        )
        field_menu.configure(width=14, state=state)
        field_menu.pack(side="left")
        if not self.read_only and len(draft.conditions) > 1:
            Button(
                line,
                text="-",
                width=2,
                command=lambda: self.remove_condition(draft, condition),
            ).pack(side="left", padx=4)
        operator_var = StringVar(value=OPERATOR_NAMES[condition.operator])
        operator_menu = OptionMenu(
            holder,
            operator_var,
            *(OPERATOR_NAMES[item] for item in FIELDS[condition.field][0]),
            command=lambda name: self._set_operator(condition, name),
        )
        operator_menu.configure(width=14, state=state)
        operator_menu.pack(anchor="w")
        values = choices(condition.field)
        names = [value_name(condition.field, value) for value in values]
        if takes_many(condition.field, condition.operator):
            lists = Frame(holder)
            lists.pack(anchor="w")
            value_list = Listbox(
                lists,
                selectmode="multiple",
                exportselection=False,
                height=min(LIST_ROWS, len(names)),
                width=26,
            )
            value_list.insert(END, *names)
            for value in condition.values:
                if value in values:
                    value_list.selection_set(values.index(value))
            if len(names) > LIST_ROWS:
                scrollbar = Scrollbar(
                    lists, orient="vertical", command=value_list.yview
                )
                value_list.configure(yscrollcommand=scrollbar.set)
                scrollbar.pack(side="right", fill="y")
            value_list.pack(side="left")
            value_list.configure(state=state)
            value_list.bind(
                "<<ListboxSelect>>",
                lambda _event: self._set_values(
                    condition,
                    [values[item] for item in value_list.curselection()],
                ),
            )
        else:
            value_var = StringVar(
                value=value_name(condition.field, condition.values[0])
            )
            value_menu = OptionMenu(
                holder,
                value_var,
                *names,
                command=lambda name: self._set_values(
                    condition, [values[names.index(name)]]
                ),
            )
            value_menu.configure(width=14, state=state)
            value_menu.pack(anchor="w")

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

    # saving

    def _save(self, message: str = ""):
        save_profiles(self.pysaic_config, self.profiles, self.active)
        self.save_config()
        self.show_status(message)

    def show_status(self, message: str, warning: bool = False):
        colors = self.pysaic_config.colors
        self.status.configure(
            text=message,
            foreground=(
                colors.content.warning if warning else colors.content.text
            ),
        )

    def _rules_changed(self, rebuild: bool = True):
        """Keep the finished rules; a rule with an empty list waits."""
        rules = [draft.rule() for draft in self.drafts]
        self.profile.rules = [rule for rule in rules if rule is not None]
        waiting = [
            str(number)
            for number, rule in enumerate(rules, start=1)
            if rule is None
        ]
        self._save()
        if waiting:
            self.show_status(
                f"Rule {', '.join(waiting)} is not used until every list "
                "has at least one pick.",
                warning=True,
            )
        else:
            self.show_status("Saved.")
        if rebuild:
            self.refresh(keep_place=True)

    def settings_changed(self):
        if self.read_only:
            return
        changed = False
        for draft, spinboxes, how_var in self.setting_blocks:
            old = self.profile.settings if draft is None else draft.settings
            values = old.to_dict()
            for name, spinbox in spinboxes.items():
                try:
                    values[name] = int(spinbox.get())
                except ValueError:
                    pass  # shown again from the saved value
            values["all_at_once"] = how_var.get() == ALL_AT_ONCE
            settings = ProfileSettings.from_dict(values)
            changed = changed or settings != old
            if draft is None:
                self.profile.settings = settings
            else:
                draft.settings = settings
            # show the stored (clamped) values; no rebuild, the focus stays
            for name, spinbox in spinboxes.items():
                spinbox.configure(state=NORMAL)
                spinbox.delete(0, END)
                spinbox.insert(0, str(getattr(settings, name)))
            if settings.all_at_once:
                spinboxes["next_squad_seconds"].configure(state=DISABLED)
        if changed:
            self._rules_changed(rebuild=False)

    # rule editing

    def _set_action(self, draft: DraftRule, name: str):
        draft.action = self._action(name)
        self._rules_changed()  # Accept shows its settings

    def _set_otherwise(self, name: str):
        self.profile.otherwise = self._action(name)
        self._rules_changed()

    @staticmethod
    def _action(name: str) -> Action:
        return next(
            action for action, text in ACTION_NAMES.items() if text == name
        )

    def _set_join(self, condition: DraftCondition, name: str):
        condition.or_before = name == "or"
        self._rules_changed(rebuild=False)

    def _set_field(self, condition: DraftCondition, name: str):
        new_field = next(
            item for item, text in FIELD_NAMES.items() if text == name
        )
        if new_field != condition.field:
            fresh = DraftCondition.new(new_field)
            condition.field = fresh.field
            condition.operator = fresh.operator
            condition.values = fresh.values
        self._rules_changed()

    def _set_operator(self, condition: DraftCondition, name: str):
        operator = next(
            item for item, text in OPERATOR_NAMES.items() if text == name
        )
        many = takes_many(condition.field, operator)
        if many != takes_many(condition.field, condition.operator):
            # a list starts empty, a single drop-down at the first value
            condition.values = [] if many else [choices(condition.field)[0]]
        condition.operator = operator
        self._rules_changed()

    def _set_values(self, condition: DraftCondition, values: list[str]):
        condition.values = values
        self._rules_changed(rebuild=False)

    def add_rule(self):
        if len(self.drafts) >= MAX_RULES:
            self.show_status(f"Up to {MAX_RULES} rules.", warning=True)
            return
        self.drafts.append(
            DraftRule(
                conditions=[DraftCondition.new(RuleField.map)],
                settings=self.profile.settings,
            )
        )
        self._rules_changed()
        # show the new rule (it sits above Everything else)
        self.window.update_idletasks()
        box = self.rule_widgets[-1]["box"]
        height = max(self.body.winfo_reqheight(), 1)
        if not self._content_fits():
            self.canvas.yview_moveto(box.winfo_y() / height)

    def remove_rule(self, index: int):
        del self.drafts[index]
        self._rules_changed()

    def move_rule(self, index: int, step: int):
        target = index + step
        if 0 <= target < len(self.drafts):
            self.drafts[index], self.drafts[target] = (
                self.drafts[target],
                self.drafts[index],
            )
            self._rules_changed()

    def add_condition(self, draft: DraftRule):
        if len(draft.conditions) >= MAX_CONDITIONS:
            self.show_status(
                f"Up to {MAX_CONDITIONS} lines in a rule.", warning=True
            )
            return
        used = {item.field for item in draft.conditions}
        new_field = next(
            (item for item in FIELD_NAMES if item not in used), RuleField.map
        )
        draft.conditions.append(DraftCondition.new(new_field))
        self._rules_changed()

    def remove_condition(self, draft: DraftRule, condition: DraftCondition):
        if len(draft.conditions) > 1:
            draft.conditions.remove(condition)
            self._rules_changed()

    # blocked players

    def add_player(self, kind: str):
        players: dict[str, list[str]] = getattr(self.profile, kind)
        entry = self.player_lists[kind][1].get().strip()
        if not valid_blocked_entry(entry):
            self.show_status(
                "Type a nick (or a pattern like Wolf*), no spaces.",
                warning=True,
            )
            return
        if any(old.casefold() == entry.casefold() for old in players):
            self.show_status(f"{entry} is on the list already.", warning=True)
            return
        if len(players) >= MAX_BLOCKED:
            self.show_status(f"Up to {MAX_BLOCKED} players.", warning=True)
            return
        addresses = self._history_addresses(entry)
        players[entry] = addresses
        done = (
            f"{entry} blocked" if kind == "blocked" else f"{entry} can attack"
        )
        self._save(
            f"{done}, with {len(addresses)} address(es) from your history."
            if addresses
            else f"{done}."
        )
        self.refresh(keep_place=True)

    def _history_addresses(self, entry: str) -> list[str]:
        """Every user and host the chat history saw this nick use; none
        for a pattern."""
        if STAR in entry:
            return []
        addresses: list[str] = []
        for nick, user, host, _hits in self.known_identities():
            if nick.casefold() != entry.casefold():
                continue
            for token in address_tokens(user, host):
                if token not in addresses:
                    addresses.append(token)
        return addresses[:MAX_ADDRESSES]

    def remove_player(self, kind: str):
        players: dict[str, list[str]] = getattr(self.profile, kind)
        player_list = self.player_lists[kind][0]
        if player_list is None or not player_list.curselection():
            self.show_status("Pick a player in the list first.", warning=True)
            return
        entry = list(players)[player_list.curselection()[0]]
        del players[entry]
        self._save(f"{entry} taken off the list.")
        self.refresh(keep_place=True)

    # profiles

    def choose(self, name: str):
        if name in self.profiles:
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
            del self.profiles[self.active]
            self.active = DEFAULT_PROFILE
            self._save("Profile deleted. Using Default.")
            self.refresh()
            return
        name = self.name_var.get().strip()
        initial = self.active if mode == "rename" else ""
        if not valid_profile_name(name):
            self.show_status("That name can't be used.", warning=True)
            return
        if name in self.profiles and name != initial:
            self.show_status(f"{name} already exists.", warning=True)
            return
        self.cancel_edit()
        if mode == "new":
            self.profiles[name] = self.profile.copy()
            self.active = name
            self._save(f"{name} made from a copy. You can change it now.")
        elif mode == "rename" and name != self.active:
            self.profiles = {
                (name if old == self.active else old): profile
                for old, profile in self.profiles.items()
            }
            self.active = name
            self._save(f"Renamed to {name}.")
        self.refresh()

    def new_profile(self):
        if len(self.profiles) - 1 >= MAX_PROFILES:  # Default not counted
            self.show_status(f"Up to {MAX_PROFILES} profiles.", warning=True)
            return
        self._open_editor(
            "new",
            f"Name for a copy of {self.active} "
            f"(up to {MAX_PROFILE_NAME} characters)",
        )

    def rename_profile(self):
        if not self.read_only:
            self._open_editor("rename", "New name", self.active)

    def delete_profile(self):
        if not self.read_only:
            self._open_editor("delete", f"Delete {self.active}?")

    def close(self):
        self.settings_changed()  # a value typed but not confirmed yet
        self.window.destroy()

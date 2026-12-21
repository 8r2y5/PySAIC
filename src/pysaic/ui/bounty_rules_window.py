"""
The bounty rules window (Options > Gameplay > Bounty rules). Rules say
which contracts I refuse; they live in named profiles and the chosen
profile is the one in use. A rule is built from drop-downs: "Refuse when
<field> <operator> <values>" and more conditions that must all be true.
Everything is checked by use_cases/bounty_rules before it is saved.
"""

from tkinter import (
    END,
    Button,
    Entry,
    Frame,
    Label,
    Listbox,
    OptionMenu,
    StringVar,
    Toplevel,
)
from tkinter.ttk import Scrollbar
from typing import Callable

from pysaic.enums import LocationEnum, ReputationEnum
from pysaic.use_cases.bounty import FACTION_NAMES
from pysaic.use_cases.bounty_pricing import EXCLUDED_MAPS, LocationMode
from pysaic.use_cases.bounty_rules import (
    FIELDS,
    MAX_CONDITIONS,
    MAX_PROFILE_NAME,
    MAX_PROFILES,
    MAX_RULES,
    Condition,
    Operator,
    Rule,
    RuleField,
    load_profiles,
    save_profiles,
    valid_profile_name,
)

NO_PROFILE = "(no rules)"
FIRST_PROFILE = "My rules"
FIELD_NAMES = {
    RuleField.map: "Map",
    RuleField.squad: "Squad",
    RuleField.faction: "Faction",
    RuleField.size: "Squad size",
    RuleField.follow: "Follow",
    RuleField.where: "Where",
    RuleField.my_rank: "My rank",
    RuleField.my_reputation: "My reputation",
}
OPERATOR_NAMES = {
    Operator.is_: "is",
    Operator.is_not: "is not",
    Operator.at_least: "is at least",
    Operator.below: "is below",
    Operator.more_than: "is more than",
}
WHERE_NAMES = {
    LocationMode.current_map: "Current map",
    LocationMode.next_map: "Next map",
    LocationMode.specific_map: "Chosen map",
}
RULES_HINT = (
    "A squad is refused when every part of one rule is true. The player "
    "who asked only hears that nobody took the contract.\n"
    "Contracts already accepted are never changed by these rules."
)


def value_name(field: RuleField, value: str) -> str:
    """The name a player sees for a stored value."""
    match field:
        case RuleField.map:
            location = LocationEnum.__members__.get(value)
            return str(location.value) if location is not None else value
        case RuleField.faction:
            return FACTION_NAMES.get(value, value)
        case RuleField.where:
            return WHERE_NAMES.get(LocationMode(value), value)
        case RuleField.my_reputation:
            return str(ReputationEnum[value].value)
        case RuleField.squad | RuleField.my_rank:
            return value.capitalize()
    return value


def choices(field: RuleField) -> list[str]:
    """Stored values in the order the drop-down shows them."""
    values = list(FIELDS[field][1]())
    if field == RuleField.map:
        values = [value for value in values if value not in EXCLUDED_MAPS]
        values.sort(key=lambda value: value_name(field, value))
    if field == RuleField.faction:
        values.sort(key=lambda value: value_name(field, value))
    return values


def describe(rule: Rule) -> str:
    parts = []
    for condition in rule.conditions:
        names = ", ".join(
            value_name(condition.field, value) for value in condition.values
        )
        parts.append(
            f"{FIELD_NAMES[condition.field]} "
            f"{OPERATOR_NAMES[condition.operator]} {names}"
        )
    return "Refuse when " + " and ".join(parts)


class ConditionRow:
    """Field, operator and value drop-downs; maps, factions, squads and
    where take many values from a list."""

    def __init__(self, window: "BountyRulesWindow", field=RuleField.squad):
        self.window = window
        self.frame = Frame(window.conditions_frame)
        self.frame.pack(fill="x", pady=2)
        self.field_var = StringVar(value=FIELD_NAMES[field])
        self.operator_var = StringVar()
        self.value_var = StringVar()
        self.field_menu = OptionMenu(
            self.frame,
            self.field_var,
            *FIELD_NAMES.values(),
            command=lambda _name: self._field_changed(),
        )
        self.field_menu.configure(width=13)
        self.field_menu.pack(side="left", anchor="n")
        self.operator_menu = None
        self.value_widget = None
        self.values: list[str] = []
        self.remove_button = Button(
            self.frame, text="-", width=2, command=self.remove
        )
        self.remove_button.pack(side="right", anchor="n")
        self._field_changed()

    @property
    def field(self) -> RuleField:
        return next(
            field
            for field, name in FIELD_NAMES.items()
            if name == self.field_var.get()
        )

    def _field_changed(self):
        field = self.field
        operators, _allowed, many = FIELDS[field]
        for widget in (self.operator_menu, self.value_widget):
            if widget is not None:
                widget.destroy()
        self.operator_var.set(OPERATOR_NAMES[operators[0]])
        self.operator_menu = OptionMenu(
            self.frame,
            self.operator_var,
            *(OPERATOR_NAMES[operator] for operator in operators),
        )
        self.operator_menu.configure(width=10)
        self.operator_menu.pack(side="left", anchor="n", padx=4)
        self.values = choices(field)
        names = [value_name(field, value) for value in self.values]
        if many:
            holder = Frame(self.frame)
            self.value_list = Listbox(
                holder,
                selectmode="multiple",
                exportselection=False,
                height=min(6, len(names)),
                width=26,
            )
            self.value_list.insert(END, *names)
            if len(names) > 6:
                scrollbar = Scrollbar(
                    holder, orient="vertical", command=self.value_list.yview
                )
                self.value_list.configure(yscrollcommand=scrollbar.set)
                scrollbar.pack(side="right", fill="y")
            self.value_list.pack(side="left", fill="both", expand=True)
            self.value_widget = holder
        else:
            self.value_list = None
            self.value_var.set(names[0])
            self.value_widget = OptionMenu(self.frame, self.value_var, *names)
            self.value_widget.configure(width=14)
        self.value_widget.pack(side="left", anchor="n", fill="x")
        self.window.apply_styles()

    def condition(self) -> Condition | None:
        field = self.field
        operator = next(
            operator
            for operator, name in OPERATOR_NAMES.items()
            if name == self.operator_var.get()
        )
        if self.value_list is not None:
            values = [
                self.values[index] for index in self.value_list.curselection()
            ]
        else:
            names = [value_name(field, value) for value in self.values]
            values = [self.values[names.index(self.value_var.get())]]
        return Condition.from_dict(
            {
                "field": str(field),
                "operator": str(operator),
                "values": values,
            }
        )

    def remove(self):
        self.window.remove_condition(self)

    def destroy(self):
        self.frame.destroy()


class BountyRulesWindow:
    def __init__(
        self,
        parent,
        pysaic_config,
        save_config: Callable[[], None] = lambda: None,
    ):
        self.pysaic_config = pysaic_config
        self.save_config = save_config
        self.profiles = load_profiles(pysaic_config)
        active = pysaic_config.bounty_rule_profile
        self.active = active if active in self.profiles else ""
        self.profile_var = StringVar(value=self.active or NO_PROFILE)
        self.condition_rows: list[ConditionRow] = []

        self.window = Toplevel(parent)
        self.window.title("Bounty rules")
        self.window.transient(parent)
        self.window.bind("<Escape>", lambda _event: self.close())
        self._build()
        self.add_condition()
        self.refresh()

    # layout

    def _build(self):
        frame = Frame(self.window, padx=10, pady=8)
        frame.pack(fill="both", expand=True)
        self.frame = frame
        self.labels = []
        self.hints = []
        self.frames = [frame]
        self.buttons = []

        top = self._row()
        self._label(top, "Profile in use").pack(side="left")
        self.profile_menu = OptionMenu(top, self.profile_var, NO_PROFILE)
        self.profile_menu.configure(width=MAX_PROFILE_NAME // 2)
        self.profile_menu.pack(side="left", padx=6)
        for text, command in (
            ("New", self.new_profile),
            ("Rename", self.rename_profile),
            ("Delete", self.delete_profile),
        ):
            self._button(top, text, command).pack(side="left", padx=2)
        # New / Rename / Delete ask here, in the window's own colours
        self.profile_editor = Frame(frame)
        self.frames.append(self.profile_editor)
        self.editor_label = self._label(self.profile_editor, "")
        self.editor_label.pack(side="left")
        self.name_var = StringVar()
        self.name_entry = Entry(
            self.profile_editor, textvariable=self.name_var, width=34
        )
        self.name_entry.bind("<Return>", lambda _event: self.confirm_edit())
        self.name_entry.bind("<Escape>", lambda _event: self.cancel_edit())
        self.confirm_button = self._button(
            self.profile_editor, "OK", self.confirm_edit
        )
        self.cancel_button = self._button(
            self.profile_editor, "Cancel", self.cancel_edit
        )
        self.cancel_button.pack(side="right", padx=2)
        self.confirm_button.pack(side="right", padx=2)
        self.top_row = top
        self.editing = ""  # "new", "rename", "delete" or "" when hidden

        self._label(frame, "Rules").pack(anchor="w", pady=(8, 0))
        holder = Frame(frame)
        holder.pack(fill="both", expand=True)
        self.frames.append(holder)
        self.rules_list = Listbox(
            holder, height=8, width=70, activestyle="none"
        )
        scrollbar = Scrollbar(
            holder, orient="vertical", command=self.rules_list.yview
        )
        self.rules_list.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.rules_list.pack(side="left", fill="both", expand=True)
        under = self._row()
        self.remove_rule_button = self._button(
            under, "Remove rule", self.remove_rule
        )
        self.remove_rule_button.pack(side="right")
        self._hint(frame, RULES_HINT).pack(anchor="w", fill="x")

        self._label(frame, "New rule: refuse when").pack(
            anchor="w", pady=(10, 0)
        )
        self.conditions_frame = Frame(frame)
        self.conditions_frame.pack(fill="x")
        self.frames.append(self.conditions_frame)
        builder = self._row()
        self.add_condition_button = self._button(
            builder, "+ and", self.add_condition
        )
        self.add_condition_button.pack(side="left")
        self._button(builder, "Add rule", self.add_rule).pack(side="right")
        self.status = self._hint(frame, "")
        self.status.pack(anchor="w", fill="x")

        bottom = self._row()
        self._button(bottom, "Close", self.close).pack(side="right")

    def _row(self) -> Frame:
        row = Frame(self.frame)
        row.pack(fill="x", pady=2)
        self.frames.append(row)
        return row

    def _label(self, parent, text: str) -> Label:
        label = Label(parent, text=text, anchor="w")
        self.labels.append(label)
        return label

    def _hint(self, parent, text: str) -> Label:
        hint = Label(
            parent, text=text, anchor="w", justify="left", wraplength=520
        )
        self.hints.append(hint)
        return hint

    def _button(self, parent, text: str, command) -> Button:
        button = Button(parent, text=text, command=command)
        self.buttons.append(button)
        return button

    def apply_styles(self):
        if not hasattr(self, "status"):
            return  # still building
        config = self.pysaic_config
        colors = config.colors
        font = (config.font.name, max(config.font.size - 1, 8))
        small = (config.font.name, max(config.font.size - 2, 8))
        app_bg = colors.background.app
        text = colors.content.text
        active = dict(
            activebackground=colors.background.active_background,
            activeforeground=colors.background.active_foreground,
        )
        for widget in [self.window] + self.frames:
            widget.configure(background=app_bg)
        for label in self.labels:
            label.configure(background=app_bg, foreground=text, font=font)
        self.name_entry.configure(
            background=colors.background.content,
            foreground=text,
            insertbackground=text,
            font=font,
        )
        for hint in self.hints:
            hint.configure(background=app_bg, font=small)
            if hint is not self.status:
                hint.configure(foreground=colors.content.time)
        for button in self.buttons:
            button.configure(
                background=app_bg, foreground=text, font=font, **active
            )
        menus = [self.profile_menu]
        lists = [self.rules_list]
        for row in self.condition_rows:
            row.frame.configure(background=app_bg)
            row.remove_button.configure(
                background=app_bg, foreground=text, font=font, **active
            )
            menus += [row.field_menu, row.operator_menu]
            if row.value_list is not None:
                row.value_widget.configure(background=app_bg)
                lists.append(row.value_list)
            else:
                menus.append(row.value_widget)
        for menu in menus:
            if menu is None:
                continue
            menu.configure(
                background=colors.background.content,
                foreground=text,
                highlightthickness=0,
                font=font,
                **active,
            )
            menu["menu"].configure(
                background=colors.background.content,
                foreground=text,
                font=font,
                **active,
            )
        for listbox in lists:
            listbox.configure(
                background=colors.background.content,
                foreground=text,
                selectbackground=colors.background.active_background,
                selectforeground=colors.background.active_foreground,
                font=font,
            )

    # state

    def refresh(self):
        menu = self.profile_menu["menu"]
        menu.delete(0, END)
        for name in [NO_PROFILE] + list(self.profiles):
            menu.add_command(
                label=name, command=lambda name=name: self.choose(name)
            )
        self.profile_var.set(self.active or NO_PROFILE)
        self.rules_list.delete(0, END)
        rules = self.profiles.get(self.active, [])
        self.rules_list.insert(END, *(describe(rule) for rule in rules))
        if not self.active:
            self.rules_list.insert(END, "No profile in use: nothing refused.")
        self.apply_styles()

    def _save(self, message: str = ""):
        save_profiles(self.pysaic_config, self.profiles, self.active)
        self.save_config()
        self.show_status(message)
        self.refresh()

    def show_status(self, message: str, warning: bool = False):
        colors = self.pysaic_config.colors
        self.status.configure(
            text=message,
            foreground=(
                colors.content.warning if warning else colors.content.text
            ),
        )

    def choose(self, name: str):
        self.active = name if name in self.profiles else ""
        self._save(f"Using {self.active}." if self.active else "No rules.")

    def _open_editor(self, mode: str, question: str, initial: str = ""):
        self.editing = mode
        self.editor_label.configure(text=question)
        self.name_var.set(initial)
        if mode == "delete":
            self.name_entry.pack_forget()
        else:
            self.name_entry.pack(side="left", padx=6, fill="x", expand=True)
        self.confirm_button.configure(
            text="Delete" if mode == "delete" else "OK"
        )
        self.profile_editor.pack(fill="x", pady=2, after=self.top_row)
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
            self._delete_active()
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
            self.profiles[name] = []
            self.active = name
            self._save(f"{name} created and in use.")
        elif mode == "rename" and name != self.active:
            # keep the order of the drop-down
            self.profiles = {
                (name if old == self.active else old): rules
                for old, rules in self.profiles.items()
            }
            self.active = name
            self._save(f"Renamed to {name}.")

    def new_profile(self):
        if len(self.profiles) >= MAX_PROFILES:
            self.show_status(f"Up to {MAX_PROFILES} profiles.", warning=True)
            return
        self._open_editor(
            "new", f"New profile name (up to {MAX_PROFILE_NAME} characters)"
        )

    def rename_profile(self):
        if self.active:
            self._open_editor("rename", "New name", self.active)

    def delete_profile(self):
        if self.active:
            self._open_editor("delete", f"Delete {self.active} and its rules?")

    def _delete_active(self):
        del self.profiles[self.active]
        self.active = ""
        self._save("Profile deleted. No rules in use.")

    def add_condition(self):
        if len(self.condition_rows) >= MAX_CONDITIONS:
            return
        used = {row.field for row in self.condition_rows}
        field = next(
            (field for field in FIELD_NAMES if field not in used),
            RuleField.squad,
        )
        self.condition_rows.append(ConditionRow(self, field))
        self.apply_styles()

    def remove_condition(self, row: ConditionRow):
        if len(self.condition_rows) <= 1:
            return  # a rule needs at least one part
        self.condition_rows.remove(row)
        row.destroy()

    def add_rule(self):
        conditions = [row.condition() for row in self.condition_rows]
        if any(condition is None for condition in conditions):
            self.show_status(
                "Pick at least one value in every list.", warning=True
            )
            return
        if not self.active:
            # the first rule makes a profile to keep it in
            name = FIRST_PROFILE
            while name in self.profiles:
                name += "+"
            self.profiles[name] = []
            self.active = name
        rules = self.profiles[self.active]
        if len(rules) >= MAX_RULES:
            self.show_status(f"Up to {MAX_RULES} rules.", warning=True)
            return
        rule = Rule(tuple(conditions))
        rules.append(rule)
        self._save(f"Added: {describe(rule)}.")

    def remove_rule(self):
        selection = self.rules_list.curselection()
        rules = self.profiles.get(self.active, [])
        if not selection or selection[0] >= len(rules):
            return
        del rules[selection[0]]
        self._save("Rule removed.")

    def close(self):
        self.window.destroy()

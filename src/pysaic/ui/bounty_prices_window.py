"""
The bounty prices window (Options > Players > Bounty prices, or Price
preview next to a base price in Bounty rules).

At the top a preview: what a squad after me would cost with the profile on
screen, for a squad, size, map and Follow picked here and my rank,
reputation and faction (from my game when it is running). Below it every
multiplier of the profile. Default is built in and read-only; own
profiles are files in the bounty_prices folder (use_cases/
bounty_price_profiles checks and clamps every value).
"""

import dataclasses
from tkinter import (
    DISABLED,
    END,
    NORMAL,
    Frame,
    Label,
    OptionMenu,
    Spinbox,
    StringVar,
)
from typing import Callable, Optional

from pysaic.enums import RankEnum, ReputationEnum
from pysaic.settings import BOUNTY_PRICES_PATH
from pysaic.ui.profile_window import WRAP, ProfileWindow
from pysaic.use_cases.bounty import FACTION_NAMES, TIERS
from pysaic.use_cases.bounty_price_profiles import (
    DEFAULT_PROFILE,
    MAX_PROFILE_NAME,
    MAX_PROFILES,
    active_name,
    delete_profile,
    load_profiles,
    rename_profile,
    save_profile,
    tables_from_dict,
    tables_to_dict,
    valid_profile_name,
)
from pysaic.use_cases.bounty_pricing import (
    BASE_PRICE,
    CAP_LIMITS,
    FEELING_MULTIPLIERS,
    MAX_SIZE,
    MULTIPLIER_LIMITS,
    RANK_LIMITS,
    LocationMode,
    MapGroup,
    PriceTables,
    Standing,
    calculate_price,
)
from pysaic.use_cases.bounty_rules import SETTING_LIMITS

RANKS = [rank for rank in RankEnum if rank != RankEnum.unknown]
REPUTATIONS = [item for item in ReputationEnum if item.name != "unknown"]
MAP_NAMES = {
    MapGroup.populated: "Busy areas (Cordon, Garbage, Yantar, Rostok...)",
    MapGroup.underground: "Underground",
    MapGroup.power_plant: "Chernobyl NPP",
    MapGroup.quiet: "Zaton, Wild Territory",
    MapGroup.other: "Any other area, and Where they go next",
}
# a map of each group, for the preview
MAP_EXAMPLES = {
    MapGroup.populated: "l01_escape",
    MapGroup.underground: "l04u_labx18",
    MapGroup.power_plant: "l12_stancia",
    MapGroup.quiet: "zaton",
    MapGroup.other: "other",
}
FEELING_NAMES = {
    "hated": "Hated: happy to do it",
    "enemy": "Enemies",
    "uneasy": "Leave each other alone",
    "neutral": "Neutral",
    "allied": "Same goals",
    "friend": "Friends",
    "own": "Their own faction",
    "close_knit": "Unknown Faction on their own",
}
OVERKILL_NAMES = (
    "Squad at or below my level",
    "One step above",
    "Two steps above",
    "Three steps above (Alpha on a Novice)",
)
NO, YES = "No", "Yes"
RELATION_NAMES = {
    Standing.hostile: "Enemies",
    Standing.neutral: "Neutral",
    Standing.friendly: "Friends",
}
RELATIONS_HINT = (
    "Yes: how the hired faction gets on with yours in your game (mod packs "
    "change this) changes the price too, on top of the table above. No: "
    "the table alone."
)
STEP_NAMES = {"standing": "feeling"}
MULTIPLIER_STEP = 0.05
CAP_STEP = 100_000
PREVIEW_HINT = (
    "What a squad sent after you would cost with this profile. The price is "
    "the base price times every multiplier below, and never more than the "
    "cap. Your rank, reputation and faction come from your game while it "
    "runs; change them here to try others."
)
BASE_HINT = (
    "Only for this preview: the base price itself is set in Bounty rules, "
    "for each Accept rule."
)
MULTIPLIERS_HINT = (
    f"Each multiplier can be x{MULTIPLIER_LIMITS[0]:g} to "
    f"x{MULTIPLIER_LIMITS[1]:g} (rank up to x{RANK_LIMITS[1]:g}). These are only the prices of squads sent "
    "after you: the player sending one sees the full price before paying."
)
DEFAULT_HINT = (
    "Default can't be changed. Press New to make your own copy of it. "
    "Each profile is a file in the bounty_prices folder, easy to share."
)


def rank_name(rank: RankEnum) -> str:
    return rank.value.capitalize()


class BountyPricesWindow(ProfileWindow):
    max_profiles = MAX_PROFILES
    name_rule = f"letters, digits, spaces, - _ ( ), up to {MAX_PROFILE_NAME}"

    def __init__(
        self,
        parent,
        pysaic_config,
        save_config: Callable[[], None] = lambda: None,
        # my game's (rank, reputation, real faction, {hired faction: its
        # relation to me}), None while it's away
        player: Callable[[], Optional[tuple]] = lambda: None,
        base_price: Optional[int] = None,
        folder=BOUNTY_PRICES_PATH,
    ):
        self.pysaic_config = pysaic_config
        self.save_config = save_config
        self.folder = folder
        self.profiles: dict[str, PriceTables] = load_profiles(folder)
        self.active = active_name(pysaic_config, self.profiles)
        # multiplier boxes: (box, where its value lives in the profile file)
        self.boxes: list[tuple[Spinbox, tuple]] = []
        self._build_preview_choices(player(), base_price)
        self._open(parent, "Bounty prices")
        self.refresh()

    @property
    def profile(self) -> PriceTables:
        return self.profiles[self.active]

    def _build_preview_choices(self, player, base_price: Optional[int]):
        values = tuple(player or ()) + (None,) * 4
        rank, reputation, faction, standings = values[:4]
        self.standings = standings if isinstance(standings, dict) else {}
        if rank not in RANKS:
            rank = RankEnum.experienced
        if reputation not in REPUTATIONS:
            reputation = ReputationEnum.st_reputation_neutral
        if faction not in FACTION_NAMES:
            faction = "stalker"
        low, high = SETTING_LIMITS["base_price"]
        if not isinstance(base_price, int) or not low <= base_price <= high:
            base_price = BASE_PRICE
        self.base_price = base_price
        self.size = 4
        self.preview_vars = {
            "rank": StringVar(value=rank_name(rank)),
            "reputation": StringVar(value=reputation.value),
            "faction": StringVar(value=FACTION_NAMES[faction]),
            "squad_faction": StringVar(value=FACTION_NAMES["dolg"]),
            "tier": StringVar(value=TIERS[1].capitalize()),
            "map": StringVar(value=MAP_NAMES[MapGroup.populated]),
            "follow": StringVar(value=NO),
            "relation": StringVar(value=self._game_relation("dolg")),
        }

    def _game_relation(self, faction: str) -> str:
        """The relation my game has for that faction, Neutral if unknown."""
        standing = self.standings.get(faction, Standing.neutral)
        if standing == Standing.own:
            standing = Standing.neutral
        return RELATION_NAMES.get(standing, RELATION_NAMES[Standing.neutral])

    def _squad_faction_changed(self):
        factions = {name: key for key, name in FACTION_NAMES.items()}
        faction = factions[self.preview_vars["squad_faction"].get()]
        if self.standings:
            self.preview_vars["relation"].set(self._game_relation(faction))
        self.update_preview()

    # the scrolling column

    def refresh(self, keep_place: bool = False):
        position = self.canvas.yview()[0] if keep_place else 0.0
        self._refresh_bar()
        self.boxes = []
        for child in self.body.winfo_children():
            child.destroy()
        self._top_hints(DEFAULT_HINT)
        self._build_preview()
        self._build_multipliers()
        self.apply_styles()
        self.update_preview()
        self.window.update_idletasks()
        self._fit_scroll()
        if not self._content_fits():
            self.canvas.yview_moveto(position)

    def _row(self, parent, text: str) -> Frame:
        """A label with room under it for its control."""
        Label(
            parent, text=text, anchor="w", justify="left", wraplength=WRAP
        ).pack(anchor="w")
        return parent

    def _menu(self, parent, text: str, key: str, names: list[str]):
        self._row(parent, text)
        changed = (
            self._squad_faction_changed
            if key == "squad_faction"
            else self.update_preview
        )
        menu = OptionMenu(
            parent,
            self.preview_vars[key],
            *names,
            command=lambda _name: changed(),
        )
        menu.configure(width=24)
        menu.pack(anchor="w", padx=(16, 0), pady=(0, 4))

    def _number_box(
        self, parent, low, high, step, value, on_change, width=8, fmt=None
    ) -> Spinbox:
        options = dict(format=fmt) if fmt else {}
        box = Spinbox(
            parent,
            from_=low,
            to=high,
            increment=step,
            width=width,
            command=on_change,
            **options,
        )
        box.delete(0, END)
        box.insert(0, str(value))
        box.bind("<FocusOut>", lambda _event: on_change())
        box.bind("<Return>", lambda _event: on_change())
        return box

    def _build_preview(self):
        self._heading("Price preview")
        self._hint(self.body, PREVIEW_HINT).pack(anchor="w", fill="x")
        box = Frame(self.body, highlightthickness=1, padx=6, pady=4)
        box.is_box = True
        box.pack(fill="x", pady=4)
        # the price first, so it shows without scrolling
        self.result = Label(box, text="", anchor="w", justify="left")
        self.result.pack(anchor="w")
        self.result_steps = Label(
            box, text="", anchor="w", justify="left", wraplength=WRAP - 20
        )
        self.result_steps.is_hint = True
        self.result_steps.pack(anchor="w", fill="x", pady=(0, 6))
        self._row(box, "Base price (RU)")
        low, high = SETTING_LIMITS["base_price"]
        self.base_box = self._number_box(
            box, low, high, 1000, self.base_price, self.update_preview
        )
        self.base_box.pack(anchor="w", padx=(16, 0))
        self._hint(box, BASE_HINT).pack(anchor="w", fill="x", pady=(0, 4))
        self._menu(box, "My rank", "rank", [rank_name(r) for r in RANKS])
        self._menu(
            box,
            "My reputation",
            "reputation",
            [item.value for item in REPUTATIONS],
        )
        factions = sorted(FACTION_NAMES.values())
        self._menu(box, "My faction", "faction", factions)
        self._menu(box, "Squad faction", "squad_faction", factions)
        self._menu(box, "Squad", "tier", [tier.capitalize() for tier in TIERS])
        self._row(box, "Squad size")
        self.size_box = self._number_box(
            box, 1, MAX_SIZE, 1, self.size, self.update_preview
        )
        self.size_box.pack(anchor="w", padx=(16, 0), pady=(0, 4))
        self._menu(box, "Area", "map", list(MAP_NAMES.values()))
        self._menu(box, "Follow", "follow", [NO, YES])
        self._menu(
            box,
            "Squad faction's relation with me in the game",
            "relation",
            list(RELATION_NAMES.values()),
        )

    def _multiplier_box(self, parent, path: tuple, value: float) -> Spinbox:
        low, high = RANK_LIMITS if path[0] == "rank" else MULTIPLIER_LIMITS
        box = self._number_box(
            parent,
            low,
            high,
            MULTIPLIER_STEP,
            f"{value:.2f}",
            self.multipliers_changed,
            width=6,
            fmt="%.2f",
        )
        box.configure(state=DISABLED if self.read_only else NORMAL)
        self.boxes.append((box, path))
        return box

    def _section(self, title: str, rows: list[tuple[str, tuple, float]]):
        """A titled box of "label: multiplier" lines."""
        if title:
            self._heading(title)
        box = Frame(self.body, highlightthickness=1, padx=6, pady=4)
        box.is_box = True
        box.pack(fill="x", pady=4)
        for text, path, value in rows:
            line = Frame(box)
            line.pack(anchor="w", fill="x")
            self._multiplier_box(line, path, value).pack(side="left")
            Label(line, text=text, anchor="w").pack(side="left", padx=6)

    def _build_multipliers(self):
        tables = self.profile
        self._heading("Multipliers")
        self._hint(self.body, MULTIPLIERS_HINT).pack(anchor="w", fill="x")
        cap_box = Frame(self.body, highlightthickness=1, padx=6, pady=4)
        cap_box.is_box = True
        cap_box.pack(fill="x", pady=4)
        self._row(cap_box, "Price cap (RU): no squad costs more")
        self.cap_box = self._number_box(
            cap_box,
            *CAP_LIMITS,
            CAP_STEP,
            tables.cap,
            self.multipliers_changed,
        )
        self.cap_box.configure(
            width=12, state=DISABLED if self.read_only else NORMAL
        )
        self.cap_box.pack(anchor="w", padx=(16, 0))
        self._section(
            "My rank",
            [
                (rank_name(rank), ("rank", rank.name), tables.rank[rank])
                for rank in RANKS
            ],
        )
        self._build_reputation(tables)
        self._section(
            "Faction hired",
            [
                (FACTION_NAMES[key], ("faction", key), value)
                for key, value in tables.faction.items()
            ],
        )
        self._section(
            "Squad",
            [
                (key.capitalize(), ("squad", key), value)
                for key, value in tables.tier.items()
            ],
        )
        self._section(
            "Overkill: a squad above my level",
            [
                (OVERKILL_NAMES[index], ("overkill", index), value)
                for index, value in enumerate(tables.overkill)
            ],
        )
        self._section(
            "Area",
            [
                (MAP_NAMES[key], ("map", str(key)), value)
                for key, value in tables.maps.items()
            ],
        )
        self._section(
            "How the hired faction feels about mine",
            [
                (FEELING_NAMES[key], ("feeling", key), tables.feelings[key])
                for key in FEELING_MULTIPLIERS
            ],
        )
        self._section(
            "Follow (the squad chases me across the Zone)",
            [("Follow", ("follow",), tables.follow)],
        )
        self._build_relations(tables)

    def _build_relations(self, tables: PriceTables):
        """The game's own relations, on top of the faction table."""
        self._heading("Game relations")
        self._hint(self.body, RELATIONS_HINT).pack(anchor="w", fill="x")
        self.relations_var = StringVar(
            value=YES if tables.use_relations else NO
        )
        menu = OptionMenu(
            self.body,
            self.relations_var,
            YES,
            NO,
            command=lambda _name: self.multipliers_changed(),
        )
        menu.configure(width=6, state=DISABLED if self.read_only else NORMAL)
        menu.pack(anchor="w", padx=(16, 0))
        self._section(
            "",
            [
                (RELATION_NAMES[key], ("relation", key.name), value)
                for key, value in tables.relations.items()
                if key != Standing.own
            ],
        )

    def _build_reputation(self, tables: PriceTables):
        """One line per reputation: lawful, neutral, criminal hired."""
        self._heading(
            "My reputation (hired faction lawful / neutral / " "criminal)"
        )
        box = Frame(self.body, highlightthickness=1, padx=6, pady=4)
        box.is_box = True
        box.pack(fill="x", pady=4)
        for reputation in REPUTATIONS:
            line = Frame(box)
            line.pack(anchor="w", fill="x")
            for index, value in enumerate(tables.reputation[reputation]):
                self._multiplier_box(
                    line, ("reputation", reputation.name, index), value
                ).pack(side="left", padx=(0, 2))
            Label(line, text=reputation.value, anchor="w").pack(
                side="left", padx=6
            )

    # values

    def _preview_number(self, box: Spinbox, low: int, high: int, old: int):
        try:
            value = min(max(int(box.get()), low), high)
        except ValueError:
            value = old
        box.delete(0, END)
        box.insert(0, str(value))
        return value

    def preview_price(self):
        names = {rank_name(rank): rank for rank in RANKS}
        reputations = {item.value: item for item in REPUTATIONS}
        factions = {name: key for key, name in FACTION_NAMES.items()}
        maps = {name: key for key, name in MAP_NAMES.items()}
        relations = {name: key for key, name in RELATION_NAMES.items()}
        values = {key: var.get() for key, var in self.preview_vars.items()}
        return calculate_price(
            rank=names[values["rank"]],
            reputation=reputations[values["reputation"]],
            target_faction=factions[values["faction"]],
            map_id=MAP_EXAMPLES[maps[values["map"]]],
            faction=factions[values["squad_faction"]],
            tier=values["tier"].lower(),
            size=self.size,
            mode=LocationMode.current_map,
            follow=values["follow"] == YES,
            base_price=self.base_price,
            tables=self.profile,
            relation=relations[values["relation"]],
        )

    def update_preview(self):
        self.base_price = self._preview_number(
            self.base_box, *SETTING_LIMITS["base_price"], self.base_price
        )
        self.size = self._preview_number(self.size_box, 1, MAX_SIZE, self.size)
        price = self.preview_price()
        if price is None:
            self.result.configure(text="No price for this squad.")
            self.result_steps.configure(text="")
            return
        capped = " (the cap)" if price.capped else ""
        self.result.configure(text=f"Price: {price.total:,} RU{capped}")
        steps = " x ".join(
            f"{STEP_NAMES.get(what, what)} {value:g}"
            for what, value in price.breakdown
        )
        self.result_steps.configure(text=f"{self.base_price:,} x {steps}")

    def multipliers_changed(self):
        if self.read_only:
            return
        data = tables_to_dict(self.profile)
        for box, path in self.boxes:
            try:
                value = float(box.get())
            except ValueError:
                continue  # shown again from the saved value
            target = data
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
        try:
            data["cap"] = int(float(self.cap_box.get()))
        except ValueError:
            pass
        data["game_relations"] = self.relations_var.get() == YES
        tables = tables_from_dict(data)
        changed = tables != self.profile
        self.profiles[self.active] = tables
        # show the stored (clamped) values; no rebuild, the focus stays
        stored = tables_to_dict(tables)
        for box, path in self.boxes:
            value = stored
            for key in path:
                value = value[key]
            box.delete(0, END)
            box.insert(0, f"{value:.2f}")
        self.cap_box.delete(0, END)
        self.cap_box.insert(0, str(tables.cap))
        if changed:
            self._save("Saved.")
        self.update_preview()

    # saving

    def _save(self, message: str = ""):
        default = self.active == DEFAULT_PROFILE
        if not default and not save_profile(
            self.active, self.profile, self.folder
        ):
            self.show_status("Couldn't write the profile file.", warning=True)
            return
        self.pysaic_config.bounty_price_profile = (
            "" if default else self.active
        )
        self.save_config()
        self.show_status(message)

    def _copy_profile(self) -> PriceTables:
        return dataclasses.replace(self.profile)

    def valid_name(self, name) -> bool:
        return valid_profile_name(name)

    def _profile_deleted(self, name: str):
        delete_profile(name, self.folder)

    def _profile_renamed(self, old: str, new: str):
        rename_profile(old, new, self.folder)

    def close(self):
        self.multipliers_changed()  # a value typed but not confirmed yet
        super().close()

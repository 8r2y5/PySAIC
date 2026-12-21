from tkinter import Button, Checkbutton, Frame, Label
from tkinter.ttk import Spinbox

from pysaic.ui.utils import add_separator


class OptionsTab(Frame):
    """Base for Options tabs.

    Every tab uses the same two-column grid: a label on the left and its
    control on the right. Checkboxes span both columns. Sections start with
    a titled separator.
    """

    def __init__(self, master, options):
        super().__init__(
            master, background=options.background_color, padx=8, pady=5
        )
        self.options = options
        self.config = options.config
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self._row = 0
        self._section_rows = []

        self._setup_ui()
        self._search_rows = self._collect_search_rows()

    def _setup_ui(self):
        raise NotImplementedError

    def next_row(self) -> int:
        row = self._row
        self._row += 1
        return row

    def section(self, title: str):
        self._section_rows.append(self._row)
        add_separator(
            self,
            self.options.background_color,
            self.options.text_color,
            self.next_row(),
            title,
            pad_y_top=0 if self._row == 0 else 10,
            font=self.options.font_normal_size,
        )

    def _collect_search_rows(self) -> list[tuple[int, str, list]]:
        """Section row, searchable text and widgets of every row.

        Read from the grid, so a new option is found without extra code.
        """
        search_rows = []
        section_row = 0
        section_title = ""
        for row in range(self._row):
            widgets = self.grid_slaves(row=row)
            text = " ".join(_widget_texts(widgets)).lower()
            if row in self._section_rows:
                section_row = row
                section_title = text
            search_rows.append(
                (section_row, f"{section_title} {text}", widgets)
            )
        return search_rows

    def filter_rows(self, page_name: str, query: str) -> bool:
        """Show the rows with every searched word (all rows when nothing is
        searched) and the titles above them. Returns False if none is left.
        """
        words = query.lower().split()
        found_rows = set()
        for row, (section_row, text, _) in enumerate(self._search_rows):
            searchable = f"{page_name.lower()} {text}"
            if row != section_row and all(
                word in searchable for word in words
            ):
                found_rows.update((section_row, row))
        for row, (_, _, widgets) in enumerate(self._search_rows):
            for widget in widgets:
                if row in found_rows:
                    widget.grid()
                else:
                    widget.grid_remove()
        return bool(found_rows)

    def label(self, master, text: str) -> Label:
        return Label(
            master,
            text=text,
            background=self.options.background_color,
            foreground=self.options.text_color,
            font=self.options.font_normal_size,
        )

    def button(self, master, text: str, command) -> Button:
        return Button(
            master,
            text=text,
            command=command,
            background=self.options.background_color,
            foreground=self.options.text_color,
            font=self.options.font_normal_size,
        )

    def checkbox(self, master, text: str, variable, command=None):
        kwargs = {"command": command} if command else {}
        return Checkbutton(
            master,
            text=text,
            variable=variable,
            **kwargs,
            **self.options.default_style_kwargs,
        )

    def add_row(self, text: str, widget, row: int | None = None):
        """Label on the left, widget (already created on self) on the right."""
        self.place_row(self.label(self, text), widget, row)
        return widget

    def place_row(self, label: Label, widget, row: int | None = None):
        """Like add_row, for a label the tab keeps to change its text."""
        row = self.next_row() if row is None else row
        label.grid(row=row, column=0, sticky="w", pady=2)
        widget.grid(row=row, column=1, sticky="e", pady=2, padx=(5, 0))

    def add_check(self, text: str, variable, command=None):
        check = self.checkbox(self, text, variable, command)
        check.grid(row=self.next_row(), column=0, columnspan=2, sticky="w")
        return check

    def add_option_menu(self, text: str, variable, values, width: int = 18):
        menu = self.options._create_option_menu(self, variable, values, width)
        return self.add_row(text, menu)

    def add_spinbox(
        self, text: str, from_: int, to: int, increment: int, value
    ) -> Spinbox:
        spinbox = Spinbox(
            self,
            from_=from_,
            to=to,
            increment=increment,
            width=10,
            font=self.options.font_normal_size,
        )
        # scrolling the page must not change the number under the mouse
        spinbox.bind("<MouseWheel>", self.options.scroll_page)
        spinbox.delete(0, "end")
        spinbox.insert(0, str(value))
        return self.add_row(text, spinbox)


def _widget_texts(widgets):
    for widget in widgets:
        if "text" in widget.keys():
            yield str(widget.cget("text"))
        yield from _widget_texts(widget.winfo_children())


def read_int(spinbox: Spinbox, current: int, logger, name: str) -> int:
    """Return the spinbox value, or reset it and keep `current` if invalid."""
    try:
        return int(spinbox.get())
    except ValueError:
        logger.error("Invalid %s value: %r", name, spinbox.get())
        spinbox.delete(0, "end")
        spinbox.insert(0, str(current))
        return current

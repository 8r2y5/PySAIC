"""
Widens the faction avatar sheets from 126x56 icons to 128x56 icons.

For every sheet described in gamedata/configs/ui/textures_descr
(ui_pysaic_icons_*.xml and crc_icons.xml) each 126 px wide grid cell is
widened to 128 px by repeating its middle pixel column twice (keeps the
pixels sharp, unlike scaling). The .dds is saved again as DXT5 and the
xml gets the new x positions and widths. Icons of other sizes (the 83x47
info/error icons) are moved to their new cell but not widened.

Run once from the repo root:
    poetry run python scripts/widen_icon_sheets.py
Sheets that are already 128 px based are skipped, so running it twice is
harmless.
"""

import re
import xml.etree.ElementTree as ElementTree
from pathlib import Path

from PIL import Image

REPO_PATH = Path(__file__).resolve().parent.parent
GAMEDATA_PATH = REPO_PATH / "gamedata"
DESCRIPTIONS_PATH = GAMEDATA_PATH / "configs" / "ui" / "textures_descr"
SHEET_NAMES = ["crc_icons.xml", "ui_pysaic_icons_*.xml"]

OLD_ICON_WIDTH = 126
NEW_ICON_WIDTH = 128
ICON_HEIGHT = 56


def widen_cell(cell: Image.Image) -> Image.Image:
    """Widens one icon cell by repeating its middle pixel column."""
    missing_columns = NEW_ICON_WIDTH - OLD_ICON_WIDTH
    middle_column = OLD_ICON_WIDTH // 2
    widened_cell = Image.new("RGBA", (NEW_ICON_WIDTH, cell.height))
    widened_cell.paste(cell.crop((0, 0, middle_column, cell.height)))
    column_image = cell.crop(
        (middle_column, 0, middle_column + 1, cell.height)
    )
    for column_index in range(missing_columns):
        widened_cell.paste(column_image, (middle_column + column_index, 0))
    widened_cell.paste(
        cell.crop((middle_column, 0, OLD_ICON_WIDTH, cell.height)),
        (middle_column + missing_columns, 0),
    )
    return widened_cell


def new_x_position(old_x_position: int) -> int:
    return old_x_position // OLD_ICON_WIDTH * NEW_ICON_WIDTH + (
        old_x_position % OLD_ICON_WIDTH
    )


def widen_sheet(description_file: Path) -> None:
    description_text = description_file.read_bytes().decode("windows-1251")
    file_name = ElementTree.fromstring(description_text)[0].attrib["name"]
    sheet_path = (
        GAMEDATA_PATH
        / "textures"
        / Path(*file_name.split("\\")).with_suffix(".dds")
    )
    old_sheet = Image.open(sheet_path).convert("RGBA")

    if old_sheet.width % OLD_ICON_WIDTH or not (
        old_sheet.width % NEW_ICON_WIDTH
    ):
        print(f"Skipping {sheet_path.name}: not a {OLD_ICON_WIDTH} px grid")
        return

    column_count = old_sheet.width // OLD_ICON_WIDTH
    new_sheet = Image.new(
        "RGBA", (column_count * NEW_ICON_WIDTH, old_sheet.height)
    )
    for column_index in range(column_count):
        cell = old_sheet.crop(
            (
                column_index * OLD_ICON_WIDTH,
                0,
                (column_index + 1) * OLD_ICON_WIDTH,
                old_sheet.height,
            )
        )
        new_sheet.paste(widen_cell(cell), (column_index * NEW_ICON_WIDTH, 0))

    def update_texture(match: re.Match) -> str:
        texture_tag = match.group(0)
        old_x = int(re.search(r'\bx="(\d+)"', texture_tag).group(1))
        old_y = int(re.search(r'\by="(\d+)"', texture_tag).group(1))
        width = int(re.search(r'\bwidth="(\d+)"', texture_tag).group(1))
        height = int(re.search(r'\bheight="(\d+)"', texture_tag).group(1))
        texture_tag = re.sub(
            r'\bx="\d+"', f'x="{new_x_position(old_x)}"', texture_tag
        )
        if width == OLD_ICON_WIDTH:
            return re.sub(
                r'\bwidth="\d+"', f'width="{NEW_ICON_WIDTH}"', texture_tag
            )
        # smaller icon: move it unchanged instead of widening it
        new_sheet.paste(
            old_sheet.crop((old_x, old_y, old_x + width, old_y + height)),
            (new_x_position(old_x), old_y),
        )
        return texture_tag

    # edit the xml as text so its formatting and line endings stay as they are
    new_description_text = re.sub(
        r"<texture\b[^>]*>", update_texture, description_text
    )

    new_sheet.save(sheet_path, format="DDS", pixel_format="DXT5")
    description_file.write_bytes(new_description_text.encode("windows-1251"))
    print(f"{sheet_path.name}: {old_sheet.size} -> {new_sheet.size}")


def main() -> None:
    for sheet_pattern in SHEET_NAMES:
        for description_file in sorted(DESCRIPTIONS_PATH.glob(sheet_pattern)):
            widen_sheet(description_file)


if __name__ == "__main__":
    main()

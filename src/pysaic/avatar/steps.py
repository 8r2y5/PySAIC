import json
import logging
from pathlib import Path
from typing import Optional
from xml.etree.ElementTree import Element, ElementTree, SubElement, indent

from PIL import Image, ImageChops

from pysaic.avatar.layer_modes import (
    LAYER_MODES,
    SRGB_BYTE_TO_LINEAR,
    LinearPixel,
    linear_to_srgb,
)
from pysaic.constants import AVATAR_SIZE, PYSAIC_ICON_PLAYER
from pysaic.settings import avatar_images_path

# exported from avatar_template.xcf by scripts/export_avatar_layers.py
template_layers_path = avatar_images_path / "layers"

logger = logging.getLogger(__name__)


def generate_xml_config(gamedata_path: Optional[Path] = None) -> None:
    w_element = Element("w")
    tree = ElementTree(w_element)
    file_element = SubElement(w_element, "file", {"name": r"ui\pysaic_player"})
    avatar = Element(
        "texture",
        {
            "id": PYSAIC_ICON_PLAYER,
            "x": "0",
            "y": "0",
            "width": str(AVATAR_SIZE[0]),
            "height": str(AVATAR_SIZE[1]),
        },
    )
    file_element.append(avatar)
    indent(tree, space="\t", level=0)  # game does not understand one line xml
    filename = (
        (Path("gamedata") if not gamedata_path else gamedata_path)
        / "configs"
        / "ui"
        / "textures_descr"
        / "pysaic_icon_player.xml"
    )
    logger.info('"Generating XML config file %s"', filename)
    filename.parent.mkdir(parents=True, exist_ok=True)
    tree.write(
        filename,
        encoding="windows-1251",  # game does not understand utf-8
        xml_declaration=True,
        method="xml",
    )


def to_linear_pixels(image: Image.Image) -> list[LinearPixel]:
    return [
        (
            SRGB_BYTE_TO_LINEAR[red],
            SRGB_BYTE_TO_LINEAR[green],
            SRGB_BYTE_TO_LINEAR[blue],
            alpha / 255,
        )
        for red, green, blue, alpha in image.convert(
            "RGBA"
        ).get_flattened_data()
    ]


def to_image(pixels: list[LinearPixel], size: tuple[int, int]) -> Image.Image:
    image = Image.new("RGBA", size)
    image.putdata(
        [
            (
                round(linear_to_srgb(red) * 255),
                round(linear_to_srgb(green) * 255),
                round(linear_to_srgb(blue) * 255),
                round(max(0.0, min(1.0, alpha)) * 255),
            )
            for red, green, blue, alpha in pixels
        ]
    )
    return image


def apply_template_layers(player_image: Image.Image) -> Image.Image:
    """
    Puts the avatar template's layers over the player's image, bottom layer
    first, with the blend mode and opacity each has in GIMP.
    """
    with open(template_layers_path / "layers.json", encoding="utf-8") as file:
        template_layers = json.load(file)

    pixels = to_linear_pixels(player_image)
    for template_layer in template_layers:
        composite_function = LAYER_MODES[template_layer["mode"]]
        opacity = template_layer["opacity"]
        layer_pixels = to_linear_pixels(
            Image.open(template_layers_path / template_layer["file"])
        )
        pixels = [
            composite_function(backdrop_pixel, layer_pixel, opacity)
            for backdrop_pixel, layer_pixel in zip(
                pixels, layer_pixels, strict=True
            )
        ]
    return to_image(pixels, player_image.size)


def cut_corners(image: Image.Image) -> Image.Image:
    """Makes everything outside the avatar's frame shape transparent."""
    shape_mask = Image.open(template_layers_path / "shape_mask.png").convert(
        "L"
    )
    cut_image = image.copy()
    # only alpha changes, like GIMP's layer mask; colours stay as they are
    cut_image.putalpha(ImageChops.multiply(image.getchannel("A"), shape_mask))
    return cut_image

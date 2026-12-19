"""
Exports the layers of gamedata/textures/ui/avatar_template.xcf that PySAIC
puts over a player avatar.

Every visible layer above the "under this one" layer in the "avatar template"
group is saved as a PNG in src/pysaic/avatar/layers, with its blend mode and
opacity written to layers.json (bottom layer first, the order they are
applied in). The template group's layer mask is saved too, as the mask that
cuts the avatar's corners.

Run from the repo root after editing the template:
    poetry run python scripts/export_avatar_layers.py
"""

import json
import sys
from pathlib import Path

from gimpformats.gimpXcfDocument import GimpDocument
from PIL import Image

REPO_PATH = Path(__file__).resolve().parent.parent
TEMPLATE_PATH = REPO_PATH / "src" / "pysaic" / "avatar" / "avatar_template.xcf"
OUTPUT_PATH = REPO_PATH / "src" / "pysaic" / "avatar" / "layers"

TEMPLATE_GROUP_NAME = "avatar template"
PLAYER_IMAGE_LAYER_NAME = "under this one"
SHAPE_MASK_FILENAME = "shape_mask.png"
MANIFEST_FILENAME = "layers.json"

AVATAR_WIDTH = 128
AVATAR_HEIGHT = 56

# GIMP blend mode names (as gimpformats reports them) -> names layer_modes.py
# understands
SUPPORTED_MODES = {
    "Normal": "normal",
    "Merge": "merge",
    "Multiply": "multiply",
    "Soft light": "soft_light",
}


def layer_on_canvas(layer, canvas_size: tuple[int, int]) -> Image.Image:
    """
    Returns the layer's pixels placed at its offset on a template-sized
    transparent canvas.
    """
    canvas = Image.new("RGBA", canvas_size, (0, 0, 0, 0))
    canvas.paste(layer.image.convert("RGBA"), (layer.xOffset, layer.yOffset))
    return canvas


def save_shape_mask(group_layer, canvas_size: tuple[int, int]) -> None:
    """Saves the template group's layer mask, which cuts the corners."""
    if group_layer.mask is None or not group_layer.applyMask:
        sys.exit(f'The "{TEMPLATE_GROUP_NAME}" group has no active mask')
    shape_mask = Image.new("L", canvas_size, 0)
    shape_mask.paste(
        group_layer.mask.image.convert("L"),
        (group_layer.xOffset, group_layer.yOffset),
    )
    shape_mask.save(OUTPUT_PATH / SHAPE_MASK_FILENAME)


def find_template_group(document: GimpDocument):
    for layer in document.raw_layers:
        if layer.name == TEMPLATE_GROUP_NAME and layer.isGroup:
            return layer
    sys.exit(f'No "{TEMPLATE_GROUP_NAME}" group in {TEMPLATE_PATH}')


def find_template_layers(document: GimpDocument):
    """
    Returns the direct children of the template group, top layer first.
    """
    layers = document.raw_layers
    group_index = next(
        (
            layer_index
            for layer_index, layer in enumerate(layers)
            if layer.name == TEMPLATE_GROUP_NAME and layer.isGroup
        ),
        None,
    )
    if group_index is None or group_index + 1 >= len(layers):
        sys.exit(f'No "{TEMPLATE_GROUP_NAME}" group in {TEMPLATE_PATH}')
    # the first layer after a group is its top child
    group_path = layers[group_index + 1].itemPath[:-1]
    return [
        layer
        for layer in layers[group_index + 1 :]
        if layer.itemPath is not None
        and len(layer.itemPath) == len(group_path) + 1
        and layer.itemPath[:-1] == group_path
    ]


def main() -> None:
    document = GimpDocument(str(TEMPLATE_PATH))
    canvas_size = (document.width, document.height)
    if canvas_size != (AVATAR_WIDTH, AVATAR_HEIGHT):
        sys.exit(f"Template must be {AVATAR_WIDTH}x{AVATAR_HEIGHT} px")

    OUTPUT_PATH.mkdir(parents=True, exist_ok=True)
    for old_file in OUTPUT_PATH.glob("*.png"):
        old_file.unlink()

    save_shape_mask(find_template_group(document), canvas_size)

    layers_to_apply = []
    found_player_layer = False
    for layer in find_template_layers(document):
        if layer.name == PLAYER_IMAGE_LAYER_NAME:
            found_player_layer = True
            continue
        if found_player_layer or not layer.visible:
            continue
        layer_image = layer_on_canvas(layer, canvas_size)
        if layer_image.getchannel("A").getbbox() is None:
            print(f'Skipping empty layer "{layer.name}"')
            continue
        mode_name = layer.blendMode.value
        if mode_name not in SUPPORTED_MODES:
            sys.exit(f'Layer "{layer.name}" uses unsupported mode {mode_name}')
        layers_to_apply.append(
            (
                {
                    "name": layer.name,
                    "mode": SUPPORTED_MODES[mode_name],
                    "opacity": round(layer.opacity, 4),
                },
                layer_image,
            )
        )

    if not found_player_layer:
        sys.exit(f'No "{PLAYER_IMAGE_LAYER_NAME}" layer in the template')

    # bottom layer first: the order they are applied in
    layers_to_apply.reverse()
    manifest = []
    for layer_index, (layer_entry, layer_image) in enumerate(layers_to_apply):
        layer_entry["file"] = f"{layer_index:02d}.png"
        layer_image.save(OUTPUT_PATH / layer_entry["file"])
        manifest.append(layer_entry)

    with open(OUTPUT_PATH / MANIFEST_FILENAME, "w", encoding="utf-8") as file:
        json.dump(manifest, file, indent=2)
        file.write("\n")
    for layer_entry in manifest:
        print(
            f'{layer_entry["file"]}  {layer_entry["mode"]:<10} '
            f'{layer_entry["opacity"]:<6}  {layer_entry["name"]}'
        )


if __name__ == "__main__":
    main()

from PIL import Image

from pysaic.avatar.layer_modes import (
    LAYER_MODES,
    linear_to_srgb,
    srgb_to_linear,
)
from pysaic.avatar.steps import apply_template_layers, cut_corners
from pysaic.constants import AVATAR_SIZE

OPAQUE_GREY = (srgb_to_linear(0.5),) * 3 + (1.0,)
OPAQUE_WHITE = (1.0, 1.0, 1.0, 1.0)


def test_soft_light_matches_gimp_formula():
    # GIMP: (1 - in) * in * layer + in * screen, on sRGB values
    result = LAYER_MODES["soft_light"](OPAQUE_GREY, OPAQUE_WHITE, 1.0)

    assert round(linear_to_srgb(result[0]), 4) == 0.75
    assert result[3] == 1.0


def test_clip_to_backdrop_modes_keep_transparent_backdrop():
    transparent = (0.2, 0.3, 0.4, 0.0)

    for mode_name in ("soft_light", "multiply"):
        assert (
            LAYER_MODES[mode_name](transparent, OPAQUE_WHITE, 1.0)
            == transparent
        )


def test_normal_mixes_in_linear_light():
    black = (0.0, 0.0, 0.0, 1.0)

    result = LAYER_MODES["normal"](black, OPAQUE_WHITE, 0.5)

    assert result[0] == 0.5  # linear half, not sRGB half
    assert result[3] == 1.0


def test_avatar_has_avatar_size_and_cut_corners():
    player_image = Image.new("RGBA", AVATAR_SIZE, (200, 100, 50, 255))

    avatar = cut_corners(apply_template_layers(player_image))

    assert avatar.size == AVATAR_SIZE
    assert avatar.getpixel((0, 0))[3] == 0
    assert (
        avatar.getpixel((AVATAR_SIZE[0] // 2, AVATAR_SIZE[1] // 2))[3] == 255
    )

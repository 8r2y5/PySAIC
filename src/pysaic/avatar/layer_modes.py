"""
GIMP 2.10 layer modes used by the avatar template, done the way GIMP does
them: layers are mixed in linear light, Multiply blends linear values and
Soft light blends perceptual (sRGB) values.

Pixels are (red, green, blue, alpha) tuples of floats in 0..1, with the
colour channels in linear light.
"""

from typing import Callable

LinearPixel = tuple[float, float, float, float]
BlendFunction = Callable[[float, float], float]
CompositeFunction = Callable[[LinearPixel, LinearPixel, float], LinearPixel]


def srgb_to_linear(value: float) -> float:
    if value <= 0.04045:
        return value / 12.92
    return ((value + 0.055) / 1.055) ** 2.4


def linear_to_srgb(value: float) -> float:
    value = max(0.0, min(1.0, value))
    if value <= 0.0031308:
        return value * 12.92
    return 1.055 * value ** (1 / 2.4) - 0.055


SRGB_BYTE_TO_LINEAR = [srgb_to_linear(byte / 255) for byte in range(256)]


def blend_multiply(backdrop_color: float, layer_color: float) -> float:
    return backdrop_color * layer_color


def blend_soft_light(backdrop_color: float, layer_color: float) -> float:
    backdrop_srgb = linear_to_srgb(backdrop_color)
    layer_srgb = linear_to_srgb(layer_color)
    multiply = backdrop_srgb * layer_srgb
    screen = 1 - (1 - backdrop_srgb) * (1 - layer_srgb)
    blended_srgb = (1 - backdrop_srgb) * multiply + backdrop_srgb * screen
    return srgb_to_linear(blended_srgb)


def composite_normal(
    backdrop: LinearPixel, layer: LinearPixel, opacity: float
) -> LinearPixel:
    """GIMP Normal: layer over backdrop."""
    layer_alpha = layer[3] * opacity
    backdrop_alpha = backdrop[3]
    result_alpha = layer_alpha + backdrop_alpha * (1 - layer_alpha)
    if result_alpha == 0:
        return (0.0, 0.0, 0.0, 0.0)
    return tuple(
        (
            layer[channel] * layer_alpha
            + backdrop[channel] * backdrop_alpha * (1 - layer_alpha)
        )
        / result_alpha
        for channel in range(3)
    ) + (result_alpha,)


def composite_merge(
    backdrop: LinearPixel, layer: LinearPixel, opacity: float
) -> LinearPixel:
    """GIMP Merge (gimpoperationmerge.c)."""
    layer_alpha = layer[3] * opacity
    backdrop_alpha = min(backdrop[3], 1 - layer_alpha)
    result_alpha = backdrop_alpha + layer_alpha
    if result_alpha == 0:
        return backdrop[:3] + (0.0,)
    ratio = layer_alpha / result_alpha
    return tuple(
        backdrop[channel] + (layer[channel] - backdrop[channel]) * ratio
        for channel in range(3)
    ) + (result_alpha,)


def clip_to_backdrop(blend_function: BlendFunction) -> CompositeFunction:
    """
    GIMP's default for Multiply and Soft light: blend, then mix with the
    backdrop by layer alpha * opacity, keeping the backdrop's alpha.
    """

    def composite(
        backdrop: LinearPixel, layer: LinearPixel, opacity: float
    ) -> LinearPixel:
        layer_alpha = layer[3] * opacity
        if backdrop[3] == 0 or layer_alpha == 0:
            return backdrop
        return tuple(
            blend_function(backdrop[channel], layer[channel]) * layer_alpha
            + backdrop[channel] * (1 - layer_alpha)
            for channel in range(3)
        ) + (backdrop[3],)

    return composite


LAYER_MODES: dict[str, CompositeFunction] = {
    "normal": composite_normal,
    "merge": composite_merge,
    "multiply": clip_to_backdrop(blend_multiply),
    "soft_light": clip_to_backdrop(blend_soft_light),
}

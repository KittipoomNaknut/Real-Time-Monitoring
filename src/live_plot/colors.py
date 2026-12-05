"""
Color Palette & Theme System — All colors in BGR format (OpenCV convention).

Design principles:
  - Vibrant series colors with high mutual perceptual distance
  - Dark theme optimized for low eye strain during monitoring
  - Light theme available for screenshots/presentations
  - All colors stored as BGR tuples for direct use with OpenCV
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class Theme:
    """Complete color theme for the plot."""

    name: str

    # Background & structural elements
    bg: tuple[int, int, int]
    grid_major: tuple[int, int, int]
    grid_minor: tuple[int, int, int]
    grid_center: tuple[int, int, int]
    border: tuple[int, int, int]

    # Text
    axis_label: tuple[int, int, int]
    title: tuple[int, int, int]
    value_text: tuple[int, int, int]
    fps_text: tuple[int, int, int]

    # Legend overlay
    legend_bg: tuple[int, int, int]
    legend_alpha: float = 0.7  # blend weight for semi-transparent box

    # Data series palette (up to 8 distinguishable colors)
    series_colors: tuple[tuple[int, int, int], ...] = ()


# ────────────────────────────────────────────────────────────
# Built-in Themes
# ────────────────────────────────────────────────────────────

# Palettes: validated categorical order (CVD-safe adjacent pairs, >=3:1 on the
# surface); chrome follows the hairline grid / secondary-ink convention.

DARK_THEME = Theme(
    name="dark",
    bg=(25, 25, 25),  # #191919
    grid_major=(48, 48, 48),  # hairline gridline #303030
    grid_minor=(38, 38, 38),  # time ticks #262626
    grid_center=(71, 71, 71),  # baseline / zero line #474747
    border=(71, 71, 71),
    axis_label=(156, 156, 156),  # secondary ink #9c9c9c
    title=(239, 239, 239),  # primary ink #efefef
    value_text=(239, 239, 239),
    fps_text=(107, 107, 107),
    legend_bg=(32, 32, 32),
    legend_alpha=0.9,
    series_colors=(
        (237, 140, 51),  # blue #338ced
        (36, 102, 231),  # orange #e76624
        (136, 168, 0),  # aqua #00a888
        (5, 142, 210),  # yellow #d28e05
        (139, 77, 226),  # magenta #e24d8b
        (35, 172, 10),  # green #0aac23
        (239, 135, 152),  # violet #9887ef
        (99, 98, 235),  # red #eb6263
    ),
)

LIGHT_THEME = Theme(
    name="light",
    bg=(255, 255, 255),  # #ffffff
    grid_major=(231, 231, 231),  # hairline gridline #e7e7e7
    grid_minor=(240, 240, 240),  # time ticks #f0f0f0
    grid_center=(194, 194, 194),  # baseline / zero line #c2c2c2
    border=(194, 194, 194),
    axis_label=(102, 102, 102),  # secondary ink #666666
    title=(25, 25, 25),  # primary ink #191919
    value_text=(25, 25, 25),
    fps_text=(156, 156, 156),
    legend_bg=(249, 249, 249),
    legend_alpha=0.9,
    series_colors=(
        (224, 125, 37),  # blue #257de0
        (48, 114, 244),  # orange #f47230
        (148, 184, 0),  # aqua #00b894
        (0, 166, 242),  # yellow #f2a600
        (172, 127, 238),  # magenta #ee7fac
        (23, 138, 0),  # green #008a17
        (226, 76, 106),  # violet #6a4ce2
        (71, 70, 236),  # red #ec4647
    ),
)

MIDNIGHT_THEME = Theme(
    name="midnight",
    bg=(42, 23, 15),  # #0f172a
    grid_major=(59, 41, 30),  # hairline gridline #1e293b
    grid_minor=(58, 34, 24),  # time ticks #18223a
    grid_center=(85, 65, 51),  # baseline / zero line #334155
    border=(85, 65, 51),
    axis_label=(184, 163, 148),  # secondary ink #94a3b8
    title=(252, 250, 248),  # primary ink #f8fafc
    value_text=(252, 250, 248),
    fps_text=(105, 85, 71),
    legend_bg=(51, 28, 19),
    legend_alpha=0.9,
    series_colors=(
        (237, 140, 51),  # blue #338ced
        (36, 102, 231),  # orange #e76624
        (136, 168, 0),  # aqua #00a888
        (5, 142, 210),  # yellow #d28e05
        (139, 77, 226),  # magenta #e24d8b
        (35, 172, 10),  # green #0aac23
        (239, 135, 152),  # violet #9887ef
        (99, 98, 235),  # red #eb6263
    ),
)

# Registry of all themes
THEMES: dict[str, Theme] = {
    "dark": DARK_THEME,
    "light": LIGHT_THEME,
    "midnight": MIDNIGHT_THEME,
}


def get_theme(name: str) -> Theme:
    """Get a theme by name. Raises KeyError if not found."""
    if name not in THEMES:
        available = ", ".join(THEMES.keys())
        raise KeyError(f"Theme '{name}' not found. Available: {available}")
    return THEMES[name]


def register_theme(theme: Theme) -> None:
    """Register a custom theme."""
    THEMES[theme.name] = theme

"""
Configuration — Dataclasses for plot and series settings.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum


class AutoScaleMode(Enum):
    """Y-axis scaling behavior."""

    FIXED = "fixed"  # Use user-defined y_min/y_max
    AUTO = "auto"  # Fit to visible data each frame
    AUTO_EXPAND = "expand"  # Only expand range, never shrink
    FIXED_EXPAND = "fixed_expand"  # y_min..y_max, widened while data is outside it


@dataclass
class SeriesConfig:
    """Visual configuration for a single data series."""

    label: str = ""
    color: tuple[int, int, int] | None = None  # None: next color of the theme palette
    line_width: int = 1
    show_dot: bool = True
    dot_radius: int = 3
    show_value: bool = True
    show_glow: bool = False


# Status colors (BGR), fixed across themes: never reused for series
STATUS_COLORS: dict[str, tuple[int, int, int]] = {
    "good": (35, 172, 10),  # #0aac23
    "warning": (21, 179, 251),  # #fbb315
    "serious": (89, 138, 241),  # #f18a59
    "critical": (61, 60, 220),  # #dc3c3d
}
STATUS_RANK = {"good": 0, "warning": 1, "serious": 2, "critical": 3}


@dataclass
class Zone:
    """A shaded value range: lo..hi (None = unbounded) with a status level.

    level: "good" | "warning" | "serious" | "critical". ``color`` overrides
    the level's color. Shown as a faint band behind the data; the header
    flags a series whose latest value sits in a non-good zone.
    """

    lo: float | None
    hi: float | None
    level: str = "warning"
    label: str = ""
    color: tuple[int, int, int] | None = None

    def __post_init__(self):
        if self.level not in STATUS_RANK:
            raise ValueError(f"level must be one of {list(STATUS_RANK)}, got {self.level!r}")
        if self.lo is not None and self.hi is not None and self.lo > self.hi:
            self.lo, self.hi = self.hi, self.lo
        if self.color is None:
            self.color = STATUS_COLORS[self.level]

    def contains(self, v: float) -> bool:
        return (self.lo is None or v >= self.lo) and (self.hi is None or v <= self.hi)


@dataclass
class Threshold:
    """A horizontal limit line that can raise an alarm.

    Alarm when a sample goes above ``value`` (``above=True``) or below it.
    ``hysteresis``: once in breach, the value must come back past
    ``value -/+ hysteresis`` to clear (no flapping around the limit).
    ``delay``: the breach must last this many seconds before the alarm
    is raised (ignores short spikes).
    ``on_alarm(series_name, value, threshold)`` fires once when the alarm
    is raised and ``on_clear(...)`` once when it clears; checked on every
    sample.
    """

    value: float
    label: str = ""
    color: tuple[int, int, int] = (61, 60, 220)  # status "critical" #dc3c3d (BGR)
    above: bool = True
    on_alarm: Callable[[str, float, Threshold], None] | None = None
    hysteresis: float = 0.0
    delay: float = 0.0
    on_clear: Callable[[str, float, Threshold], None] | None = None
    show_line: bool = True  # False: alarm (border, callbacks, log) without the dashed line

    def __post_init__(self):
        if self.hysteresis < 0 or self.delay < 0:
            raise ValueError("hysteresis and delay must be >= 0")


@dataclass
class PlotConfig:
    """
    Master configuration for the plot window.

    Layout diagram:
    ┌────────────────────────── width ──────────────────────────┐
    │                      margin_top                           │
    │   ┌── title ──┐                    ┌─ current values ─┐  │
    │ m ├───────────┴────────────────────┴──────────────────┤ m │
    │ a │                                                    │ a │
    │ r │              PLOT AREA                             │ r │
    │ g │           (plot_w × plot_h)                        │ g │
    │ _ │                                                    │ _ │
    │ l │  Y labels    data lines    legend                  │ r │
    │   ├────────────────────────────────────────────────────┤   │
    │   │                    margin_bottom        FPS / keys │   │
    └───┴────────────────────────────────────────────────────┴───┘
    """

    # ── Dimensions ──
    width: int = 800
    height: int = 480

    # ── Margins ──
    margin_left: int = 64
    margin_top: int = 50
    margin_right: int = 20
    margin_bottom: int = 40

    # ── Y-axis ──
    y_min: float = 0.0
    y_max: float = 100.0
    auto_scale: AutoScaleMode = AutoScaleMode.FIXED
    auto_scale_padding: float = 0.1
    y_min_span: float = 0.0  # auto-scale never zooms in closer than this range (hides noise)
    y_floor: float | None = None  # auto-scale never goes below / above these
    y_ceil: float | None = None
    smooth_auto_scale: bool = True  # animate y-axis transitions
    auto_scale_speed: float = 0.15  # lerp factor (0=frozen, 1=instant)

    # ── Data ──
    buffer_size: int | None = None  # samples kept; None = 200, or 100_000 with time_window
    stale_after: float | None = None  # seconds without data -> "NO DATA" (None = off)
    time_window: float | None = None  # seconds; set to plot against time instead of index
    min_update_interval: float = 0  # deprecated, ignored: use push() + refresh()

    # ── Grid ──
    grid_x_spacing: int = 50
    grid_y_divisions: int = 5  # target number of round-number ticks

    # ── Visual ──
    title: str = ""
    theme: str = "dark"  # "dark", "light", "midnight", or custom
    show_fps: bool = True
    show_legend: bool = True
    readout: str | None = None  # series shown as a large number at the top right
    #   (its size follows margin_top: e.g. margin_top=90 for a bigger number)
    readout_unit: str = ""  # unit printed after the readout, e.g. "cm"
    show_stats: bool = False  # min/avg/max/σ card for the visible data (I key toggles)
    show_zero_line: bool = True
    show_shortcuts_hint: bool = True  # show keyboard shortcut hints
    antialiased: bool = True
    invert_y: bool = True

    # ── Interaction ──
    enable_mouse_tooltip: bool = True
    enable_keyboard: bool = True
    screenshot_dir: str = "."  # directory for screenshots

    # ── Frame rate ──
    target_fps: int = 60  # 0 = unlimited

    # ── Display ──
    scale: float | None = None  # HiDPI render scale; None = LIVEPLOT_SCALE env or detected

    # ── Computed properties ──
    @property
    def plot_x(self) -> int:
        return self.margin_left

    @property
    def plot_y(self) -> int:
        return self.margin_top

    @property
    def plot_w(self) -> int:
        return self.width - self.margin_left - self.margin_right

    @property
    def plot_h(self) -> int:
        return self.height - self.margin_top - self.margin_bottom

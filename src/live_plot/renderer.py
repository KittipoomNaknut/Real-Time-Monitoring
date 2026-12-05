"""
Renderer — Background caching and drawing pipeline.

Architecture:
=============
    _bg_cache (static)     ──► np.copyto ──► _canvas (per-frame)
    [grid, labels, border]                    [+ series lines]
                                              [+ legend]
                                              [+ tooltips]
                                              [+ FPS/status]

The background is rebuilt only when y-limits change (bg_dirty flag).
This avoids redrawing ~20 grid lines + labels every frame, giving
a ~3-5x speedup over naive full redraw.
"""

from __future__ import annotations

import cv2
import numpy as np

from .colors import Theme, get_theme
from .config import AutoScaleMode, PlotConfig
from .series import Series

TITLE_SCALE = 0.5  # Hershey simplex: ~13 px cap height
LABEL_SCALE = 0.36  # axis ticks, legend, tooltip
VALUE_SCALE = 0.42  # current values in the header


class Renderer:
    """Stateful renderer with background caching."""

    def __init__(self, config: PlotConfig, theme: Theme | None = None):
        self._config = config
        self._theme = theme or get_theme(config.theme)
        self._line_type = cv2.LINE_AA if config.antialiased else cv2.LINE_8

        # Buffers
        self._bg_cache: np.ndarray | None = None
        self._bg_dirty = True
        self._canvas = np.zeros((config.height, config.width, 3), dtype=np.uint8)

        # Y-axis state
        self._display_y_min = config.y_min
        self._display_y_max = config.y_max
        self._target_y_min = config.y_min
        self._target_y_max = config.y_max
        self._thresholds: list = []

    @property
    def canvas(self) -> np.ndarray:
        return self._canvas

    @property
    def theme(self) -> Theme:
        return self._theme

    @theme.setter
    def theme(self, t: Theme) -> None:
        self._theme = t
        self._bg_dirty = True

    @property
    def thresholds(self) -> list:
        return self._thresholds

    @thresholds.setter
    def thresholds(self, items: list) -> None:
        self._thresholds = items
        self._bg_dirty = True

    def mark_dirty(self) -> None:
        """Force background rebuild on next render."""
        self._bg_dirty = True

    def set_y_limits(self, y_min: float, y_max: float) -> None:
        self._config.y_min = y_min
        self._config.y_max = y_max
        self._target_y_min = y_min
        self._target_y_max = y_max
        self._display_y_min = y_min
        self._display_y_max = y_max
        self._bg_dirty = True

    # ──────────────────────────────────────────────────────
    # Main render pipeline
    # ──────────────────────────────────────────────────────
    def render(
        self,
        series_map: dict[str, Series],
        series_order: list[str],
        fps: float = 0.0,
        paused: bool = False,
        mouse_pos: tuple[int, int] | None = None,
        status_text: str = "",
        alarm_color: tuple[int, int, int] | None = None,
    ) -> np.ndarray:
        """Full render pipeline. Returns canvas (H×W×3 uint8 BGR)."""

        cfg = self._config

        # 0. What's on screen: (x fraction 0..1, values) per series
        views = self._visible(series_map, series_order)

        # 1. Auto-scale (visible data only)
        if cfg.auto_scale != AutoScaleMode.FIXED:
            self._compute_auto_scale(views)

        # 2. Smooth Y-axis transition
        if cfg.smooth_auto_scale:
            self._lerp_y_axis()

        # 3. Rebuild background if dirty
        if self._bg_dirty or self._bg_cache is None:
            self._rebuild_background()
            self._bg_dirty = False

        # 4. Blit background
        np.copyto(self._canvas, self._bg_cache)

        px, py = cfg.plot_x, cfg.plot_y
        pw, ph = cfg.plot_w, cfg.plot_h

        # 5. Draw series
        for name, (fx, data) in views.items():
            self._draw_series(series_map[name], fx, data, px, py, pw, ph)

        # 6. Header: legend + current values in one row above the plot
        self._draw_header(series_map, series_order, px, py - 12, px + pw)

        # 8. Mouse tooltip
        if cfg.enable_mouse_tooltip and mouse_pos is not None:
            self._draw_tooltip(series_map, views, mouse_pos, px, py, pw, ph)

        # 8b. Alarm: frame the plot in the breached threshold's color
        if alarm_color is not None:
            cv2.rectangle(self._canvas, (px, py), (px + pw, py + ph), alarm_color, 2, cv2.LINE_8)

        # 9. FPS + status bar
        self._draw_status_bar(fps, paused, status_text)

        return self._canvas

    def _visible(self, series_map: dict[str, Series], order: list[str]) -> dict:
        """Per series: (fx, data) where fx is the x position as a 0..1 fraction.

        Index mode spreads the buffer across the width. Time mode shows the
        last ``time_window`` seconds, anchored at the newest sample of any
        series (so it works with any clock and freezes while paused).
        """
        window = self._config.time_window
        live = [series_map[n] for n in order if n in series_map and series_map[n].count >= 2]
        views = {}
        if window:
            t_end = max((s.latest_time for s in live), default=np.nan)
            if np.isnan(t_end):
                return views
            t_start = t_end - window
        for name in order:
            s = series_map.get(name)
            if s is None or s.count < 2:
                continue
            data = s.get_data()
            if window:
                t = s.get_times()
                i = int(np.searchsorted(t, t_start))
                data, fx = data[i:], (t[i:] - t_start) / window
                if len(data) < 2:
                    continue
            else:
                fx = np.linspace(0.0, 1.0, len(data))
            views[name] = (fx, data)
        return views

    # ──────────────────────────────────────────────────────
    # Background
    # ──────────────────────────────────────────────────────
    def _rebuild_background(self) -> None:
        cfg = self._config
        t = self._theme
        bg = np.zeros((cfg.height, cfg.width, 3), dtype=np.uint8)
        bg[:] = t.bg

        px, py = cfg.plot_x, cfg.plot_y
        pw, ph = cfg.plot_w, cfg.plot_h
        y_min, y_max = self._display_y_min, self._display_y_max

        font = cv2.FONT_HERSHEY_SIMPLEX

        # Vertical ticks only on a time axis (index mode stays clean)
        if cfg.time_window:
            step = _nice_step(cfg.time_window / 5)
            k = 0
            while k * step <= cfg.time_window + 1e-9:
                x = px + int(round(pw * (1 - k * step / cfg.time_window)))
                cv2.line(bg, (x, py), (x, py + ph), t.grid_minor, 1, cv2.LINE_8)
                label = "now" if k == 0 else f"-{_format_seconds(k * step)}"
                tw = cv2.getTextSize(label, font, LABEL_SCALE, 1)[0][0]
                tx = min(max(x - tw // 2, px), px + pw - tw)
                cv2.putText(
                    bg, label, (tx, py + ph + 16), font, LABEL_SCALE, t.axis_label, 1, cv2.LINE_AA
                )
                k += 1

        # Horizontal hairlines at round-number ticks, labels right-aligned to the plot
        for value, label in _y_ticks(y_min, y_max, cfg.grid_y_divisions):
            y_abs = int(round(self._value_to_y(np.array([value]), py, ph)[0]))
            if y_abs < py or y_abs > py + ph:
                continue
            cv2.line(bg, (px, y_abs), (px + pw, y_abs), t.grid_major, 1, cv2.LINE_8)
            tw = cv2.getTextSize(label, font, LABEL_SCALE, 1)[0][0]
            cv2.putText(
                bg, label, (px - tw - 8, y_abs + 4), font, LABEL_SCALE, t.axis_label, 1, cv2.LINE_AA
            )

        # Zero line
        if cfg.show_zero_line and y_min < 0 < y_max:
            zero_y = int(round(self._value_to_y(np.array([0.0]), py, ph)[0]))
            cv2.line(bg, (px, zero_y), (px + pw, zero_y), t.grid_center, 1, cv2.LINE_8)

        # Baseline (no box: the gridlines already frame the data)
        cv2.line(bg, (px, py + ph), (px + pw, py + ph), t.border, 1, cv2.LINE_8)

        # Threshold lines (dashed) with labels
        for th in self._thresholds:
            if not (y_min <= th.value <= y_max):
                continue
            ty = int(self._value_to_y(np.array([th.value]), py, ph)[0])
            for x in range(px, px + pw, 10):
                cv2.line(bg, (x, ty), (min(x + 5, px + pw), ty), th.color, 1, cv2.LINE_8)
            text = f"{th.label} {_format_number(th.value)}".strip()
            tw = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.35, 1)[0][0]
            cv2.putText(
                bg,
                text,
                (px + pw - tw - 4, ty - 4),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.35,
                th.color,
                1,
                self._line_type,
            )

        # Title, top-left
        if cfg.title:
            cv2.putText(bg, cfg.title, (px, 22), font, TITLE_SCALE, t.title, 1, cv2.LINE_AA)

        self._bg_cache = bg

    # ──────────────────────────────────────────────────────
    # Series drawing
    # ──────────────────────────────────────────────────────
    def _draw_series(
        self, series: Series, fx: np.ndarray, data: np.ndarray, px: int, py: int, pw: int, ph: int
    ) -> None:
        color = series.config.color
        # decimate when points outnumber pixels
        if len(data) > 2 * pw:
            fx, data = _decimate_minmax(fx, data, pw)
        x_coords = px + fx * pw
        y_coords = self._value_to_y(data, py, ph)

        # Split into NaN-free runs (vectorized) and draw them in one call
        valid = ~np.isnan(data)
        points = np.column_stack((x_coords, np.where(valid, y_coords, 0))).astype(np.int32)
        if valid.all():
            segments = [points]
        else:
            idx = np.flatnonzero(valid)
            runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
            segments = [points[r] for r in runs if len(r) >= 2]
        if segments:
            cv2.polylines(
                self._canvas, segments, False, color, series.config.line_width, self._line_type
            )

        # Latest point dot with glow
        latest = series.latest
        if series.config.show_dot and not np.isnan(latest):
            x_last = px + int(fx[-1] * pw)
            pt = (x_last, int(self._value_to_y(np.array([latest]), py, ph)[0]))

            rad = series.config.dot_radius
            if series.config.show_glow:
                glow = tuple(
                    c // 4 + b * 3 // 4 for c, b in zip(color, self._theme.bg, strict=True)
                )
                cv2.circle(self._canvas, pt, rad + 5, glow, -1, self._line_type)
            # 2px ring in the surface color separates the marker from the line
            cv2.circle(self._canvas, pt, rad + 2, self._theme.bg, -1, self._line_type)
            cv2.circle(self._canvas, pt, rad, color, -1, self._line_type)

    def _value_to_y(self, values: np.ndarray, py: int, ph: int) -> np.ndarray:
        """Map data values to pixel rows (clipped to the plot area)."""
        y_min, y_max = self._display_y_min, self._display_y_max
        y_range = y_max - y_min if y_max != y_min else 1.0
        y_norm = np.clip((values - y_min) / y_range, 0.0, 1.0)
        return py + ((1.0 - y_norm) if self._config.invert_y else y_norm) * ph

    # ──────────────────────────────────────────────────────
    # Legend
    # ──────────────────────────────────────────────────────
    def _draw_header(
        self, series_map: dict, order: list, x0: int, baseline: int, right: int
    ) -> None:
        """One row above the plot: a short color key, the label, the latest value.

        Text stays in ink colors; the color key carries identity.
        """
        cfg, t = self._config, self._theme
        font = cv2.FONT_HERSHEY_SIMPLEX
        names = [n for n in order if n in series_map]
        show_label = cfg.show_legend or len(names) > 1
        x = x0
        for name in names:
            s = series_map[name]
            label = (s.config.label or name) if show_label else ""
            value = ""
            if s.config.show_value:
                v = s.latest
                value = "-" if np.isnan(v) else _format_number(v)
            if not label and not value:
                continue
            lw = cv2.getTextSize(label, font, LABEL_SCALE, 1)[0][0] if label else 0
            vw = cv2.getTextSize(value, font, VALUE_SCALE, 1)[0][0] if value else 0
            width = 14 + lw + (6 if label and value else 0) + vw
            if x + width > right:
                break  # no room: drop the rest rather than overlap
            cv2.line(self._canvas, (x, baseline - 4), (x + 9, baseline - 4), s.config.color, 2)
            cx = x + 14
            if label:
                cv2.putText(
                    self._canvas,
                    label,
                    (cx, baseline),
                    font,
                    LABEL_SCALE,
                    t.axis_label,
                    1,
                    cv2.LINE_AA,
                )
                cx += lw + 6
            if value:
                cv2.putText(
                    self._canvas,
                    value,
                    (cx, baseline),
                    font,
                    VALUE_SCALE,
                    t.value_text,
                    1,
                    cv2.LINE_AA,
                )
            x += width + 18

    # ──────────────────────────────────────────────────────
    # Mouse tooltip
    # ──────────────────────────────────────────────────────
    def _draw_tooltip(
        self,
        series_map: dict,
        views: dict,
        mouse_pos: tuple[int, int],
        px: int,
        py: int,
        pw: int,
        ph: int,
    ) -> None:
        """Draw vertical crosshair line and value at mouse X position."""
        mx, my = mouse_pos
        cfg = self._config
        t = self._theme

        # Only if mouse is inside plot area
        if not (px <= mx <= px + pw and py <= my <= py + ph):
            return

        # Crosshair
        cv2.line(self._canvas, (mx, py), (mx, py + ph), t.grid_center, 1, cv2.LINE_8)

        font = cv2.FONT_HERSHEY_SIMPLEX
        frac = (mx - px) / pw
        rows = []  # (color, label, value text)
        for name, (fx, data) in views.items():
            series = series_map[name]
            # nearest sample at or after the mouse x
            idx = min(int(np.searchsorted(fx, frac)), len(data) - 1)
            val = data[idx]
            if np.isnan(val):
                continue
            y_pixel = int(self._value_to_y(np.array([val]), py, ph)[0])
            cv2.circle(self._canvas, (mx, y_pixel), 6, t.bg, -1, self._line_type)
            cv2.circle(self._canvas, (mx, y_pixel), 4, series.config.color, -1, self._line_type)
            rows.append((series.config.color, series.config.label or name, _format_number(val)))
        if not rows:
            return

        # Card: optional time line, then swatch + label + value per series
        header = None
        if cfg.time_window:
            ago = (1.0 - frac) * cfg.time_window
            header = "now" if ago < 1e-3 else f"-{_format_seconds(round(ago, 2))}"
        line_h, pad = 18, 8
        label_w = max(cv2.getTextSize(r[1], font, LABEL_SCALE, 1)[0][0] for r in rows)
        value_w = max(cv2.getTextSize(r[2], font, LABEL_SCALE, 1)[0][0] for r in rows)
        w = pad * 2 + 14 + label_w + 12 + value_w
        h = pad * 2 + line_h * (len(rows) + (header is not None)) - 4
        bx = mx + 12 if mx + 12 + w <= px + pw else mx - 12 - w
        by = py + 8
        cv2.rectangle(self._canvas, (bx, by), (bx + w, by + h), t.legend_bg, -1)
        cv2.rectangle(self._canvas, (bx, by), (bx + w, by + h), t.grid_center, 1)
        ty = by + pad + 10
        if header is not None:
            cv2.putText(
                self._canvas,
                header,
                (bx + pad, ty),
                font,
                LABEL_SCALE,
                t.axis_label,
                1,
                cv2.LINE_AA,
            )
            ty += line_h
        for color, label, value in rows:
            cv2.rectangle(self._canvas, (bx + pad, ty - 8), (bx + pad + 8, ty), color, -1)
            cv2.putText(
                self._canvas,
                label,
                (bx + pad + 14, ty),
                font,
                LABEL_SCALE,
                t.axis_label,
                1,
                cv2.LINE_AA,
            )
            vw = cv2.getTextSize(value, font, LABEL_SCALE, 1)[0][0]
            cv2.putText(
                self._canvas,
                value,
                (bx + w - pad - vw, ty),
                font,
                LABEL_SCALE,
                t.value_text,
                1,
                cv2.LINE_AA,
            )
            ty += line_h

    # ──────────────────────────────────────────────────────
    # Status bar
    # ──────────────────────────────────────────────────────
    def _draw_status_bar(self, fps: float, paused: bool, status_text: str) -> None:
        cfg = self._config
        t = self._theme
        font = cv2.FONT_HERSHEY_SIMPLEX
        y = cfg.height - 12

        parts = []
        if cfg.show_fps:
            parts.append(f"{fps:.0f} FPS")
        if paused:
            parts.append("PAUSED")
        if status_text:
            parts.append(status_text)

        # Left side: hints
        if cfg.show_shortcuts_hint:
            hint = "[S]ave [E]xport [P]ause [R]eset [Q]uit"
            cv2.putText(self._canvas, hint, (8, y), font, 0.33, t.fps_text, 1, cv2.LINE_AA)

        # Right side: FPS + status
        right_text = " | ".join(parts)
        ts = cv2.getTextSize(right_text, font, 0.38, 1)[0]
        cv2.putText(
            self._canvas,
            right_text,
            (cfg.width - ts[0] - 10, y),
            font,
            0.38,
            t.fps_text,
            1,
            self._line_type,
        )

    # ──────────────────────────────────────────────────────
    # Auto-scale helpers
    # ──────────────────────────────────────────────────────
    def _compute_auto_scale(self, views: dict) -> None:
        all_min, all_max = float("inf"), float("-inf")

        for _, data in views.values():
            lo, hi = float(np.fmin.reduce(data)), float(np.fmax.reduce(data))
            if not np.isnan(lo):
                all_min = min(all_min, lo)
                all_max = max(all_max, hi)

        if all_min == float("inf"):
            return

        pad = self._config.auto_scale_padding
        data_range = all_max - all_min
        if data_range < 1e-6:
            data_range = 1.0

        new_min = all_min - data_range * pad
        new_max = all_max + data_range * pad

        if self._config.auto_scale == AutoScaleMode.AUTO_EXPAND:
            new_min = min(new_min, self._target_y_min)
            new_max = max(new_max, self._target_y_max)

        self._target_y_min = new_min
        self._target_y_max = new_max

        if not self._config.smooth_auto_scale:
            if new_min != self._display_y_min or new_max != self._display_y_max:
                self._display_y_min = new_min
                self._display_y_max = new_max
                self._bg_dirty = True

    def _lerp_y_axis(self) -> None:
        """Smooth transition for auto-scale using linear interpolation."""
        a = self._config.auto_scale_speed
        old_min, old_max = self._display_y_min, self._display_y_max

        self._display_y_min += (self._target_y_min - self._display_y_min) * a
        self._display_y_max += (self._target_y_max - self._display_y_max) * a

        # Only rebuild bg if change is visible (>0.1 pixel difference)
        cfg = self._config
        threshold = (self._display_y_max - self._display_y_min) / max(cfg.plot_h, 1) * 0.1
        if (
            abs(self._display_y_min - old_min) > threshold
            or abs(self._display_y_max - old_max) > threshold
        ):
            self._bg_dirty = True


# ──────────────────────────────────────────────────────
# Utility
# ──────────────────────────────────────────────────────
def _format_number(val: float) -> str:
    """Smart number formatting for labels."""
    av = abs(val)
    if av >= 1000:
        return f"{val:.0f}"
    elif av >= 10:
        return f"{val:.1f}"
    elif av >= 1:
        return f"{val:.2f}"
    else:
        return f"{val:.3f}"


def _decimate_minmax(
    fx: np.ndarray, data: np.ndarray, columns: int
) -> tuple[np.ndarray, np.ndarray]:
    """
    Reduce samples to a (min, max) pair per pixel column.

    Drawing 100k points into 700 pixels wastes time and looks identical to
    drawing each column's min and max: the envelope (spikes included) is kept.
    ``fx`` (0..1, nondecreasing) gives each sample's x. Returns (fx, values)
    with 2 points per non-empty column. All-NaN columns stay NaN (gaps).
    """
    n = len(data)
    # first sample of each column, O(columns log n); empty columns collapse
    edges = np.searchsorted(fx, np.arange(columns) / columns)
    starts = np.unique(edges[edges < n])
    lo = np.fmin.reduceat(data, starts)
    hi = np.fmax.reduceat(data, starts)
    col = np.minimum(np.floor(fx[starts] * columns), columns - 1)
    return np.repeat((col + 0.5) / columns, 2), np.column_stack((lo, hi)).ravel()


def _y_ticks(lo: float, hi: float, target: int) -> list[tuple[float, str]]:
    """Round-number ticks covering [lo, hi], about ``target`` of them, uniform decimals."""
    if not (np.isfinite(lo) and np.isfinite(hi)) or hi <= lo:
        return []
    span, target = hi - lo, max(target, 2)
    mag = 10 ** np.floor(np.log10(span / target))
    # the 1/2/5 step whose tick count lands closest to the target
    step = float(min((m * mag for m in (1, 2, 5, 10)), key=lambda st: abs(span / st - target)))
    decimals = max(0, -int(np.floor(np.log10(step))))
    first = np.ceil(lo / step - 1e-9) * step
    ticks = []
    for v in np.arange(first, hi + step * 1e-6, step):
        v = 0.0 if abs(v) < step * 1e-6 else float(v)  # no "-0.0"
        ticks.append((v, f"{v:,.{decimals}f}"))
    return ticks


def _nice_step(raw: float) -> float:
    """Round up to 1, 2 or 5 x 10^k (tick spacing)."""
    mag = 10 ** np.floor(np.log10(raw))
    for m in (1, 2, 5, 10):
        if raw <= m * mag:
            return float(m * mag)
    return float(10 * mag)


def _format_seconds(sec: float) -> str:
    if sec >= 3600:
        return f"{sec / 3600:g}h"
    if sec >= 60:
        return f"{sec / 60:g}m"
    if sec >= 1:
        return f"{sec:g}s"
    return f"{sec * 1000:g}ms"

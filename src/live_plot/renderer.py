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

from datetime import datetime

import cv2
import numpy as np

from .colors import Theme, get_theme
from .config import STATUS_RANK, AutoScaleMode, PlotConfig
from .series import Series

TITLE_SCALE = 0.5  # Hershey simplex: ~13 px cap height
LABEL_SCALE = 0.36  # axis ticks, legend, tooltip
VALUE_SCALE = 0.42  # current values in the header
READOUT_SCALE = 1.1  # large readout at the default 50 px top margin; grows with margin_top
BAND_ALPHA = 0.28  # opacity of the min/max band for dense series
ZONE_ALPHA = 0.13  # tint of status zones over the surface


class Renderer:
    """Stateful renderer with background caching."""

    def __init__(self, config: PlotConfig, theme: Theme | None = None, scale: float = 1.0):
        self._config = config
        self._theme = theme or get_theme(config.theme)
        self._line_type = cv2.LINE_AA if config.antialiased else cv2.LINE_8

        # HiDPI: config sizes are logical px; draw at scale x physical px
        self._s = s = float(scale)
        self._W, self._H = round(config.width * s), round(config.height * s)
        self._geom = (
            round(config.plot_x * s),
            round(config.plot_y * s),
            round(config.plot_w * s),
            round(config.plot_h * s),
        )
        self._f_title, self._f_label, self._f_value = (
            TITLE_SCALE * s,
            LABEL_SCALE * s,
            VALUE_SCALE * s,
        )

        # Buffers
        self._bg_cache: np.ndarray | None = None
        self._bg_dirty = True
        self._canvas = np.zeros((self._H, self._W, 3), dtype=np.uint8)

        # Y-axis state
        self._display_y_min = config.y_min
        self._display_y_max = config.y_max
        self._target_y_min = config.y_min
        self._target_y_max = config.y_max
        self._thresholds: list = []
        self._zones: list = []
        self._stale: dict[str, float] = {}
        # event markers: (label, timestamp or None, series name, series.total at mark)
        self.markers: list[tuple[str, float | None, str | None, int]] = []
        self._t_start: float | None = None  # left edge of the time window this frame
        self._view: tuple[float, float] | None = None
        self._x_range: tuple[float, float] | None = None  # x span drawn this frame
        self._ref_total = 0
        self.selection: tuple[int, int] | None = None  # right-drag zoom box (pixels)

    @property
    def canvas(self) -> np.ndarray:
        return self._canvas

    @property
    def scale(self) -> float:
        return self._s

    def _u(self, v: float) -> int:
        """Logical px -> physical px."""
        return int(round(v * self._s))

    def _thin(self, logical_width: float) -> int:
        """Stroke width in physical px, rounded down so lines stay fine (1.5x -> 1)."""
        return max(1, int(round(logical_width * self._s - 0.25)))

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

    @property
    def zones(self) -> list:
        return self._zones

    @zones.setter
    def zones(self, items: list) -> None:
        self._zones = items
        self._bg_dirty = True

    @property
    def view(self) -> tuple[float, float] | None:
        """History view (x_lo, x_hi), or None when following live data."""
        return self._view

    @view.setter
    def view(self, v: tuple[float, float] | None) -> None:
        self._view = v
        self._bg_dirty = True  # time ticks depend on the view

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
        stale: dict[str, float] | None = None,
    ) -> np.ndarray:
        """Full render pipeline. Returns canvas (H×W×3 uint8 BGR)."""

        cfg = self._config

        self._stale = stale or {}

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

        px, py, pw, ph = self._geom

        # 5. Draw series
        for name, (fx, data) in views.items():
            self._draw_series(series_map[name], fx, data, px, py, pw, ph, dim=name in self._stale)

        # 5a. Right-drag zoom selection
        if self.selection is not None:
            xa, xb = sorted(self.selection)
            xa, xb = max(xa, px), min(xb, px + pw)
            if xb > xa:
                roi = self._canvas[py : py + ph, xa:xb]
                cv2.addWeighted(roi, 0.75, np.full_like(roi, self._theme.title), 0.25, 0, dst=roi)

        # 5b. Event markers
        if self.markers:
            self._draw_markers(series_map, px, py, pw, ph)

        # 5c. Stats card (visible data only)
        if cfg.show_stats and views:
            self._draw_stats(series_map, views, px, py, pw)

        # 6. Header: legend + current values in one row above the plot,
        #    left of the large readout when there is one
        right = px + pw
        if cfg.readout:
            right = self._draw_readout(series_map.get(cfg.readout), px + pw) - self._u(24)
        self._draw_header(series_map, series_order, px, py - self._u(12), right)

        # 8. Mouse tooltip
        if cfg.enable_mouse_tooltip and mouse_pos is not None:
            self._draw_tooltip(series_map, views, mouse_pos, px, py, pw, ph)

        # 8b. Alarm: frame the plot in the breached threshold's color
        if alarm_color is not None:
            cv2.rectangle(
                self._canvas, (px, py), (px + pw, py + ph), alarm_color, self._u(2), cv2.LINE_8
            )

        # 9. FPS + status bar
        self._draw_status_bar(fps, paused, status_text)

        return self._canvas

    def _visible(self, series_map: dict[str, Series], order: list[str]) -> dict:
        """Per series: (fx, data) where fx is the x position as a 0..1 fraction.

        Live: index mode spreads each buffer across the width; time mode shows
        the last ``time_window`` seconds, anchored at the newest sample of any
        series (any clock; freezes while paused). History (``self.view`` set
        by zoom/pan): the samples whose x lies in view = (lo, hi), where x is
        the timestamp, or in index mode the sample number aligned at the newest.
        """
        window = self._config.time_window
        live = [series_map[n] for n in order if n in series_map and series_map[n].count >= 2]
        views: dict = {}
        self._x_range = None
        if not live:
            return views
        self._ref_total = max(s.total for s in live)
        if window:
            t_end = max(s.latest_time for s in live)
            if np.isnan(t_end):
                return views
            lo, hi = self.view or (t_end - window, t_end)
            self._t_start = lo
            self._x_range = (lo, hi)
        elif self.view:
            lo, hi = self._x_range = self.view
        for name in order:
            s = series_map.get(name)
            if s is None or s.count < 2:
                continue
            data = s.get_data()
            if self._x_range is None:  # live index mode
                views[name] = (np.linspace(0.0, 1.0, len(data)), data)
                continue
            x = s.get_times() if window else self._ref_total - s.count + np.arange(s.count)
            i0, i1 = int(np.searchsorted(x, lo)), int(np.searchsorted(x, hi, side="right"))
            if i1 - i0 >= 2:
                views[name] = ((x[i0:i1] - lo) / (hi - lo), data[i0:i1])
        return views

    def x_bounds(self, series_map: dict, order: list) -> tuple | None:
        """(extent_lo, extent_hi, live_lo, live_hi) in x units, or None without data."""
        live = [series_map[n] for n in order if n in series_map and series_map[n].count >= 2]
        if not live:
            return None
        window = self._config.time_window
        if window:
            t_end = max(s.latest_time for s in live)
            t_first = min(s.get_times()[0] for s in live)
            return t_first, t_end, t_end - window, t_end
        total = max(s.total for s in live)
        n = max(s.count for s in live)
        return total - n, total - 1, total - n, total - 1

    # ──────────────────────────────────────────────────────
    # Background
    # ──────────────────────────────────────────────────────
    def _rebuild_background(self) -> None:
        cfg = self._config
        t = self._theme
        bg = np.zeros((self._H, self._W, 3), dtype=np.uint8)
        u = self._u
        bg[:] = t.bg

        px, py, pw, ph = self._geom
        y_min, y_max = self._display_y_min, self._display_y_max

        font = cv2.FONT_HERSHEY_SIMPLEX

        # Zones: faint status bands behind everything else
        for z in self._zones:
            top = y_max if z.hi is None else min(z.hi, y_max)
            bot = y_min if z.lo is None else max(z.lo, y_min)
            if top <= bot:
                continue
            ya, yb = self._value_to_y(np.array([top, bot]), py, ph).round().astype(int)
            y0, y1 = sorted((int(ya), int(yb)))
            tint = tuple(
                int(c * ZONE_ALPHA + b * (1 - ZONE_ALPHA))
                for c, b in zip(z.color, t.bg, strict=True)
            )
            cv2.rectangle(bg, (px, y0), (px + pw, y1), tint, -1)
            if z.label:
                cv2.putText(
                    bg,
                    z.label,
                    (px + u(6), y0 + u(14)),
                    font,
                    self._f_label * 0.9,
                    z.color,
                    1,
                    cv2.LINE_AA,
                )

        # Vertical ticks only on a time axis (index mode stays clean)
        if cfg.time_window and self._view is not None:  # history: wall-clock ticks
            lo, hi = self._view
            step = _nice_step((hi - lo) / 5)
            for tv in np.arange(np.ceil(lo / step) * step, hi + step * 1e-6, step):
                x = px + int(round((tv - lo) / (hi - lo) * pw))
                cv2.line(bg, (x, py), (x, py + ph), t.grid_minor, 1, cv2.LINE_8)
                label = _clock(tv, step)
                tw = cv2.getTextSize(label, font, self._f_label, 1)[0][0]
                tx = min(max(x - tw // 2, px), px + pw - tw)
                cv2.putText(
                    bg,
                    label,
                    (tx, py + ph + u(16)),
                    font,
                    self._f_label,
                    t.axis_label,
                    1,
                    cv2.LINE_AA,
                )
        elif cfg.time_window:
            step = _nice_time_step(cfg.time_window / 5)
            k = 0
            while k * step <= cfg.time_window + 1e-9:
                x = px + int(round(pw * (1 - k * step / cfg.time_window)))
                cv2.line(bg, (x, py), (x, py + ph), t.grid_minor, 1, cv2.LINE_8)
                label = "now" if k == 0 else f"-{_format_seconds(k * step)}"
                tw = cv2.getTextSize(label, font, self._f_label, 1)[0][0]
                tx = min(max(x - tw // 2, px), px + pw - tw)
                cv2.putText(
                    bg,
                    label,
                    (tx, py + ph + u(16)),
                    font,
                    self._f_label,
                    t.axis_label,
                    1,
                    cv2.LINE_AA,
                )
                k += 1

        # Horizontal hairlines at round-number ticks, labels right-aligned to the plot
        for value, label in _y_ticks(y_min, y_max, cfg.grid_y_divisions):
            y_abs = int(round(self._value_to_y(np.array([value]), py, ph)[0]))
            if y_abs < py or y_abs > py + ph:
                continue
            cv2.line(bg, (px, y_abs), (px + pw, y_abs), t.grid_major, 1, cv2.LINE_8)
            tw = cv2.getTextSize(label, font, self._f_label, 1)[0][0]
            cv2.putText(
                bg,
                label,
                (px - tw - u(8), y_abs + u(4)),
                font,
                self._f_label,
                t.axis_label,
                1,
                cv2.LINE_AA,
            )

        # Zero line
        if cfg.show_zero_line and y_min < 0 < y_max:
            zero_y = int(round(self._value_to_y(np.array([0.0]), py, ph)[0]))
            cv2.line(bg, (px, zero_y), (px + pw, zero_y), t.grid_center, 1, cv2.LINE_8)

        # Baseline (no box: the gridlines already frame the data)
        cv2.line(bg, (px, py + ph), (px + pw, py + ph), t.border, 1, cv2.LINE_8)

        # Threshold lines (dashed) with labels
        for th in self._thresholds:
            if not th.show_line or not (y_min <= th.value <= y_max):
                continue
            ty = int(self._value_to_y(np.array([th.value]), py, ph)[0])
            for x in range(px, px + pw, u(10)):
                cv2.line(bg, (x, ty), (min(x + u(5), px + pw), ty), th.color, 1, cv2.LINE_8)
            text = f"{th.label} {_format_number(th.value)}".strip()
            tw = cv2.getTextSize(text, font, self._f_label, 1)[0][0]
            cv2.putText(
                bg,
                text,
                (px + pw - tw - u(4), ty - u(5)),
                font,
                self._f_label,
                th.color,
                1,
                cv2.LINE_AA,
            )

        # Title, top-left
        if cfg.title:
            cv2.putText(bg, cfg.title, (px, u(22)), font, self._f_title, t.title, 1, cv2.LINE_AA)

        self._bg_cache = bg

    # ──────────────────────────────────────────────────────
    # Series drawing
    # ──────────────────────────────────────────────────────
    def _draw_series(
        self,
        series: Series,
        fx: np.ndarray,
        data: np.ndarray,
        px: int,
        py: int,
        pw: int,
        ph: int,
        dim: bool = False,
    ) -> None:
        color = series.config.color
        if dim:  # stale: fade toward the surface so old data doesn't pass for live
            color = tuple(
                c * 2 // 5 + b * 3 // 5 for c, b in zip(color, self._theme.bg, strict=True)
            )
        x_last = px + int(fx[-1] * pw)
        # More points than pixels: a translucent min/max band (envelope, spikes kept)
        # with a thin per-column mean line instead of a solid block of zig-zags
        if len(data) > 2 * pw:
            xc, lo, hi, data = _decimate_band(fx, data, pw)
            fx = xc
            self._fill_band(
                px + xc * pw, self._value_to_y(lo, py, ph), self._value_to_y(hi, py, ph), color
            )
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
                self._canvas,
                segments,
                False,
                color,
                self._thin(series.config.line_width),
                self._line_type,
            )

        # Latest point dot with glow
        latest = series.latest
        # history view: the newest sample is usually off screen, so no "now" dot
        if series.config.show_dot and not np.isnan(latest) and self._view is None:
            pt = (x_last, int(self._value_to_y(np.array([latest]), py, ph)[0]))

            rad = self._u(series.config.dot_radius)
            if series.config.show_glow:
                glow = tuple(
                    c // 4 + b * 3 // 4 for c, b in zip(color, self._theme.bg, strict=True)
                )
                cv2.circle(self._canvas, pt, rad + self._u(5), glow, -1, self._line_type)
            # 2px ring in the surface color separates the marker from the line
            cv2.circle(self._canvas, pt, rad + self._u(2), self._theme.bg, -1, self._line_type)
            cv2.circle(self._canvas, pt, rad, color, -1, self._line_type)

    def _marker_fx(self, series_map: dict, marker) -> float | None:
        """x fraction (0..1) of a marker, or None when it has scrolled out."""
        label, t, name, total = marker
        window = self._config.time_window
        if window:
            if t is None or self._x_range is None:
                return None
            lo, hi = self._x_range
            fx = (t - lo) / (hi - lo)
        elif self._x_range is not None:  # index-mode history: sample number
            s = series_map.get(name)
            if s is None:
                return None
            lo, hi = self._x_range
            fx = (self._ref_total - s.total + total - 1 - lo) / (hi - lo)
        else:
            s = series_map.get(name)
            if s is None or s.count < 2:
                return None
            local = (total - 1) - (s.total - s.count)  # index of the sample at mark time
            fx = local / (s.count - 1)
        return fx if 0.0 <= fx <= 1.0 else None

    def _draw_markers(self, series_map: dict, px: int, py: int, pw: int, ph: int) -> None:
        """Dashed vertical line + label per marker; labels stagger over 3 rows."""
        t, u, font = self._theme, self._u, cv2.FONT_HERSHEY_SIMPLEX
        fs = self._f_label * 0.95
        row_right = [-(10**9)] * 3
        for marker in self.markers:
            fx = self._marker_fx(series_map, marker)
            if fx is None:
                continue
            x = px + int(round(fx * pw))
            for y in range(py, py + ph, u(8)):
                cv2.line(self._canvas, (x, y), (x, min(y + u(4), py + ph)), t.axis_label, 1)
            label = marker[0]
            if not label:
                continue
            (tw, th), _ = cv2.getTextSize(label, font, fs, 1)
            lx = x + u(5) if x + u(5) + tw <= px + pw else x - u(5) - tw
            row = next((r for r in range(3) if lx > row_right[r] + u(6)), 0)
            row_right[row] = lx + tw
            ly = py + u(16) + row * u(18)
            cv2.rectangle(
                self._canvas, (lx - u(3), ly - th - u(3)), (lx + tw + u(3), ly + u(4)), t.bg, -1
            )
            cv2.putText(self._canvas, label, (lx, ly), font, fs, t.title, 1, cv2.LINE_AA)

    def _draw_stats(self, series_map: dict, views: dict, px: int, py: int, pw: int) -> None:
        """Top-right card: per series min / avg / max / sigma of what is on screen."""
        t, u, font, fs = self._theme, self._u, cv2.FONT_HERSHEY_SIMPLEX, self._f_label
        rows = []
        for name, (_, data) in views.items():
            valid = data[~np.isnan(data)]
            if valid.size == 0:
                continue
            s = series_map[name]
            nums = (valid.min(), valid.mean(), valid.max(), valid.std())
            # one precision per row, from its largest magnitude, so columns line up
            big = max(abs(nums[0]), abs(nums[2]))
            dec = 0 if big >= 1000 else 1 if big >= 10 else 2 if big >= 1 else 3
            rows.append((s.config.color, s.config.label or name, [f"{x:,.{dec}f}" for x in nums]))
        if not rows:
            return
        head = ["min", "avg", "max", "sd"]  # Hershey fonts have no sigma glyph
        text_w = lambda txt: cv2.getTextSize(txt, font, fs, 1)[0][0]  # noqa: E731
        name_w = max(text_w(r[1]) for r in rows)
        col_w = [max(text_w(head[i]), *(text_w(r[2][i]) for r in rows)) for i in range(4)]
        pad, gap, line_h = u(8), u(12), u(17)
        w = pad * 2 + u(14) + name_w + sum(col_w) + gap * 4
        h = pad * 2 + line_h * (len(rows) + 1) - u(4)
        x0, y0 = px + pw - w - u(6), py + u(6)
        cv2.rectangle(self._canvas, (x0, y0), (x0 + w, y0 + h), t.legend_bg, -1)
        cv2.rectangle(self._canvas, (x0, y0), (x0 + w, y0 + h), t.grid_center, 1)
        ty = y0 + pad + u(10)
        cx = x0 + pad + u(14) + name_w + gap
        for i, label in enumerate(head):  # right-aligned column titles
            cv2.putText(
                self._canvas,
                label,
                (cx + col_w[i] - text_w(label), ty),
                font,
                fs,
                t.axis_label,
                1,
                cv2.LINE_AA,
            )
            cx += col_w[i] + gap
        for color, name, nums in rows:
            ty += line_h
            cv2.rectangle(self._canvas, (x0 + pad, ty - u(8)), (x0 + pad + u(8), ty), color, -1)
            cv2.putText(
                self._canvas, name, (x0 + pad + u(14), ty), font, fs, t.axis_label, 1, cv2.LINE_AA
            )
            cx = x0 + pad + u(14) + name_w + gap
            for i, num in enumerate(nums):
                cv2.putText(
                    self._canvas,
                    num,
                    (cx + col_w[i] - text_w(num), ty),
                    font,
                    fs,
                    t.value_text,
                    1,
                    cv2.LINE_AA,
                )
                cx += col_w[i] + gap

    def _zone_for(self, v: float):
        """Most severe non-good zone containing v, or None."""
        if np.isnan(v):
            return None
        hits = [z for z in self._zones if z.level != "good" and z.contains(v)]
        return max(hits, key=lambda z: STATUS_RANK[z.level]) if hits else None

    def _fill_band(self, xs: np.ndarray, y_lo: np.ndarray, y_hi: np.ndarray, color) -> None:
        """Alpha-fill between two curves (NaN columns split the band), plot area only."""
        valid = ~np.isnan(y_lo)
        if not valid.any():
            return
        idx = np.flatnonzero(valid)
        runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
        px, py, pw, ph = self._geom
        polys = []
        for run in runs:
            x = xs[run] - px
            top = np.column_stack((x, y_hi[run] - py))
            bottom = np.column_stack((x, y_lo[run] - py))[::-1]
            polys.append(np.vstack((top, bottom)).astype(np.int32))
        roi = self._canvas[py : py + ph + 1, px : px + pw + 1]
        layer = roi.copy()
        cv2.fillPoly(layer, polys, color, self._line_type)
        cv2.addWeighted(layer, BAND_ALPHA, roi, 1 - BAND_ALPHA, 0, dst=roi)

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
        cfg, t, u = self._config, self._theme, self._u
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
            lw = cv2.getTextSize(label, font, self._f_label, 1)[0][0] if label else 0
            vw = cv2.getTextSize(value, font, self._f_value, 1)[0][0] if value else 0
            zone = self._zone_for(s.latest)
            tag = (zone.label or zone.level).upper() if zone else ""
            tag_color = zone.color if zone else None
            if name in self._stale:  # stale outranks zones: the value is old
                # neutral ink + hollow dot: "absent", never mistaken for a series color
                tag = f"NO DATA {_format_age(self._stale[name])}"
                tag_color = t.axis_label
            tw = cv2.getTextSize(tag, font, self._f_label, 1)[0][0] if tag else 0
            width = u(14) + lw + (u(6) if label and value else 0) + vw + (u(18) + tw if tag else 0)
            if x + width > right:
                break  # no room: drop the rest rather than overlap
            ky = baseline - u(4)
            cv2.line(self._canvas, (x, ky), (x + u(9), ky), s.config.color, self._thin(2))
            cx = x + u(14)
            if label:
                cv2.putText(
                    self._canvas,
                    label,
                    (cx, baseline),
                    font,
                    self._f_label,
                    t.axis_label,
                    1,
                    cv2.LINE_AA,
                )
                cx += lw + u(6)
            if value:
                cv2.putText(
                    self._canvas,
                    value,
                    (cx, baseline),
                    font,
                    self._f_value,
                    t.axis_label if name in self._stale else t.value_text,
                    1,
                    cv2.LINE_AA,
                )
                cx += vw
            if tag:  # status = color dot + word, never color alone
                cv2.circle(
                    self._canvas,
                    (cx + u(10), baseline - u(4)),
                    u(3),
                    tag_color,
                    1 if name in self._stale else -1,
                    self._line_type,
                )
                cv2.putText(
                    self._canvas,
                    tag,
                    (cx + u(17), baseline),
                    font,
                    self._f_label,
                    tag_color,
                    1,
                    cv2.LINE_AA,
                )
            x += width + u(18)

    def _draw_readout(self, series: Series | None, right: int) -> int:
        """Latest value of ``series`` as a large number, right-aligned. Returns its left x."""
        cfg, t, u = self._config, self._theme, self._u
        font = cv2.FONT_HERSHEY_SIMPLEX
        v = series.latest if series is not None else float("nan")
        text = "-" if np.isnan(v) else _format_number(v)
        stale = series is None or np.isnan(v) or cfg.readout in self._stale
        # sized to the space above the plot: a larger margin_top gives a larger number
        fs = READOUT_SCALE * self._s * max(cfg.margin_top, 30) / 50
        thick = self._thin(2 * fs / (READOUT_SCALE * self._s))
        baseline = self._geom[1] - u(12)
        unit_w = (
            cv2.getTextSize(cfg.readout_unit, font, self._f_label, 1)[0][0]
            if cfg.readout_unit
            else 0
        )
        x_unit = right - unit_w
        tw = cv2.getTextSize(text, font, fs, thick)[0][0]
        x = x_unit - (u(6) if unit_w else 0) - tw
        cv2.putText(
            self._canvas,
            text,
            (x, baseline),
            font,
            fs,
            t.axis_label if stale else t.value_text,
            thick,
            cv2.LINE_AA,
        )
        if unit_w:
            cv2.putText(
                self._canvas,
                cfg.readout_unit,
                (x_unit, baseline),
                font,
                self._f_label,
                t.axis_label,
                1,
                cv2.LINE_AA,
            )
        return x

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
        t, u, fl = self._theme, self._u, self._f_label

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
            if not (fx[0] <= frac <= fx[-1]):
                continue  # no data under the cursor: don't show the nearest edge value
            # nearest sample to the mouse x
            idx = min(int(np.searchsorted(fx, frac)), len(data) - 1)
            if idx > 0 and frac - fx[idx - 1] < fx[idx] - frac:
                idx -= 1
            val = data[idx]
            if np.isnan(val):
                continue
            y_pixel = int(self._value_to_y(np.array([val]), py, ph)[0])
            cv2.circle(self._canvas, (mx, y_pixel), u(6), t.bg, -1, self._line_type)
            cv2.circle(self._canvas, (mx, y_pixel), u(4), series.config.color, -1, self._line_type)
            rows.append((series.config.color, series.config.label or name, _format_number(val)))
        if not rows:
            return

        # Card: optional time line, then swatch + label + value per series
        header = None
        if cfg.time_window and self._view is not None:
            lo, hi = self._view
            header = _clock(lo + frac * (hi - lo), (hi - lo) / 50)
        elif cfg.time_window:
            ago = (1.0 - frac) * cfg.time_window
            header = "now" if ago < 1e-3 else f"-{_format_seconds(round(ago, 2))}"
        line_h, pad, gap = u(18), u(8), u(12)
        label_w = max(cv2.getTextSize(r[1], font, fl, 1)[0][0] for r in rows)
        value_w = max(cv2.getTextSize(r[2], font, fl, 1)[0][0] for r in rows)
        w = pad * 2 + u(14) + label_w + gap + value_w
        h = pad * 2 + line_h * (len(rows) + (header is not None)) - u(4)
        bx = mx + gap if mx + gap + w <= px + pw else mx - gap - w
        by = py + u(8)
        cv2.rectangle(self._canvas, (bx, by), (bx + w, by + h), t.legend_bg, -1)
        cv2.rectangle(self._canvas, (bx, by), (bx + w, by + h), t.grid_center, 1)
        ty = by + pad + u(10)
        if header is not None:
            cv2.putText(
                self._canvas,
                header,
                (bx + pad, ty),
                font,
                fl,
                t.axis_label,
                1,
                cv2.LINE_AA,
            )
            ty += line_h
        for color, label, value in rows:
            cv2.rectangle(self._canvas, (bx + pad, ty - u(8)), (bx + pad + u(8), ty), color, -1)
            cv2.putText(
                self._canvas,
                label,
                (bx + pad + u(14), ty),
                font,
                fl,
                t.axis_label,
                1,
                cv2.LINE_AA,
            )
            vw = cv2.getTextSize(value, font, fl, 1)[0][0]
            cv2.putText(
                self._canvas,
                value,
                (bx + w - pad - vw, ty),
                font,
                fl,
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
        u = self._u
        y = self._H - u(12)

        parts = []
        if self._view is not None:
            parts.append("HISTORY - L or double-click: live")
        if cfg.show_fps:
            parts.append(f"{fps:.0f} FPS")
        if paused:
            parts.append("PAUSED")
        if status_text:
            parts.append(status_text)

        # Left side: hints
        if cfg.show_shortcuts_hint:
            hint = "[S]ave [E]xport [A]uto-Y [M]ark [I]nfo [Z/X]oom [L]ive [P]ause [R]eset [Q]uit"
            cv2.putText(
                self._canvas, hint, (u(8), y), font, 0.33 * self._s, t.fps_text, 1, cv2.LINE_AA
            )

        # Right side: FPS + status
        right_text = " | ".join(parts)
        ts = cv2.getTextSize(right_text, font, 0.36 * self._s, 1)[0]
        cv2.putText(
            self._canvas,
            right_text,
            (self._W - ts[0] - u(10), y),
            font,
            0.36 * self._s,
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
        elif self._config.auto_scale == AutoScaleMode.FIXED_EXPAND:
            # base range always shown; outliers widen it, padding only on the widened side
            new_min = self._config.y_min if all_min >= self._config.y_min else new_min
            new_max = self._config.y_max if all_max <= self._config.y_max else new_max

        new_min, new_max = _limit_range(
            new_min, new_max, self._config.y_min_span, self._config.y_floor, self._config.y_ceil
        )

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
    digits = 0 if av >= 1000 else 1 if av >= 10 else 2 if av >= 1 else 3
    text = f"{val:.{digits}f}"
    return text[1:] if text.startswith("-") and not text.strip("-0.") else text  # no "-0.000"


def _decimate_band(
    fx: np.ndarray, data: np.ndarray, columns: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """
    Reduce samples to min, max and mean per pixel column.

    Drawing 100k points into 700 pixels wastes time; per column the min/max
    envelope keeps every spike and the mean gives a readable center line.
    ``fx`` (0..1, nondecreasing) is each sample's x. Returns (x, lo, hi, mean)
    for the non-empty columns. All-NaN columns are NaN (gaps).
    """
    n = len(data)
    # first sample of each column, O(columns log n); empty columns collapse
    edges = np.searchsorted(fx, np.arange(columns) / columns)
    starts = np.unique(edges[edges < n])
    lo = np.fmin.reduceat(data, starts)
    hi = np.fmax.reduceat(data, starts)
    valid = ~np.isnan(data)
    sums = np.add.reduceat(np.where(valid, data, 0.0), starts)
    counts = np.add.reduceat(valid.astype(np.int32), starts)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(counts > 0, sums / counts, np.nan)
    col = np.minimum(np.floor(fx[starts] * columns), columns - 1)
    return (col + 0.5) / columns, lo, hi, mean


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


def _limit_range(
    lo: float, hi: float, min_span: float, floor: float | None, ceil: float | None
) -> tuple[float, float]:
    """Widen to min_span around the center, then slide inside [floor, ceil] (clip if too wide)."""
    if hi - lo < min_span:
        mid = (lo + hi) / 2
        lo, hi = mid - min_span / 2, mid + min_span / 2
    if floor is not None and lo < floor:
        lo, hi = floor, hi + (floor - lo)
    if ceil is not None and hi > ceil:
        lo, hi = lo - (hi - ceil), ceil
    if floor is not None:
        lo = max(lo, floor)
    return lo, hi


def _clock(t: float, step: float) -> str:
    """Tick/tooltip label for an absolute time: HH:MM:SS for epoch seconds, else seconds."""
    if t > 1e9:
        stamp = datetime.fromtimestamp(t)
        decimals = 0 if step >= 1 else 1 if step >= 0.1 else 2 if step >= 0.01 else 3
        text = stamp.strftime("%H:%M:%S.%f")
        return text[: 8 + (decimals + 1 if decimals else 0)]
    return f"{t:.3g}s"


def _format_age(sec: float) -> str:
    """Whole seconds/minutes for a 'no data for ...' tag."""
    if sec < 60:
        return f"{int(sec)}s"
    if sec < 3600:
        return f"{int(sec // 60)}m"
    return f"{int(sec // 3600)}h"


def _format_seconds(sec: float) -> str:
    """Duration label: 250ms, 12.5s, 2m, 1m40s, 1h, 1h30m."""
    if sec >= 3600:
        h, rest = divmod(round(sec), 3600)
        return f"{h}h" if rest < 60 else f"{h}h{rest // 60:02d}m"
    if sec >= 60:
        total = round(sec, 1)
        m = int(total // 60)
        s = round(total - 60 * m, 1)
        return f"{m}m" if s == 0 else f"{m}m{s:g}s"
    if sec >= 1:
        return f"{sec:g}s"
    return f"{sec * 1000:g}ms"


_TIME_STEPS = (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200)


def _nice_time_step(raw: float) -> float:
    """Tick spacing in seconds that reads well on a clock (15 s, 1 min, 5 min, 1 h ...)."""
    if raw < 1:
        return _nice_step(raw)
    for step in _TIME_STEPS:
        if raw <= step:
            return float(step)
    return _nice_step(raw / 86400) * 86400  # days

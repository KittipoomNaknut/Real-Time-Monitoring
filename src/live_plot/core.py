"""
LivePlot Core — Main class that orchestrates all modules.

This is the primary public interface. It coordinates:
  - Series management (data storage)
  - Renderer (background cache + drawing)
  - FrameTimer (cross-platform frame pacing)
  - Interactions (mouse, keyboard, recording)
  - Platform fixes (timer boost, HiDPI)
"""

from __future__ import annotations

import dataclasses
import threading
import time

import cv2
import numpy as np

from .colors import THEMES, get_theme
from .config import AutoScaleMode, PlotConfig, SeriesConfig, Threshold, Zone
from .frame_timer import FrameTimer, TimingStrategy
from .interactions import (
    MouseTracker,
    VideoRecorder,
    export_csv,
    process_key,
    save_screenshot,
)
from .platform_utils import (
    apply_platform_fixes,
    cleanup_platform,
    display_scale,
    normalize_key,
)
from .renderer import Renderer
from .series import Series

_MISSING = object()


class LivePlot:
    """
    High-performance cross-platform real-time plotter.

    Quick Start:
        from live_plot import LivePlot, PlotConfig, SeriesConfig

        plot = LivePlot(PlotConfig(title="Sensor", y_min=-100, y_max=100))
        plot.add_series("temp", SeriesConfig(label="Temperature"))

        while True:
            value = read_sensor()
            if plot.step("temp", value):  # step = update + display + handle input
                break                     # user pressed Q

    Manual Control:
        plot = LivePlot(config)
        plot.add_series("data")

        while True:
            img = plot.update("data", value)    # update data + render
            cv2.imshow("Plot", img)             # display yourself
            if cv2.waitKey(1) & 0xFF == ord('q'):
                break
    """

    _open_count = 0  # platform fixes are global; restore only when the last plot closes

    def __init__(self, config: PlotConfig | None = None, *, window_name: str = "LivePlot"):
        self._config = config or PlotConfig()
        if self._config.buffer_size is None:
            # a time window must hold every sample it spans; index mode stays short
            self._config.buffer_size = 100_000 if self._config.time_window else 200
        self._window_name = window_name

        # Apply platform fixes once
        self._platform_info = apply_platform_fixes()
        LivePlot._open_count += 1
        self._closed = False
        self._last_frame = 0.0  # perf_counter of the last refresh() frame
        self._thresholds: list[Threshold] = []
        self._alarms: set[tuple[str, int]] = set()  # (series, threshold index) in alarm
        # per (series, threshold): (in breach, breach start time, alarm raised)
        self._alarm_state: dict[tuple[str, int], tuple[bool, float, bool]] = {}
        # stale-data watch: monotonic time of each series' last sample
        self._last_data: dict[str, float] = {}
        self._stale_names: set[str] = set()
        self.on_stale = None  # callback(series_name, seconds_without_data)
        self.on_recover = None  # callback(series_name)
        self._mark_count = 0
        self._drag: tuple | None = None  # active mouse gesture
        self._web = None  # WebServer while serve() is active
        self._logger = None  # CsvLogger while log_to() is active
        self._log_prefix = ""  # Dashboard cells prefix "<panel>/"
        self._last_log_t: dict[str, float] = {}
        self._frozen_base: tuple[float, float] | None = None  # y range before the A key froze it
        self._last_auto_mode = (
            self._config.auto_scale
            if self._config.auto_scale != AutoScaleMode.FIXED
            else AutoScaleMode.AUTO
        )

        # Series storage
        self._series: dict[str, Series] = {}
        self._series_order: list[str] = []

        # Sub-systems
        self._renderer = Renderer(self._config, scale=self._config.scale or display_scale())
        self._timer = FrameTimer(
            target_fps=self._config.target_fps,
            strategy=TimingStrategy.ADAPTIVE,
        )
        self._mouse = MouseTracker()
        canvas_h, canvas_w = self._renderer.canvas.shape[:2]  # physical px
        self._recorder = VideoRecorder(
            canvas_w,
            canvas_h,
            fps=min(30.0, float(self._config.target_fps or 30)),
            directory=self._config.screenshot_dir,
        )

        # State
        self._paused = False
        self._status_text = ""
        self._status_clear_time = 0.0
        self._window_created = False
        self._mouse_attached = False
        self._theme_cycle = list(THEMES.keys())
        self._theme_index = (
            self._theme_cycle.index(self._config.theme)
            if self._config.theme in self._theme_cycle
            else 0
        )

        # Thread safety
        self._lock = threading.RLock()
        # series whose color came from the theme palette (name -> palette index),
        # so a theme switch can recolor them
        self._auto_color_idx: dict[str, int] = {}

    # ──────────────────────────────────────────────────────
    # Series Management
    # ──────────────────────────────────────────────────────
    def add_series(self, name: str, config: SeriesConfig | None = None) -> LivePlot:
        """Add a data series. Returns self for chaining."""
        if config is None:
            config = SeriesConfig(label=name)
        if config.color is None:
            colors = self._renderer.theme.series_colors
            idx = len(self._series) % len(colors)
            # copy: one SeriesConfig reused for several series must not share a color
            config = dataclasses.replace(config, color=colors[idx])
            self._auto_color_idx[name] = idx
        with self._lock:
            self._series[name] = self._new_series(config)
            self._series_order.append(name)
            self._renderer.mark_dirty()
        return self

    def remove_series(self, name: str) -> LivePlot:
        """Remove a data series."""
        with self._lock:
            if name in self._series:
                del self._series[name]
                self._auto_color_idx.pop(name, None)
                self._alarms = {k for k in self._alarms if k[0] != name}
                self._alarm_state = {k: v for k, v in self._alarm_state.items() if k[0] != name}
                self._series_order.remove(name)
                self._renderer.mark_dirty()
        return self

    # ──────────────────────────────────────────────────────
    # Streaming ingest (no render) — safe from any thread
    # ──────────────────────────────────────────────────────
    def push(self, name_or_value, value=_MISSING, *, t=None) -> LivePlot:
        """
        Store data without drawing. Cheap and thread-safe: call it at sensor rate.

            plot.push(3.2)                    # default series
            plot.push("temp", 3.2)            # named series
            plot.push("temp", np_array)       # a whole batch, vectorized
            plot.push("temp", None)           # missing sample -> gap
            plot.push("temp", 3.2, t=ts)      # your own timestamp (seconds)

        Draw with refresh() in your own loop, or show() as a blocking UI loop.
        """
        with self._lock:
            if value is _MISSING:
                value, name = name_or_value, self._ensure_default_series()
            else:
                name = name_or_value
            self._ingest(name, value, t)
        return self

    def push_all(self, data: dict) -> LivePlot:
        """push() for several series: {"temp": 3.2, "hum": [..batch..]}."""
        with self._lock:
            for name, value in data.items():
                self.push(name, value)
        return self

    def refresh(self) -> bool:
        """
        Draw a frame if one is due at target_fps; otherwise return at once.
        Never sleeps, so the producer loop keeps its own pace. True on quit.

            while True:
                plot.push("adc", read_adc())
                if plot.refresh():
                    break
        """
        now = time.perf_counter()
        target = self._timer.target_fps
        if target > 0 and now - self._last_frame < 1.0 / target:
            return False
        self._last_frame = now
        with self._lock:
            img = self._do_render()
        return self._display_and_handle(img, paced=False)

    def show(self) -> None:
        """
        Block and keep the window live until the user quits (like plt.show()).
        Feed it from other threads with push().
        """
        while True:
            with self._lock:
                img = self._do_render()
            if self._display_and_handle(img):
                return

    # ──────────────────────────────────────────────────────
    # Data Update (render only, no display)
    # ──────────────────────────────────────────────────────
    def update(self, name_or_value, value=None, color=None) -> np.ndarray:
        """
        Push data and render. Returns canvas (numpy array).

        The returned array is reused by the next render: ``.copy()`` it to keep a frame.

        Flexible signatures:
            plot.update(42.0)                   # single value, auto-series
            plot.update("temp", 42.0)           # named series
        """
        with self._lock:
            if value is None:
                actual_value = name_or_value
                series_name = self._ensure_default_series(color)
                if color is not None:
                    self._series[series_name].config.color = color
                    self._auto_color_idx.pop(series_name, None)
            else:
                actual_value = value
                series_name = name_or_value

            self._ingest(series_name, actual_value)
            return self._do_render()

    def update_all(self, data: dict) -> np.ndarray:
        """Push data for multiple series and render once."""
        with self._lock:
            for name, value in data.items():
                self._ingest(name, value)
            return self._do_render()

    # ──────────────────────────────────────────────────────
    # Step = update + display + handle input (all-in-one)
    # ──────────────────────────────────────────────────────
    def step(self, name_or_value, value=None, color=None) -> bool:
        """
        All-in-one: update data → render → display → handle input.

        Returns True if user wants to quit (pressed Q/ESC).

        Usage:
            while True:
                if plot.step("sensor", read_value()):
                    break
        """
        img = self.update(name_or_value, value, color)
        return self._display_and_handle(img)

    def step_all(self, data: dict) -> bool:
        """All-in-one for multiple series. Returns True on quit."""
        img = self.update_all(data)
        return self._display_and_handle(img)

    # ──────────────────────────────────────────────────────
    # Display + Input handling
    # ──────────────────────────────────────────────────────
    def _display_and_handle(self, img: np.ndarray, paced: bool = True) -> bool:
        """Show image, handle frame timing and keyboard. Returns True on quit."""
        self._ensure_window()
        # canvas is reused by every render; hold the lock so another thread's
        # update() can't draw into it while we show/record it
        with self._lock:
            cv2.imshow(self._window_name, img)
            if self._recorder.is_recording:
                self._recorder.write_frame(img)
            if self._web is not None:
                self._web.publish(img)

        # Frame pacing + keyboard
        if paced:
            key = self._timer.tick()
        else:
            key = normalize_key(cv2.waitKey(1))
            self._timer._record_frame(time.perf_counter())

        if self._window_closed_by_user():
            self.close()
            return True
        events = self._mouse.drain()
        if events:
            self._handle_mouse(events)
        if key < 0:
            return False

        return self._handle_key(key)

    def _handle_key(self, key: int) -> bool:
        """Process keyboard input. Returns True on quit."""
        if not self._config.enable_keyboard:
            return key == ord("q") or key == 27

        action = process_key(key)

        if action.quit:
            self.close()
            return True

        if action.toggle_pause:
            self.paused = not self.paused

        if action.screenshot:
            path = save_screenshot(self.canvas, self._config.screenshot_dir)
            self._set_status(f"Saved: {path}", duration=2.0)

        if action.toggle_autoscale:
            mode = self.toggle_auto_scale()
            frozen = mode == AutoScaleMode.FIXED
            self._set_status("Y: frozen" if frozen else "Y: auto", duration=1.5)

        if action.zoom:
            self.zoom_x(action.zoom, at=self._mouse_frac())

        if action.go_live:
            self.go_live()

        if action.toggle_stats:
            self.show_stats = not self.show_stats

        if action.mark:
            self._mark_count += 1
            self.mark(f"M{self._mark_count}")
            self._set_status(f"Marker M{self._mark_count}", duration=1.0)

        if action.export_csv:
            path = self.export_csv()
            self._set_status(f"Exported: {path}", duration=2.0)

        if action.reset:
            self.clear()
            self._set_status("Data cleared", duration=1.5)

        if action.toggle_recording:
            if self._recorder.is_recording:
                path = self._recorder.stop()
                self._set_status(f"Recorded: {path}", duration=2.0)
            else:
                try:
                    path = self._recorder.start(fps=self._timer.fps)
                    self._set_status("Recording...", duration=1.0)
                except RuntimeError as e:
                    self._set_status(f"Record failed: {e}", duration=3.0)

        if action.cycle_theme:
            self._theme_index = (self._theme_index + 1) % len(self._theme_cycle)
            theme_name = self._theme_cycle[self._theme_index]
            self.set_theme(theme_name)
            self._set_status(f"Theme: {theme_name}", duration=1.5)

        if action.fps_delta != 0:
            new_fps = max(10, self._timer.target_fps + action.fps_delta)
            self._timer.target_fps = new_fps
            self._set_status(f"Target FPS: {new_fps}", duration=1.0)

        return False

    def _set_status(self, text: str, duration: float = 2.0) -> None:
        self._status_text = text
        self._status_clear_time = time.perf_counter() + duration

    # ──────────────────────────────────────────────────────
    # Utility methods
    # ──────────────────────────────────────────────────────
    def clear(self, name: str | None = None) -> None:
        """Clear data from one or all series."""
        with self._lock:
            if name:
                if name in self._series:
                    self._series[name].clear()
                self._alarms = {k for k in self._alarms if k[0] != name}
                self._alarm_state = {k: v for k, v in self._alarm_state.items() if k[0] != name}
            else:
                for s in self._series.values():
                    s.clear()
                self._alarms.clear()
                self._alarm_state.clear()
                self._renderer.markers.clear()  # their sample positions are gone

    def add_zone(
        self,
        lo: float | None,
        hi: float | None,
        level: str = "warning",
        label: str = "",
        *,
        color: tuple[int, int, int] | None = None,
    ) -> LivePlot:
        """
        Shade a value range by status (None = unbounded).

            plot.add_zone(None, 10, "critical", "low")
            plot.add_zone(60, 80, "warning")
            plot.add_zone(80, None, "critical", "redline")

        The header shows a status tag when a series' latest value is in a
        non-good zone. Combine with add_threshold() for alarms/callbacks.
        """
        zone = Zone(lo, hi, level, label, color)
        with self._lock:
            self._renderer.zones = [*self._renderer.zones, zone]
        return self

    def clear_zones(self) -> None:
        with self._lock:
            self._renderer.zones = []

    def add_threshold(
        self,
        value: float,
        label: str = "",
        *,
        color: tuple[int, int, int] | None = None,
        above: bool = True,
        on_alarm=None,
        hysteresis: float = 0.0,
        delay: float = 0.0,
        on_clear=None,
        show_line: bool = True,
    ) -> LivePlot:
        """
        Draw a limit line; alarm when a sample crosses it.

            plot.add_threshold(80, "max temp", on_alarm=lambda s, v, th: print(s, v))
            plot.add_threshold(10, "min", above=False)
            plot.add_threshold(80, hysteresis=2, delay=3)  # clear below 78, after 3 s

        While any series is in alarm the plot border turns the line's color.
        show_line=False keeps the alarm (border, callbacks, log) but draws no line.
        """
        th = Threshold(
            value,
            label,
            above=above,
            on_alarm=on_alarm,
            hysteresis=hysteresis,
            delay=delay,
            on_clear=on_clear,
            show_line=show_line,
        )
        if color is not None:
            th.color = color
        with self._lock:
            self._thresholds.append(th)
            self._renderer.thresholds = self._thresholds
        return self

    def clear_thresholds(self) -> None:
        with self._lock:
            self._thresholds.clear()
            self._alarms.clear()
            self._alarm_state.clear()
            self._renderer.thresholds = self._thresholds

    @property
    def alarms(self) -> list[tuple[str, Threshold]]:
        """Series currently in alarm, as (series name, threshold) pairs."""
        with self._lock:
            return [(n, self._thresholds[i]) for n, i in sorted(self._alarms)]

    def export_csv(self, path: str | None = None) -> str:
        """Save all buffered data as CSV (series,t,value). Returns the path.

        Default file: liveplot_<timestamp>.csv in PlotConfig.screenshot_dir.
        """
        with self._lock:
            return export_csv(self._series, self._series_order, path, self._config.screenshot_dir)

    def set_y_limits(self, y_min: float, y_max: float) -> None:
        """Update Y-axis limits at runtime."""
        with self._lock:
            self._renderer.set_y_limits(y_min, y_max)

    def serve(
        self,
        port: int = 8080,
        host: str = "127.0.0.1",
        *,
        fps: float = 10.0,
        quality: int = 80,
        block: bool = False,
    ):
        """
        Stream this plot to a browser as MJPEG (open the returned ``.url``).

        host="0.0.0.0" makes it reachable from other devices (read-only view).
        Without a window loop the server renders frames itself; block=True
        keeps the calling thread serving until Ctrl+C, for headless scripts.
        """
        from .web import WebServer

        if self._web is not None:
            self._web.stop()
        self._web = WebServer(self, port, host, fps, quality)
        if block:
            try:
                while True:
                    time.sleep(1)
            except KeyboardInterrupt:
                self.stop_serving()
        return self._web

    def stop_serving(self) -> None:
        if self._web is not None:
            self._web.stop()
            self._web = None

    def log_to(self, directory: str, rotate: float | None = 3600) -> LivePlot:
        """
        Append every sample to CSV files in ``directory`` until stop_logging().

        A new file pair starts every ``rotate`` seconds (None = one file):
        ``liveplot_<start>.csv`` (t,series,value) and ``..._events.csv``
        (alarms, clears, stale/recover, markers). Writes happen on a
        background thread; push() never waits for the disk.
        """
        from .logger import CsvLogger

        with self._lock:
            if self._logger is not None:
                self._logger.close()
            self._logger = CsvLogger(directory, rotate)
        return self

    def stop_logging(self) -> list[str]:
        """Flush and close the log files. Returns their paths."""
        with self._lock:
            logger, self._logger = self._logger, None
        if logger is None:
            return []
        logger.close()
        return [str(p) for p in logger.files]

    def _log_samples(self, name: str, series: Series, batch: np.ndarray | None, t) -> None:
        """Log what was ingested: the cleaned batch (all of it), or the one new sample."""
        if batch is None:
            values = np.array([series.latest])
            times = np.array(
                [
                    series.latest_time
                    if series._times is not None
                    else (time.time() if t is None else float(t))
                ]
            )
        else:
            values = batch
            if series._times is not None:
                times = np.array(series.last_times)
            elif t is not None:
                times = np.broadcast_to(np.asarray(t, np.float64), (len(values),)).copy()
            else:  # index mode: wall clock, spread up to now
                now = time.time()
                start = min(self._last_log_t.get(name, now), now)
                times = np.linspace(start, now, len(values) + 1)[1:]
        if len(times):
            self._last_log_t[name] = float(times[-1])
            self._logger.write(self._log_prefix + name, times, values)

    def _log_event(self, kind: str, name: str = "", detail: str = "") -> None:
        if self._logger is not None:
            self._logger.event(kind, self._log_prefix + name if name else "", detail)

    def mark(self, label: str = "", t: float | None = None) -> LivePlot:
        """
        Pin an event (vertical line + label) at the newest sample, or at time t
        on a time axis. It scrolls with the data and disappears with it.

            plot.mark("pump start")
        """
        self._place_marker(label, t)
        self._log_event("marker", "", label)
        return self

    def _place_marker(self, label: str, t: float | None) -> None:
        with self._lock:
            ref = max(self._series.values(), key=lambda s: s.count, default=None)
            name = next((n for n, s in self._series.items() if s is ref), None)
            if t is None and self._config.time_window:
                t = ref.latest_time if ref is not None and ref.count else time.time()
            markers = self._renderer.markers
            markers.append((label, t, name, ref.total if ref is not None else 0))
            if len(markers) > 500:  # shortcut: fixed cap, oldest dropped first
                del markers[0]

    def clear_markers(self) -> None:
        with self._lock:
            self._renderer.markers.clear()

    @property
    def show_stats(self) -> bool:
        return self._config.show_stats

    @show_stats.setter
    def show_stats(self, on: bool) -> None:
        self._config.show_stats = on

    # ── History: zoom / pan the X axis ──────────────────────
    def zoom_x(self, factor: float, at: float | None = None) -> LivePlot:
        """Zoom the X axis by ``factor`` (<1 = in) around fraction ``at`` (0..1, default 0.5)."""
        with self._lock:
            rng = self._x_range_now()
            if rng is not None:
                lo, hi = rng
                anchor = lo + (0.5 if at is None else at) * (hi - lo)
                span = (hi - lo) * factor
                self._set_view(
                    anchor - (anchor - lo) * factor, anchor - (anchor - lo) * factor + span
                )
        return self

    def pan_x(self, fraction: float) -> LivePlot:
        """Shift the view by ``fraction`` of its width (negative = back in time)."""
        with self._lock:
            rng = self._x_range_now()
            if rng is not None:
                lo, hi = rng
                d = (hi - lo) * fraction
                self._set_view(lo + d, hi + d)
        return self

    def go_live(self) -> LivePlot:
        """Leave history and follow the newest data again."""
        with self._lock:
            self._renderer.view = None
        return self

    def _x_range_now(self) -> tuple[float, float] | None:
        r = self._renderer
        if r.view is not None:
            return r.view
        b = r.x_bounds(self._series, self._series_order)
        return None if b is None else (b[2], b[3])

    def _set_view(self, lo: float, hi: float) -> None:
        """Clamp (lo, hi) inside the buffered data and switch to history."""
        b = self._renderer.x_bounds(self._series, self._series_order)
        if b is None:
            return
        ext_lo, ext_hi = b[0], b[1]
        min_span = 0.05 if self._config.time_window else 4
        span = min(max(hi - lo, min_span), max(ext_hi - ext_lo, min_span))
        lo = min(max(lo, ext_lo), ext_hi - span)
        self._renderer.view = (lo, lo + span)

    def _mouse_frac(self) -> float | None:
        pos = self._mouse.position
        px, _, pw, _ = self._renderer._geom
        if pos is None or not px <= pos[0] <= px + pw:
            return None
        return (pos[0] - px) / pw

    def _handle_mouse(self, events) -> None:
        """Left-drag pans, right-drag zooms to the selected range, double-click = live."""
        r = self._renderer
        px, py, pw, ph = r._geom
        with self._lock:
            for ev, x, y, _flags in events:
                inside = px <= x <= px + pw and py <= y <= py + ph
                if ev == cv2.EVENT_LBUTTONDBLCLK:
                    self._drag = None
                    r.view = None
                elif ev == cv2.EVENT_LBUTTONDOWN and inside:
                    self._drag = ("pan", x, self._x_range_now())
                elif ev == cv2.EVENT_RBUTTONDOWN and inside:
                    self._drag = ("box", x, self._x_range_now())
                    r.selection = (x, x)
                elif ev == cv2.EVENT_MOUSEMOVE and self._drag:
                    kind, x0, rng = self._drag
                    if kind == "pan" and rng is not None and abs(x - x0) >= 2:
                        d = (x - x0) / pw * (rng[1] - rng[0])
                        self._set_view(rng[0] - d, rng[1] - d)
                    elif kind == "box":
                        r.selection = (x0, x)
                elif ev in (cv2.EVENT_LBUTTONUP, cv2.EVENT_RBUTTONUP) and self._drag:
                    kind, x0, rng = self._drag
                    if kind == "box" and rng is not None and abs(x - x0) > 4:
                        fa, fb = sorted(min(max((v - px) / pw, 0.0), 1.0) for v in (x0, x))
                        span = rng[1] - rng[0]
                        self._set_view(rng[0] + fa * span, rng[0] + fb * span)
                    r.selection = None
                    self._drag = None

    def toggle_auto_scale(self) -> AutoScaleMode:
        """Switch between auto-scale and fixed (freezing the range now on screen)."""
        with self._lock:
            cfg, r = self._config, self._renderer
            if cfg.auto_scale == AutoScaleMode.FIXED:
                cfg.auto_scale = self._last_auto_mode
                if self._frozen_base is not None:  # FIXED_EXPAND: back to its base range
                    cfg.y_min, cfg.y_max = self._frozen_base
                    self._frozen_base = None
            else:
                self._last_auto_mode = cfg.auto_scale
                self._frozen_base = (cfg.y_min, cfg.y_max)
                cfg.auto_scale = AutoScaleMode.FIXED
                r.set_y_limits(r._display_y_min, r._display_y_max)
            r.mark_dirty()
            return cfg.auto_scale

    def set_theme(self, theme_name: str) -> None:
        """Switch theme by name. Auto-colored series take the new palette."""
        theme = get_theme(theme_name)
        with self._lock:
            self._renderer.theme = theme
            colors = theme.series_colors
            for name, idx in self._auto_color_idx.items():
                self._series[name].config.color = colors[idx % len(colors)]

    @property
    def fps(self) -> float:
        return self._timer.fps

    @property
    def paused(self) -> bool:
        return self._paused

    @paused.setter
    def paused(self, val: bool) -> None:
        self._paused = val

    @property
    def canvas(self) -> np.ndarray:
        """Current rendered image (H×W×3 uint8 BGR)."""
        return self._renderer.canvas

    def close(self) -> None:
        """Release this plot's window and recorder. Safe to call twice."""
        if self._closed:
            return
        self._closed = True
        self.stop_logging()
        self.stop_serving()
        if self._recorder.is_recording:
            self._recorder.stop()
        if self._window_created:
            try:
                cv2.destroyWindow(self._window_name)  # only ours, not other plots'
            except cv2.error:
                pass  # user already closed it
            self._window_created = False
        LivePlot._open_count -= 1
        if LivePlot._open_count == 0:
            cleanup_platform()

    # ──────────────────────────────────────────────────────
    # Backward-compatible API
    # ──────────────────────────────────────────────────────
    @classmethod
    def from_legacy(
        cls, w=640, h=480, yLimit=None, interval=0.001, invert=True, char="Y"
    ) -> LivePlot:
        """Drop-in replacement for v1 LivePlot constructor."""
        if yLimit is None:
            yLimit = [0, 100]
        config = PlotConfig(
            width=w,
            height=h,
            y_min=yLimit[0],
            y_max=yLimit[1],
            min_update_interval=interval,
            invert_y=invert,
            title=char,
        )
        return cls(config)

    # ──────────────────────────────────────────────────────
    # Internal
    # ──────────────────────────────────────────────────────
    def _ingest(self, name: str, value, t=None) -> None:
        """Store a sample or batch and check alarms. Must be called under lock."""
        series = self._series.get(name)
        if series is None:
            raise KeyError(f"Series '{name}' not found. Use add_series() first.")
        if self._paused:
            return
        if np.ndim(value) == 0:
            series.push(value, t)
            batch = None
        else:
            batch = series.extend(value, t)
        self._last_data[name] = time.monotonic()
        if self._logger is not None:
            self._log_samples(name, series, batch, t)
        if self._thresholds:
            self._check_alarms(name, value, t)

    def _check_alarms(self, name: str, value, t=None) -> None:
        """Run every threshold's alarm state machine over the new samples (vectorized)."""
        try:
            v = np.asarray(value, dtype=np.float64).ravel()
        except (TypeError, ValueError):
            return
        n = v.size
        if n == 0:
            return
        times = np.broadcast_to(np.asarray(time.time() if t is None else t, dtype=np.float64), (n,))
        steps = np.arange(n)
        for i, th in enumerate(self._thresholds):
            key = (name, i)
            breach0, start0, active0 = self._alarm_state.get(key, (False, 0.0, False))
            # hysteresis: enter past the limit, leave only past limit -/+ h (NaN does neither)
            if th.above:
                enter, leave = v > th.value, v < th.value - th.hysteresis
            else:
                enter, leave = v < th.value, v > th.value + th.hysteresis
            if th.hysteresis == 0:
                leave = ~enter & ~np.isnan(v)
            # breach state after each sample = the latest enter/leave event (else carried)
            last = np.maximum.accumulate(np.where(enter | leave, steps, -1))
            breach = np.where(last >= 0, enter[np.maximum(last, 0)], breach0)
            # when did the current breach run start? (carried across batches)
            starts = breach & ~np.concatenate(([breach0], breach[:-1]))
            run = np.maximum.accumulate(np.where(starts, steps, -1))
            start_t = np.where(run >= 0, times[np.maximum(run, 0)], start0)
            active = breach & (times - start_t >= th.delay)
            # edges -> callbacks
            prev = np.concatenate(([active0], active[:-1]))
            for k in np.flatnonzero(active != prev):
                desc = f"{th.label or th.value} value={v[k]:.6g}"
                if active[k]:
                    self._log_event("alarm", name, desc)
                    self._alarms.add(key)
                    if th.on_alarm is not None:
                        th.on_alarm(name, float(v[k]), th)
                else:
                    self._log_event("clear", name, desc)
                    self._alarms.discard(key)
                    if th.on_clear is not None:
                        th.on_clear(name, float(v[k]), th)
            self._alarm_state[key] = (bool(breach[-1]), float(start_t[-1]), bool(active[-1]))

    def _check_stale(self) -> dict[str, float] | None:
        """Series silent for longer than stale_after -> {name: seconds}. Fires callbacks."""
        limit = self._config.stale_after
        if not limit or self._paused:
            return None
        now = time.monotonic()
        stale = {}
        for name in self._series_order:
            age = now - self._last_data.setdefault(name, now)  # clock starts at creation
            if age > limit:
                stale[name] = age
        for name in stale.keys() - self._stale_names:
            self._log_event("stale", name, f"no data {stale[name]:.1f}s")
            if self.on_stale is not None:
                self.on_stale(name, stale[name])
        for name in self._stale_names - stale.keys():
            self._log_event("recover", name)
            if self.on_recover is not None and name in self._series:
                self.on_recover(name)
        self._stale_names = set(stale)
        return stale

    def _new_series(self, cfg: SeriesConfig) -> Series:
        return Series(cfg, self._config.buffer_size, track_time=bool(self._config.time_window))

    def _ensure_default_series(self, color=None) -> str:
        name = "_default"
        if name not in self._series:
            colors = self._renderer.theme.series_colors
            idx = len(self._series) % len(colors)
            cfg = SeriesConfig(label="Value", color=color if color is not None else colors[idx])
            if color is None:
                self._auto_color_idx[name] = idx
            self._series[name] = self._new_series(cfg)
            self._series_order.append(name)
            self._renderer.mark_dirty()
        return name

    def _window_closed_by_user(self) -> bool:
        """True once the window's X button was clicked."""
        try:
            return cv2.getWindowProperty(self._window_name, cv2.WND_PROP_VISIBLE) < 1
        except cv2.error:
            return True

    def _ensure_window(self) -> None:
        if not self._window_created:
            # GUI_NORMAL: no Qt toolbar/status bar, no Ctrl+wheel zoom blurring the plot
            cv2.namedWindow(self._window_name, cv2.WINDOW_AUTOSIZE | cv2.WINDOW_GUI_NORMAL)
            # Qt backend (especially on Wayland/Linux) needs at least one
            # event loop iteration before the window handle becomes valid.
            # Without this, setMouseCallback crashes with "NULL window handler".
            cv2.waitKey(1)
            self._mouse_attached = False
            self._window_created = True

        if not self._mouse_attached and self._config.enable_mouse_tooltip:
            self._mouse_attached = self._mouse.attach(self._window_name)

    def _do_render(self, fps=None, mouse_pos=_MISSING, status_text=None) -> np.ndarray:
        """Internal render call. Must be called under lock.

        The overrides let a Dashboard drive a child plot with its own fps/mouse/status.
        """
        # Clear expired status text
        if self._status_text and time.perf_counter() > self._status_clear_time:
            self._status_text = ""

        return self._renderer.render(
            stale=self._check_stale(),
            series_map=self._series,
            series_order=self._series_order,
            fps=self._timer.fps if fps is None else fps,
            paused=self._paused,
            mouse_pos=self._mouse.position if mouse_pos is _MISSING else mouse_pos,
            status_text=self._status_text if status_text is None else status_text,
            alarm_color=self._thresholds[min(self._alarms)[1]].color if self._alarms else None,
        )

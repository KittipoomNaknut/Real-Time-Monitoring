"""
Dashboard — several live plots tiled in one window.

    from live_plot import subplots

    dash, (temp, vib) = subplots(2, 1, titles=["Temperature", "Vibration"])
    temp.add_threshold(80, "max")
    # producer threads: temp.push(...), vib.push(...)
    dash.show()          # or: while not dash.refresh(): ...

Each cell is an ordinary LivePlot used headless (push/add_series/thresholds
all work); the Dashboard owns the window, keyboard, frame pacing, screenshot,
recording and CSV export. Don't call step()/show() on a cell.
"""

from __future__ import annotations

from contextlib import ExitStack

import numpy as np

from .config import PlotConfig
from .core import _MISSING, LivePlot
from .interactions import export_csv


class Dashboard(LivePlot):
    """A rows x cols grid of LivePlots rendered into one window."""

    def __init__(
        self,
        rows: int,
        cols: int,
        *,
        cell_size: tuple[int, int] = (640, 280),
        window_name: str = "LivePlot Dashboard",
        target_fps: int = 60,
        theme: str = "dark",
        screenshot_dir: str = ".",
    ):
        if rows < 1 or cols < 1:
            raise ValueError("rows and cols must be >= 1")
        self._rows, self._cols = rows, cols
        self._cell_w, self._cell_h = cell_size
        super().__init__(
            PlotConfig(
                width=cols * self._cell_w,
                height=rows * self._cell_h,
                target_fps=target_fps,
                theme=theme,
                screenshot_dir=screenshot_dir,
            ),
            window_name=window_name,
        )
        self._cells: dict[tuple[int, int], LivePlot] = {}
        self._drag_cell: tuple[int, int] | None = None
        # physical cell size at the display scale; the frame is built from cells
        sc = self._renderer.scale
        self._cw, self._ch = round(self._cell_w * sc), round(self._cell_h * sc)
        self._frame = np.zeros((rows * self._ch, cols * self._cw, 3), np.uint8)
        self._frame[:] = self._renderer.theme.bg
        self._recorder._width, self._recorder._height = cols * self._cw, rows * self._ch

    def add_plot(self, row: int, col: int, config: PlotConfig | None = None) -> LivePlot:
        """Create the plot for cell (row, col) and return it. Size comes from the grid."""
        if not (0 <= row < self._rows and 0 <= col < self._cols):
            raise IndexError(f"cell ({row}, {col}) outside {self._rows}x{self._cols} grid")
        if (row, col) in self._cells:
            raise ValueError(f"cell ({row}, {col}) already has a plot")
        cfg = config or PlotConfig()
        cfg.width, cfg.height = self._cell_w, self._cell_h
        cfg.theme = self._renderer.theme.name
        cfg.screenshot_dir = self._config.screenshot_dir
        cfg.scale = self._renderer.scale
        child = LivePlot(cfg, window_name=f"{self._window_name}[{row},{col}]")
        child.paused = self._paused
        with self._lock:
            self._cells[(row, col)] = child
            # only the bottom-right plot shows FPS and key hints
            last = max(self._cells)
            for key, c in self._cells.items():
                c._config.show_fps = c._config.show_shortcuts_hint = key == last
        return child

    @property
    def plots(self) -> list[LivePlot]:
        """Cell plots in row-major order."""
        return [self._cells[k] for k in sorted(self._cells)]

    # ── LivePlot overrides: act on every cell ──────────────
    def _do_render(self, fps=None, mouse_pos=_MISSING, status_text=None) -> np.ndarray:
        mouse = self._mouse.position
        last = max(self._cells) if self._cells else None
        for (r, c), child in self._cells.items():
            x0, y0 = c * self._cw, r * self._ch
            local = None
            if mouse is not None:
                mx, my = mouse[0] - x0, mouse[1] - y0
                if 0 <= mx < self._cw and 0 <= my < self._ch:
                    local = (mx, my)
            with child._lock:
                img = child._do_render(
                    fps=self._timer.fps if fps is None else fps,
                    mouse_pos=local,
                    status_text=self._status_text if (r, c) == last else "",
                )
                self._frame[y0 : y0 + self._ch, x0 : x0 + self._cw] = img
        return self._frame

    @property
    def canvas(self) -> np.ndarray:
        return self._frame

    @property
    def paused(self) -> bool:
        return self._paused

    @paused.setter
    def paused(self, val: bool) -> None:
        self._paused = val
        for child in self._cells.values():
            child.paused = val

    def clear(self, name: str | None = None) -> None:
        for child in self._cells.values():
            child.clear(name)

    def log_to(self, directory: str, rotate: float | None = 3600) -> Dashboard:
        """One log for all cells; series are named '<plot title or cell>/<series>'."""
        from .logger import CsvLogger

        self.stop_logging()
        logger = CsvLogger(directory, rotate)
        with self._lock:
            self._logger = logger
            for (r, c), child in self._cells.items():
                with child._lock:
                    child._logger = logger
                    child._log_prefix = f"{child._config.title or f'{r},{c}'}/"
        return self

    def stop_logging(self) -> list[str]:
        for child in self._cells.values():
            with child._lock:
                child._logger = None
        return super().stop_logging()

    def mark(self, label: str = "", t: float | None = None) -> Dashboard:
        """Pin the event on every cell."""
        for child in self._cells.values():
            child._place_marker(label, t)
        self._log_event("marker", "", label)  # once, not once per cell
        return self

    # ── history: route mouse gestures to the cell under the cursor ──
    def _cell_at(self, x: int, y: int):
        key = (y // self._ch, x // self._cw)
        return key, self._cells.get(key)

    def _handle_mouse(self, events) -> None:
        for ev, x, y, flags in events:
            key = self._drag_cell if self._drag_cell is not None else self._cell_at(x, y)[0]
            child = self._cells.get(key)
            if child is None:
                continue
            r, c = key
            child._handle_mouse([(ev, x - c * self._cw, y - r * self._ch, flags)])
            self._drag_cell = key if child._drag else None

    def zoom_x(self, factor: float, at: float | None = None) -> Dashboard:
        pos = self._mouse.position
        targets = list(self._cells.values())
        if pos is not None:  # Z/X over a cell zooms that cell, around the mouse
            key, child = self._cell_at(*pos)
            if child is not None:
                r, c = key
                px, _, pw, _ = child._renderer._geom
                at = min(max((pos[0] - c * self._cw - px) / pw, 0.0), 1.0)
                targets = [child]
        for child in targets:
            child.zoom_x(factor, at)
        return self

    def go_live(self) -> Dashboard:
        for child in self._cells.values():
            child.go_live()
        return self

    @property
    def show_stats(self) -> bool:
        return any(c.show_stats for c in self._cells.values())

    @show_stats.setter
    def show_stats(self, on: bool) -> None:
        for child in self._cells.values():
            child.show_stats = on

    def toggle_auto_scale(self):
        """A key: all cells freeze together, or all return to their auto mode."""
        from .config import AutoScaleMode

        any_auto = any(c._config.auto_scale != AutoScaleMode.FIXED for c in self._cells.values())
        for child in self._cells.values():
            if (child._config.auto_scale != AutoScaleMode.FIXED) == any_auto:
                child.toggle_auto_scale()
        return AutoScaleMode.FIXED if any_auto else AutoScaleMode.AUTO

    def set_theme(self, theme_name: str) -> None:
        super().set_theme(theme_name)
        self._frame[:] = self._renderer.theme.bg
        for child in self._cells.values():
            child.set_theme(theme_name)

    def export_csv(self, path: str | None = None) -> str:
        """One CSV for all cells; series column is '<plot title or cell>/<series>'."""
        with ExitStack() as stack:
            stack.enter_context(self._lock)
            merged, order, labels = {}, [], {}
            for (r, c), child in sorted(self._cells.items()):
                stack.enter_context(child._lock)  # producers can't write mid-export
                panel = child._config.title or f"{r},{c}"
                for name in child._series_order:
                    key = f"{r},{c}/{name}"
                    s = child._series[name]
                    merged[key], labels[key] = s, f"{panel}/{s.config.label or name}"
                    order.append(key)
            return export_csv(merged, order, path, self._config.screenshot_dir, labels)

    def close(self) -> None:
        self.stop_logging()
        for child in self._cells.values():
            child.close()
        super().close()


def subplots(
    rows: int = 1,
    cols: int = 1,
    *,
    titles: list[str] | None = None,
    cell_size: tuple[int, int] = (640, 280),
    window_name: str = "LivePlot Dashboard",
    target_fps: int = 60,
    theme: str = "dark",
    **plot_kwargs,
) -> tuple[Dashboard, list[LivePlot]]:
    """
    matplotlib-style: ``dash, plots = subplots(2, 2, titles=[...], time_window=10)``.

    Extra keyword args (y_min, auto_scale, time_window, buffer_size, ...) go to
    every cell's PlotConfig. Plots are returned in row-major order.
    """
    dash = Dashboard(
        rows,
        cols,
        cell_size=cell_size,
        window_name=window_name,
        target_fps=target_fps,
        theme=theme,
    )
    plots = []
    for i in range(rows * cols):
        cfg = PlotConfig(**plot_kwargs)
        if titles and i < len(titles):
            cfg.title = titles[i]
        plots.append(dash.add_plot(i // cols, i % cols, cfg))
    return dash, plots

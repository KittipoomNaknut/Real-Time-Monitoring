# Changelog

## [Unreleased]

### Added
- `PlotConfig(readout=..., readout_unit=...)`: the latest value of one series as a large number.
- `Dashboard.add_plot(..., rowspan=, colspan=)`: a plot can span several grid cells.
- `add_threshold(..., show_line=False)`: alarm border and callbacks without the dashed line.
- `AutoScaleMode.FIXED_EXPAND`: `y_min`..`y_max` always shown, widened while data is outside it.

### Fixed
- Time-axis ticks on clock-friendly steps (`-5m … -1m` instead of `-1.66667m`).

## [4.1.0] — 2026-12-06

### Added
- **Status zones**: `add_zone(lo, hi, level, label)` shades value ranges (good / warning /
  serious / critical); the header shows a dot + word tag while the latest value is in a zone.
- **Alarm hysteresis, delay and `on_clear`** on `add_threshold()`; evaluated on every sample.
- **Stale-data detection**: `PlotConfig(stale_after=…)`, `on_stale` / `on_recover`, "NO DATA" tag.
- **Y-range control**: `y_min_span`, `y_floor`, `y_ceil`; **A** key freezes / resumes auto-scale.
- **Event markers**: `mark(label, t)`, **M** key.
- **Continuous logging**: `log_to(directory, rotate)` / `stop_logging()` — every sample plus an
  events file (alarm, clear, stale, recover, marker) written on a background thread.
- **Stats card**: min / avg / max / sd of the visible data (`show_stats`, **I** key).
- **History view**: left-drag pans, right-drag zooms to a range, **Z** / **X** zoom, **L** or
  double-click returns to live; `pan_x()`, `zoom_x()`, `go_live()`; wall-clock ticks.
- **Data sources**: `sources.udp()`, `sources.serial()` (`live-plot[serial]`), `sources.mqtt()`
  (`live-plot[mqtt]`); CSV, key=value, JSON and bare-number messages; `parse_line()`.
- **Web streaming**: `serve(port, host, fps, quality, block)` — MJPEG over stdlib HTTP, headless capable.
- README rewritten (full API reference, images), `docs/ARCHITECTURE.md`, `docs/make_images.py`.

### Changed
- Minimal, professional look: thin lines, validated palettes, quieter chrome, title top-left,
  header row with values, round-number Y ticks.
- Dense data renders as a translucent min/max band with a mean line.
- HiDPI: renders at the real display scale (`PlotConfig.scale`, `LIVEPLOT_SCALE`), Qt toolbar hidden.
- `buffer_size=None` defaults to 100,000 samples when `time_window` is set (200 otherwise).

### Fixed
- Blurry window on scaled displays (Qt upscaled the image).
- Tooltip showed edge values where a series had no data.
- Mouse callback raised `AttributeError` on every click with OpenCV builds lacking
  `EVENT_MOUSELEAVE`.
- Numbers near zero were shown as `-0.000`.

## [4.0.0] — 2026-12-06

### Added
- **Streaming API**: `push()` / `push_all()` store data without drawing (thread-safe, numpy batches);
  `refresh()` draws only when a frame is due and never sleeps; `show()` is a blocking UI loop.
- **Time X-axis**: `PlotConfig(time_window=seconds)` with `-10s … now` labels; `push(..., t=ts)`.
- **Subplots**: `Dashboard` and matplotlib-style `subplots(rows, cols, ...)`.
- **Thresholds & alarms**: `add_threshold(value, label, above=, on_alarm=)`, per-sample and
  edge-triggered; `plot.alarms`; border turns the threshold color.
- **CSV export**: `export_csv()` and the **E** key (`series,t,value`).
- Min/max decimation when a series has more points than pixels.
- Demos: `stream`, `dashboard`. `python -m live_plot` runs the demos.
- Unit tests (64) and GitHub Actions CI (Linux + Windows, Python 3.10 / 3.13).

### Fixed
- `close()` destroyed every OpenCV window, not only its own.
- Torn frames when another thread called `update()` during `step()`.
- Recorded video played at the wrong speed (fixed fps vs measured fps).
- Switching theme left series in the old theme's colors.
- `SeriesConfig` without a color drew every series magenta.
- Clicking the window's X button reopened the window on the next frame.

### Changed
- Installable package: `src/live_plot`, `pip install git+https://github.com/KittipoomNaknut/Real-Time-Monitoring.git`.
- Requires Python ≥ 3.10, numpy ≥ 1.24, opencv-python ≥ 4.8.
- `PlotConfig.min_update_interval` is deprecated and ignored (use `push()` + `refresh()`).
- `SeriesConfig.color` defaults to `None` (next palette color).
- Faster rendering: 8 series × 20k points went from 95 to 11 ms/frame.

## [3.0.1]
- LivePlot v3: modular package, themes, auto-scale, recording, cross-platform timing.

# Changelog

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

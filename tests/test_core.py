import cv2
import numpy as np
import pytest

from live_plot import LivePlot, PlotConfig, SeriesConfig
from live_plot.interactions import process_key
from live_plot.platform_utils import normalize_key


@pytest.fixture
def plot():
    p = LivePlot(PlotConfig(width=320, height=240))
    yield p
    p.close()


def test_update_single_value_creates_default_series(plot):
    img = plot.update(42.0)
    assert img.shape == (240, 320, 3)
    assert plot._series["_default"].latest == 42.0


def test_named_series(plot):
    plot.add_series("t", SeriesConfig(label="T"))
    plot.update("t", 1.0)
    plot.update_all({"t": 2.0})
    np.testing.assert_array_equal(plot._series["t"].get_data(), [1.0, 2.0])


def test_unknown_series_raises(plot):
    with pytest.raises(KeyError):
        plot.update("missing", 1.0)
    with pytest.raises(KeyError):
        plot.update_all({"missing": 1.0})


def test_pause_stops_ingest(plot):
    plot.add_series("t")
    plot.paused = True
    plot.update("t", 1.0)
    assert plot._series["t"].count == 0


def test_add_series_auto_colors_differ(plot):
    plot.add_series("a").add_series("b")
    assert plot._series["a"].config.color != plot._series["b"].config.color


def test_remove_and_clear(plot):
    plot.add_series("a")
    plot.update("a", 1)
    plot.clear()
    assert plot._series["a"].count == 0
    plot.remove_series("a")
    assert "a" not in plot._series


def test_from_legacy():
    p = LivePlot.from_legacy(w=200, h=100, yLimit=[-5, 5])
    assert p.update(1).shape == (100, 200, 3)
    p.close()


def test_key_mapping():
    assert process_key(ord("q")).quit
    assert process_key(27).quit
    assert process_key(32).toggle_pause
    assert process_key(ord("+")).fps_delta == 10
    assert not process_key(-1).quit


def test_normalize_key_strips_modifier_bits():
    assert normalize_key(0x100000 | ord("q")) == ord("q")
    assert normalize_key(-1) == -1


def test_close_only_destroys_own_window(monkeypatch):
    destroyed, all_destroyed = [], []
    monkeypatch.setattr(cv2, "destroyWindow", destroyed.append)
    monkeypatch.setattr(cv2, "destroyAllWindows", lambda: all_destroyed.append(1))
    a = LivePlot(window_name="A")
    b = LivePlot(window_name="B")
    a._window_created = b._window_created = True
    a.close()
    a.close()  # idempotent
    assert destroyed == ["A"]
    assert not all_destroyed
    assert LivePlot._open_count >= 1  # b still open
    b.close()


def test_recorder_uses_measured_fps(tmp_path, monkeypatch):
    from live_plot.interactions import VideoRecorder

    seen = {}

    class FakeWriter:
        def __init__(self, path, fourcc, fps, size):
            seen["fps"] = fps

        def isOpened(self):
            return True

        def release(self):
            pass

    monkeypatch.setattr(cv2, "VideoWriter", FakeWriter)
    rec = VideoRecorder(100, 100, fps=30, directory=str(tmp_path))
    rec.start(fps=47.5)
    rec.stop()
    assert seen["fps"] == 47.5


def test_theme_switch_recolors_auto_series_only(plot):
    from live_plot.colors import get_theme

    plot.add_series("auto").add_series("fixed", SeriesConfig(color=(1, 2, 3)))
    plot.set_theme("light")
    assert plot._series["auto"].config.color == get_theme("light").series_colors[0]
    assert plot._series["fixed"].config.color == (1, 2, 3)


def test_push_does_not_render(plot, monkeypatch):
    plot.add_series("a")
    monkeypatch.setattr(plot, "_do_render", lambda: pytest.fail("push rendered"))
    plot.push("a", 1.0).push("a", np.arange(5)).push("a", None)
    assert plot._series["a"].count == 7
    assert np.isnan(plot._series["a"].latest)


def test_push_default_series_and_push_all(plot):
    plot.push(1.0)
    plot.add_series("b")
    plot.push_all({"b": [1, 2, 3]})
    assert plot._series["_default"].latest == 1.0
    assert plot._series["b"].count == 3


def test_push_from_threads(plot):
    import threading

    plot.add_series("a", SeriesConfig())
    plot._series["a"] = type(plot._series["a"])(SeriesConfig(), 100_000)

    def work():
        for _ in range(5000):
            plot.push("a", 1.0)

    ts = [threading.Thread(target=work) for _ in range(4)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert plot._series["a"].count == 20_000


def test_refresh_throttles_to_target_fps(plot, monkeypatch):
    shown = []
    monkeypatch.setattr(plot, "_display_and_handle", lambda img, paced=True: shown.append(1))
    plot.push(1.0)
    for _ in range(1000):
        plot.refresh()  # tight loop: only the first call is due
    assert len(shown) == 1


def test_time_window_tracks_time_and_accepts_t():
    p = LivePlot(PlotConfig(width=320, height=240, time_window=10))
    p.add_series("a")
    p.push("a", 1.0, t=100.0).push("a", [2.0, 3.0], t=[101.0, 102.0])
    np.testing.assert_array_equal(p._series["a"].get_times(), [100, 101, 102])
    p.update(5.0)  # default series also gets timestamps
    assert not np.isnan(p._series["_default"].latest_time)
    p.close()


def test_export_csv_index_and_time_mode(tmp_path):
    import csv

    p = LivePlot(PlotConfig(screenshot_dir=str(tmp_path)))
    p.add_series("a", SeriesConfig(label="Temp")).push("a", [1.5, None, 3.0])
    path = p.export_csv()
    rows = list(csv.reader(open(path)))
    assert rows[0] == ["series", "t", "value"]
    assert rows[1:] == [["Temp", "0", "1.5"], ["Temp", "1", "nan"], ["Temp", "2", "3.0"]]
    p.close()

    p = LivePlot(PlotConfig(time_window=5))
    p.add_series("b").push("b", [1, 2], t=[10.0, 10.5])
    out = tmp_path / "x.csv"
    assert p.export_csv(str(out)) == str(out)
    assert list(csv.reader(open(out)))[1:] == [["b", "10.0", "1.0"], ["b", "10.5", "2.0"]]
    p.close()


def test_e_key_exports(plot, tmp_path):
    plot._config.screenshot_dir = str(tmp_path)
    plot.push(1.0)
    assert process_key(ord("e")).export_csv
    plot._handle_key(ord("e"))
    assert len(list(tmp_path.glob("liveplot_*.csv"))) == 1


def test_alarm_is_edge_triggered(plot):
    fired = []
    plot.add_series("t").add_threshold(80, "hot", on_alarm=lambda s, v, th: fired.append((s, v)))
    for v in (70, 85, 90, 95):  # stays above: fires once
        plot.push("t", v)
    assert fired == [("t", 85.0)]
    assert [(n, th.label) for n, th in plot.alarms] == [("t", "hot")]
    plot.push("t", 50)  # back inside: clears
    assert plot.alarms == []
    plot.push("t", 81)  # re-enters: fires again
    assert len(fired) == 2


def test_alarm_in_batch_and_below(plot):
    fired = []
    plot.add_series("p").add_threshold(10, above=False, on_alarm=lambda s, v, th: fired.append(v))
    plot.push("p", np.array([20, 5, 3, 20, None]))  # dips then recovers within the batch
    assert fired == [5.0]
    assert plot.alarms == []  # latest sample (NaN) is not a breach


def test_alarm_border_and_threshold_line_drawn(plot):
    plot.add_series("t", SeriesConfig(color=(0, 255, 0)))
    plot.add_threshold(50, color=(0, 0, 200))
    img = plot.update("t", 10).copy()
    assert ((img == (0, 0, 200)).all(axis=2)).any()  # dashed line
    cfg = plot._config
    img = plot.update("t", 99)
    assert tuple(img[cfg.plot_y + 1, cfg.plot_x + cfg.plot_w // 2]) == (0, 0, 200)  # border


def test_clear_resets_alarms(plot):
    plot.add_series("t").add_threshold(1)
    plot.push("t", 5)
    plot.clear()
    assert plot.alarms == []
    plot.push("t", 5)
    plot.clear_thresholds()
    assert plot.alarms == []


def test_config_without_color_gets_palette_color(plot):
    cfg = SeriesConfig(show_glow=False)  # reused for two series, no color given
    plot.add_series("x", cfg).add_series("y", cfg)
    cx, cy = plot._series["x"].config.color, plot._series["y"].config.color
    assert cx is not None and cy is not None and cx != cy
    assert cfg.color is None  # caller's object untouched


def test_zones_shade_background_and_tag_header(plot):
    from live_plot import Zone

    plot.add_series("t", SeriesConfig(color=(255, 0, 0)))
    plot.add_zone(80, None, "critical", "redline").add_zone(60, 80, "warning")
    plot._renderer.set_y_limits(0, 100)
    img = plot.update("t", 90).copy()
    bg = plot._renderer.theme.bg
    cfg = plot._config
    top = img[cfg.plot_y + 3, cfg.plot_x + cfg.plot_w // 2]
    mid = img[cfg.plot_y + cfg.plot_h // 2, cfg.plot_x + cfg.plot_w // 2]
    assert tuple(top) != tuple(bg)  # tinted critical band
    assert tuple(mid) == tuple(bg)  # 50 is in no zone
    assert plot._renderer._zone_for(90).level == "critical"
    assert plot._renderer._zone_for(70).level == "warning"
    assert plot._renderer._zone_for(50) is None
    plot.clear_zones()
    assert plot._renderer.zones == []
    with pytest.raises(ValueError):
        Zone(0, 1, "danger")
    assert Zone(5, 1).lo == 1  # swapped


def test_zone_overlap_picks_most_severe(plot):
    plot.add_zone(50, 100, "warning").add_zone(70, 90, "critical").add_zone(0, 100, "good")
    assert plot._renderer._zone_for(80).level == "critical"
    assert plot._renderer._zone_for(60).level == "warning"
    assert plot._renderer._zone_for(float("nan")) is None


def test_default_buffer_depends_on_mode():
    a = LivePlot(PlotConfig())
    b = LivePlot(PlotConfig(time_window=10))
    c = LivePlot(PlotConfig(time_window=10, buffer_size=500))
    assert (a._config.buffer_size, b._config.buffer_size, c._config.buffer_size) == (
        200,
        100_000,
        500,
    )
    for p in (a, b, c):
        p.close()


def test_hysteresis_prevents_flapping(plot):
    raised, cleared = [], []
    plot.add_series("t").add_threshold(
        80,
        hysteresis=2,
        on_alarm=lambda s, v, th: raised.append(v),
        on_clear=lambda s, v, th: cleared.append(v),
    )
    for v in (79, 81, 79.5, 80.5, 79, 81, 78.5, 77.9, 79):  # chatters around 80
        plot.push("t", v)
    assert raised == [81]  # one alarm despite 3 crossings
    assert cleared == [77.9]  # clears only below 80 - 2
    assert plot.alarms == []


def test_hysteresis_vectorized_matches_scalar(plot):
    rng = np.random.default_rng(1)
    vals = 80 + rng.normal(0, 3, 500)
    a, b = [], []
    plot.add_series("x").add_series("y")
    plot.add_threshold(
        80, hysteresis=1.5, on_alarm=lambda s, v, th: (a if s == "x" else b).append(v)
    )
    plot.push("x", vals)  # one batch
    for v in vals:
        plot.push("y", v)  # one by one
    assert a == b and len(a) > 1


def test_delay_ignores_short_spikes(plot):
    raised = []
    plot.add_series("t").add_threshold(80, delay=2.0, on_alarm=lambda s, v, th: raised.append(v))
    plot.push("t", [70, 90, 90, 70], t=[0.0, 1.0, 2.5, 2.6])  # 1.5 s breach: too short
    assert raised == []
    plot.push("t", [95, 96, 97], t=[3.0, 4.0, 5.1])  # breach from 3.0, raised at 5.1
    assert raised == [97]
    assert len(plot.alarms) == 1


def test_delay_carries_across_batches_below(plot):
    raised = []
    plot.add_series("p").add_threshold(
        10, above=False, delay=1.0, on_alarm=lambda s, v, th: raised.append(v)
    )
    plot.push("p", 5, t=100.0)
    plot.push("p", 4, t=100.6)
    assert raised == []
    plot.push("p", 3, t=101.0)
    assert raised == [3]


def test_threshold_rejects_negative():
    from live_plot import Threshold

    with pytest.raises(ValueError):
        Threshold(1, hysteresis=-1)


def test_stale_detection_and_recovery(monkeypatch):
    import live_plot.core as core_mod

    clock = [1000.0]
    monkeypatch.setattr(core_mod.time, "monotonic", lambda: clock[0])
    p = LivePlot(PlotConfig(stale_after=2.0, width=320, height=240))
    events = []
    p.on_stale = lambda s, age: events.append(("stale", s, round(age)))
    p.on_recover = lambda s: events.append(("ok", s))
    p.add_series("a").add_series("b")
    p.push("a", 1).push("b", 1)
    p.update_all({})
    assert events == []
    clock[0] += 1.5
    p.push("b", 2)  # b keeps talking, a goes silent
    clock[0] += 1.0
    p.update_all({})
    assert events == [("stale", "a", 2)]
    assert p._renderer._stale.keys() == {"a"}
    p.update_all({})  # still stale: no repeat
    assert len(events) == 1
    p.push("a", 3)
    p.update_all({})
    assert events[-1] == ("ok", "a")
    assert p._renderer._stale == {}
    p.close()


def test_stale_off_by_default_and_ignored_when_paused(monkeypatch):
    import live_plot.core as core_mod

    clock = [0.0]
    monkeypatch.setattr(core_mod.time, "monotonic", lambda: clock[0])
    p = LivePlot(PlotConfig(width=320, height=240))
    p.push(1.0)
    clock[0] += 100
    p.update_all({})
    assert p._renderer._stale == {}
    p.close()
    q = LivePlot(PlotConfig(stale_after=1, width=320, height=240))
    q.push(1.0)
    q.paused = True
    clock[0] += 100
    q.update_all({})
    assert q._renderer._stale == {}
    q.close()


def test_stale_header_tag_drawn():
    from live_plot.renderer import _format_age

    assert (_format_age(5.9), _format_age(125), _format_age(7300)) == ("5s", "2m", "2h")


def test_a_key_toggles_auto_and_freezes(plot):
    from live_plot import AutoScaleMode

    plot._config.smooth_auto_scale = False
    plot.add_series("v")
    plot.toggle_auto_scale()  # FIXED -> AUTO
    assert plot._config.auto_scale == AutoScaleMode.AUTO
    plot.update("v", 1000)
    plot.update("v", 2000)
    lo, hi = plot._renderer._display_y_min, plot._renderer._display_y_max
    assert lo < 1000 and hi > 2000
    plot._handle_key(ord("a"))  # AUTO -> FIXED, frozen at what is on screen
    assert plot._config.auto_scale == AutoScaleMode.FIXED
    plot.update("v", 99999)
    assert (plot._renderer._display_y_min, plot._renderer._display_y_max) == (lo, hi)
    assert "frozen" in plot._status_text
    plot._handle_key(ord("a"))
    assert plot._config.auto_scale == AutoScaleMode.AUTO


def test_markers_index_mode_scroll_and_drop(plot):
    plot.add_series("a")
    plot.push("a", np.arange(10))
    plot.mark("start")
    r = plot._renderer
    plot.update_all({})
    assert r._marker_fx(plot._series, r.markers[0]) == 1.0  # at newest sample
    plot.push("a", np.arange(90))  # buffer 200: marker now at sample 9 of 100
    assert abs(r._marker_fx(plot._series, r.markers[0]) - 9 / 99) < 1e-9
    plot.push("a", np.arange(150))  # 250 total: sample 9 scrolled out
    assert r._marker_fx(plot._series, r.markers[0]) is None
    plot.clear()
    assert r.markers == []


def test_markers_time_mode_and_m_key():
    p = LivePlot(PlotConfig(width=320, height=240, time_window=10))
    p.add_series("a").push("a", [1, 2, 3], t=[100.0, 101.0, 102.0])
    p.mark("valve", t=101.0)
    p._handle_key(ord("m"))  # M key -> marker "M1" at the newest sample (t=102)
    p.update_all({})
    r = p._renderer
    assert [m[0] for m in r.markers] == ["valve", "M1"]
    assert abs(r._marker_fx(p._series, r.markers[0]) - 0.9) < 1e-9
    assert r._marker_fx(p._series, r.markers[1]) == 1.0
    img = p.update_all({})
    assert img is not None
    p.close()


def test_dashboard_mark_hits_every_cell():
    from live_plot import subplots

    dash, plots = subplots(1, 2, cell_size=(200, 120))
    for q in plots:
        q.add_series("x").push("x", [1, 2, 3])
    dash.mark("trip")
    assert all(q._renderer.markers[0][0] == "trip" for q in plots)
    dash.close()


def test_stats_card_toggle_and_values(plot):
    plot.add_series("a", SeriesConfig(color=(0, 255, 0)))
    plot.push("a", [1.0, 2.0, 3.0, None])
    off = plot.update_all({}).copy()
    plot._handle_key(ord("i"))
    assert plot.show_stats
    on = plot.update_all({})
    cfg = plot._config
    corner = (slice(cfg.plot_y, cfg.plot_y + 60), slice(cfg.plot_x + cfg.plot_w - 150, None))
    assert (on[corner] != off[corner]).any()  # card drawn top-right
    plot._handle_key(ord("i"))
    assert not plot.show_stats


def test_dashboard_stats_toggle_all():
    from live_plot import subplots

    dash, plots = subplots(1, 2, cell_size=(200, 120))
    dash._handle_key(ord("i"))
    assert all(p.show_stats for p in plots)
    dash.close()


def test_threshold_without_line_still_frames_the_plot_on_alarm():
    import numpy as np

    from live_plot import LivePlot, PlotConfig

    with_line = LivePlot(PlotConfig(width=400, height=240, y_min=0, y_max=30))
    no_line = LivePlot(PlotConfig(width=400, height=240, y_min=0, y_max=30))
    for p, show in ((with_line, True), (no_line, False)):
        p.add_series("d").add_threshold(5, "min", above=False, show_line=show)
        p.push("d", [20.0, 20.0])
    a, b = with_line.update_all({}).copy(), no_line.update_all({}).copy()
    assert not np.array_equal(a, b)  # only the dashed line differs
    no_line.push("d", [3.0])
    framed = no_line.update_all({})
    px, py, pw, ph = no_line._renderer._geom
    assert no_line.alarms and tuple(framed[py + ph // 2, px]) == (61, 60, 220)  # red border
    with_line.close()
    no_line.close()

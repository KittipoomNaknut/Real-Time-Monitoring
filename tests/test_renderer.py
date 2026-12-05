import numpy as np

from live_plot.colors import get_theme
from live_plot.config import AutoScaleMode, PlotConfig, SeriesConfig
from live_plot.renderer import Renderer, _format_number
from live_plot.series import Series


def make(cfg=None, values=(), n=50):
    cfg = cfg or PlotConfig(width=400, height=300)
    s = Series(SeriesConfig(label="a", color=(0, 255, 0)), n)
    for v in values:
        s.push(v)
    return Renderer(cfg), {"a": s}, ["a"]


def test_render_shape_and_dtype():
    r, m, o = make()
    img = r.render(m, o)
    assert img.shape == (300, 400, 3)
    assert img.dtype == np.uint8


def test_series_pixels_drawn():
    r, m, o = make(values=[50] * 20)
    empty = r.render({}, []).copy()
    img = r.render(m, o)
    assert (img != empty).any()
    # line color (pure green) appears somewhere in the plot area
    assert ((img[..., 1] == 255) & (img[..., 0] == 0)).any()


def test_nan_gaps_do_not_crash():
    vals = [1, 2, None, None, 3, 4, float("nan"), 5]
    r, m, o = make(values=vals)
    r.render(m, o)


def test_all_nan_does_not_crash():
    r, m, o = make(values=[None] * 10)
    r.render(m, o)


def test_auto_scale_fits_data():
    cfg = PlotConfig(width=400, height=300, auto_scale=AutoScaleMode.AUTO, smooth_auto_scale=False)
    r, m, o = make(cfg, values=[1000, 2000])
    r.render(m, o)
    assert r._display_y_min < 1000 < 2000 < r._display_y_max


def test_auto_expand_never_shrinks():
    cfg = PlotConfig(
        width=400, height=300, auto_scale=AutoScaleMode.AUTO_EXPAND, smooth_auto_scale=False
    )
    r, m, o = make(cfg, values=[500], n=1)
    r.render(m, o)
    hi = r._display_y_max
    m["a"].push(10)  # buffer of 1: 500 is gone
    r.render(m, o)
    assert r._display_y_max == hi


def test_theme_switch_changes_background():
    r, m, o = make()
    dark = r.render(m, o)[0, 0].copy()
    r.theme = get_theme("light")
    light = r.render(m, o)[0, 0]
    assert tuple(dark) != tuple(light)


def test_format_number():
    assert _format_number(1234.5) in ("1234", "1235")
    assert _format_number(12.34) == "12.3"
    assert _format_number(1.234) == "1.23"
    assert _format_number(0.1234) == "0.123"
    assert _format_number(-0.5) == "-0.500"


def test_decimate_keeps_envelope_and_spikes():
    from live_plot.renderer import _decimate_band

    data = np.zeros(10_000)
    data[1234] = 99.0  # single spike must survive
    data[5000:5100] = np.nan
    x, lo, hi, mean = _decimate_band(np.linspace(0, 1, 10_000), data, 100)
    assert len(x) == len(lo) == len(hi) == len(mean) == 100
    assert np.nanmax(hi) == 99.0
    assert 0 < x[0] < 0.01 and 0.99 < x[-1] < 1
    assert np.isnan(lo).any() and np.isnan(mean).any()  # the all-NaN column stays a gap


def test_decimate_matches_bruteforce():
    from live_plot.renderer import _decimate_band

    rng = np.random.default_rng(0)
    data = rng.normal(size=1003)
    data[::7] = np.nan
    fx = np.sort(rng.uniform(size=1003))  # uneven spacing, like time mode
    _, lo, hi, mean = _decimate_band(fx, data, 50)
    bins = np.minimum((fx * 50).astype(int), 49)
    cols = [k for k in range(50) if (bins == k).any()]
    np.testing.assert_allclose(lo, [np.nanmin(data[bins == k]) for k in cols])
    np.testing.assert_allclose(hi, [np.nanmax(data[bins == k]) for k in cols])
    np.testing.assert_allclose(mean, [np.nanmean(data[bins == k]) for k in cols])


def test_scaled_renderer_is_physical_size():
    cfg = PlotConfig(width=400, height=300, title="T")
    r = Renderer(cfg, scale=1.5)
    s = Series(SeriesConfig(color=(0, 255, 0)), 50)
    s.extend(np.arange(50.0))
    img = r.render({"a": s}, ["a"], mouse_pos=(300, 200))
    assert img.shape == (450, 600, 3)
    assert r._thin(1) == 1 and r._thin(2) == 3  # 1px lines stay 1px at 1.5x


def test_tooltip_draws_in_both_modes():
    for window in (None, 10.0):
        cfg = PlotConfig(width=400, height=300, time_window=window)
        r = Renderer(cfg)
        s = Series(SeriesConfig(color=(0, 0, 255)), 100, track_time=True)
        for i in range(100):
            s.push(50, t=float(i) / 10)
        r.render({"a": s}, ["a"], mouse_pos=(cfg.plot_x + cfg.plot_w // 2, 150))


def test_time_window_hides_old_samples():
    cfg = PlotConfig(width=400, height=300, time_window=5.0)
    r = Renderer(cfg)
    s = Series(SeriesConfig(), 1000, track_time=True)
    for i in range(100):
        s.push(i, t=float(i))  # t = 0..99 s
    fx, data = r._visible({"a": s}, ["a"])["a"]
    assert data[0] >= 94 and data[-1] == 99  # only last 5 s
    assert fx[-1] == 1.0 and fx[0] >= 0


def test_time_auto_scale_uses_visible_only():
    cfg = PlotConfig(
        width=400,
        height=300,
        time_window=5.0,
        auto_scale=AutoScaleMode.AUTO,
        smooth_auto_scale=False,
    )
    r = Renderer(cfg)
    s = Series(SeriesConfig(), 1000, track_time=True)
    s.push(1e6, t=0.0)  # old outlier, out of window
    for i in range(1, 50):
        s.push(1.0, t=50.0 + i * 0.1)
    r.render({"a": s}, ["a"])
    assert r._display_y_max < 100


def test_nice_step_and_seconds():
    from live_plot.renderer import _format_seconds, _nice_step

    assert _nice_step(1.3) == 2 and _nice_step(4) == 5 and _nice_step(0.07) == 0.1
    assert _format_seconds(2) == "2s" and _format_seconds(120) == "2m"
    assert _format_seconds(0.5) == "500ms"


def test_large_series_renders():
    r, m, o = make(values=np.sin(np.arange(50_000) / 100), n=50_000)
    r.render(m, o)


def test_y_ticks_round_numbers_near_target():
    from live_plot.renderer import _y_ticks

    ticks = _y_ticks(100.46, 101.55, 5)
    assert 4 <= len(ticks) <= 7
    assert [t[1] for t in ticks][:2] == ["100.6", "100.8"]
    labels = [lbl for _, lbl in _y_ticks(-1.2, 1.2, 5)]
    assert "0.0" in labels and "-0.0" not in labels
    assert _y_ticks(5, 5, 5) == [] and _y_ticks(0, float("nan"), 5) == []
    assert [lbl for _, lbl in _y_ticks(0, 2000, 4)] == ["0", "500", "1,000", "1,500", "2,000"]


def test_tooltip_skips_series_without_data_under_cursor():
    cfg = PlotConfig(width=400, height=300, time_window=10.0)
    r = Renderer(cfg)
    s = Series(SeriesConfig(color=(0, 0, 255)), 100, track_time=True)
    for i in range(20):
        s.push(50, t=8.0 + i * 0.1)  # only the last ~2 s of the window has data
    empty = r.render({"a": s}, ["a"]).copy()
    mx = cfg.plot_x + cfg.plot_w // 4  # around -7.5 s: no samples there
    img = r.render({"a": s}, ["a"], mouse_pos=(mx, 150))
    card = img[cfg.plot_y + 8 : cfg.plot_y + 60, mx + 12 : mx + 100]
    assert (card == empty[cfg.plot_y + 8 : cfg.plot_y + 60, mx + 12 : mx + 100]).all()


def test_limit_range():
    from live_plot.renderer import _limit_range

    assert _limit_range(9.9, 10.1, 5, None, None) == (7.5, 12.5)  # widened around center
    assert _limit_range(-3, 10, 0, 0, None) == (0, 13)  # slid up above floor
    assert _limit_range(90, 110, 0, None, 100) == (80, 100)  # slid down below ceil
    assert _limit_range(-50, 150, 0, 0, 100) == (0, 100)  # too wide: clipped both sides
    assert _limit_range(0.1, 0.2, 10, 0, None) == (0, 10)  # span + floor


def test_min_span_stops_zooming_into_noise():
    cfg = PlotConfig(
        width=400,
        height=300,
        auto_scale=AutoScaleMode.AUTO,
        smooth_auto_scale=False,
        y_min_span=10,
        y_floor=0,
    )
    r, m, o = make(cfg, values=20 + np.random.default_rng(0).normal(0, 0.05, 50))
    r.render(m, o)
    assert r._display_y_max - r._display_y_min >= 10
    assert abs((r._display_y_max + r._display_y_min) / 2 - 20) < 0.5


def test_format_number_has_no_negative_zero():
    from live_plot.renderer import _format_number

    assert _format_number(-4.9e-16) == "0.000"
    assert _format_number(-0.0004) == "0.000"
    assert _format_number(-0.5) == "-0.500"
    assert _format_number(-12.34) == "-12.3"
    assert _format_number(1234.5) == "1234"


def test_time_axis_ticks_read_like_a_clock():
    from live_plot.renderer import _format_seconds, _nice_time_step

    assert _nice_time_step(300 / 5) == 60  # 5-minute window -> 1-minute ticks, not 100 s
    assert _nice_time_step(10 / 5) == 2
    assert _nice_time_step(1800 / 5) == 600
    assert _nice_time_step(0.3) == 0.5
    assert [_format_seconds(s) for s in (0.25, 12.5, 60, 100, 123.456, 3600, 5400)] == [
        "250ms",
        "12.5s",
        "1m",
        "1m40s",
        "2m3.5s",
        "1h",
        "1h30m",
    ]


def test_readout_draws_large_latest_value_and_keeps_header_left_of_it():
    import numpy as np

    from live_plot import LivePlot, PlotConfig

    plain = LivePlot(PlotConfig(width=500, height=240))
    big = LivePlot(PlotConfig(width=500, height=240, readout="d", readout_unit="cm"))
    for p in (plain, big):
        p.add_series("d").push("d", [10.0, 17.7])
    a, b = plain.update_all({}), big.update_all({})
    px, py, pw, _ = big._renderer._geom
    top_right = (slice(0, py), slice(px + pw // 2, px + pw))
    assert (a[top_right] != b[top_right]).sum() > 300  # a big number appeared up there
    assert np.array_equal(a[py:, :], b[py:, :])  # plot area untouched
    missing = LivePlot(PlotConfig(width=500, height=240, readout="nope"))
    missing.update_all({})  # unknown series: draws "-" instead of failing
    for p in (plain, big, missing):
        p.close()


def test_fixed_expand_keeps_base_widens_for_outliers_and_returns():
    import numpy as np

    from live_plot import AutoScaleMode, LivePlot, PlotConfig

    p = LivePlot(
        PlotConfig(
            y_min=0,
            y_max=80,
            auto_scale=AutoScaleMode.FIXED_EXPAND,
            smooth_auto_scale=False,
            buffer_size=50,
        )
    )
    r = p._renderer
    p.add_series("d").push("d", np.full(50, 20.0))
    p.update_all({})
    assert (r._display_y_min, r._display_y_max) == (0, 80)  # data inside: exactly the base
    p.push("d", [150.0])
    p.update_all({})
    assert r._display_y_min == 0 and r._display_y_max > 150  # outlier widens the top only
    p.push("d", np.full(50, 30.0))  # outlier scrolled out of the buffer
    p.update_all({})
    assert (r._display_y_min, r._display_y_max) == (0, 80)  # back to the base
    p.toggle_auto_scale()
    p.toggle_auto_scale()  # A key twice: the base survives the freeze
    p.update_all({})
    assert (r._display_y_min, r._display_y_max) == (0, 80)
    p.close()

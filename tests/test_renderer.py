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
    from live_plot.renderer import _decimate_minmax

    data = np.zeros(10_000)
    data[1234] = 99.0  # single spike must survive
    data[5000:5100] = np.nan
    fx, vals = _decimate_minmax(data, 100)
    assert len(vals) == 200
    assert np.nanmax(vals) == 99.0
    assert fx[0] == 0.0 and fx[-1] == 1.0
    assert np.isnan(vals).any()  # the all-NaN column stays a gap


def test_decimate_matches_bruteforce():
    from live_plot.renderer import _decimate_minmax

    rng = np.random.default_rng(0)
    data = rng.normal(size=1003)
    _, vals = _decimate_minmax(data, 50)
    bins = np.arange(1003) * 50 // 1003
    want = np.column_stack(
        [[data[bins == k].min() for k in range(50)], [data[bins == k].max() for k in range(50)]]
    ).ravel()
    np.testing.assert_array_equal(vals, want)


def test_large_series_renders():
    r, m, o = make(values=np.sin(np.arange(50_000) / 100), n=50_000)
    r.render(m, o)

import cv2
import numpy as np
import pytest

from live_plot import LivePlot, PlotConfig, subplots


@pytest.fixture
def tplot():
    p = LivePlot(PlotConfig(width=400, height=300, time_window=10))
    p.add_series("a").push("a", np.arange(100.0), t=np.arange(100.0))  # t = 0..99 s
    p.update_all({})
    yield p
    p.close()


def test_zoom_in_and_out_clamped(tplot):
    r = tplot._renderer
    assert r.view is None
    tplot.zoom_x(0.5)  # live window 89..99 -> 5 s around the center
    assert r.view == pytest.approx((91.5, 96.5))
    tplot.zoom_x(100)  # can't zoom out past the buffered data
    assert r.view == pytest.approx((0.0, 99.0))
    tplot.go_live()
    assert r.view is None


def test_pan_back_in_time_then_clamped_at_ends(tplot):
    r = tplot._renderer
    tplot.pan_x(-2.0)  # two windows back
    assert r.view == pytest.approx((69.0, 79.0))
    fx, data = r._visible(tplot._series, tplot._series_order)["a"]
    assert data[0] == 69 and data[-1] == 79
    tplot.pan_x(-100)
    assert r.view == pytest.approx((0.0, 10.0))
    tplot.pan_x(+100)
    assert r.view == pytest.approx((89.0, 99.0))


def test_mouse_left_drag_pans_right_drag_zooms_double_click_live(tplot):
    r = tplot._renderer
    px, py, pw, ph = r._geom
    y = py + ph // 2
    E = cv2
    tplot._handle_mouse(
        [
            (E.EVENT_LBUTTONDOWN, px + 100, y, 1),
            (E.EVENT_MOUSEMOVE, px + 100 + pw // 2, y, E.EVENT_FLAG_LBUTTON),  # drag right
            (E.EVENT_LBUTTONUP, px + 100 + pw // 2, y, 0),
        ]
    )
    lo, hi = r.view
    assert hi - lo == pytest.approx(10) and lo == pytest.approx(84, abs=0.2)  # 5 s back
    tplot._handle_mouse(
        [
            (E.EVENT_RBUTTONDOWN, px, y, 2),
            (E.EVENT_MOUSEMOVE, px + pw // 2, y, E.EVENT_FLAG_RBUTTON),
        ]
    )
    assert r.selection == (px, px + pw // 2)
    tplot._handle_mouse([(E.EVENT_RBUTTONUP, px + pw // 2, y, 0)])
    assert r.view == pytest.approx((lo, lo + 5), abs=0.2) and r.selection is None
    tplot._handle_mouse([(E.EVENT_LBUTTONDBLCLK, px + 10, y, 1)])
    assert r.view is None


def test_click_without_move_stays_live(tplot):
    px, py, pw, ph = tplot._renderer._geom
    tplot._handle_mouse(
        [(cv2.EVENT_LBUTTONDOWN, px + 50, py + 50, 1), (cv2.EVENT_LBUTTONUP, px + 50, py + 50, 0)]
    )
    assert tplot._renderer.view is None


def test_keys_z_x_l(tplot):
    tplot._handle_key(ord("z"))
    assert tplot._renderer.view == pytest.approx((91.5, 96.5))
    tplot._handle_key(ord("x"))
    assert tplot._renderer.view == pytest.approx((89.0, 99.0))
    tplot._handle_key(ord("l"))
    assert tplot._renderer.view is None


def test_index_mode_history_and_markers():
    p = LivePlot(PlotConfig(width=400, height=300))  # buffer 200
    p.add_series("a").push("a", np.arange(150.0))
    p.mark("m")  # at sample 149
    p.push("a", np.arange(150.0, 180.0))
    p.update_all({})
    r = p._renderer
    p.zoom_x(0.5)  # 180 samples, live span 0..179 -> ~45..134
    fx, data = r._visible(p._series, p._series_order)["a"]
    lo, hi = r.view
    assert data[0] == pytest.approx(np.ceil(lo)) and data[-1] == pytest.approx(np.floor(hi))
    p.pan_x(+1)
    p.update_all({})
    assert (
        abs(r._marker_fx(p._series, r.markers[0]) - (149 - r.view[0]) / (r.view[1] - r.view[0]))
        < 1e-9
    )
    p.close()


def test_history_survives_new_data(tplot):
    tplot.pan_x(-1.0)
    view = tplot._renderer.view
    tplot.push("a", [100.0, 101.0], t=[100.0, 101.0])  # live data keeps arriving
    tplot.update_all({})
    assert tplot._renderer.view == view  # history view stays put


def test_history_ticks_are_clock_times():
    import time

    from live_plot.renderer import _clock

    now = time.time()
    assert len(_clock(now, 5)) == 8  # HH:MM:SS
    assert len(_clock(now, 0.5)) == 10 and len(_clock(now, 0.05)) == 11  # .5 / .05 steps
    assert _clock(12.5, 1) == "12.5s"


def test_dashboard_routes_drag_to_cell_under_cursor():
    dash, (a, b) = subplots(1, 2, cell_size=(300, 200), time_window=10)
    for q in (a, b):
        q.add_series("s").push("s", np.arange(100.0), t=np.arange(100.0))
        q.update_all({})
    cw = dash._cw
    px, py, pw, ph = b._renderer._geom
    y = py + 50
    dash._handle_mouse(
        [
            (cv2.EVENT_LBUTTONDOWN, cw + px + 20, y, 1),
            (cv2.EVENT_MOUSEMOVE, cw + px + 20 + pw // 3, y, cv2.EVENT_FLAG_LBUTTON),
            (cv2.EVENT_LBUTTONUP, cw + px + 20 + pw // 3, y, 0),
        ]
    )
    assert a._renderer.view is None and b._renderer.view is not None
    dash._handle_key(ord("l"))
    assert b._renderer.view is None
    dash.close()

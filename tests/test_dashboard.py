import csv

import numpy as np
import pytest

from live_plot import Dashboard, LivePlot, PlotConfig, subplots
from live_plot.interactions import process_key


@pytest.fixture
def grid():
    dash, plots = subplots(2, 2, titles=["A", "B", "C"], cell_size=(200, 150), y_min=-5)
    yield dash, plots
    dash.close()


def test_subplots_layout(grid):
    dash, plots = grid
    assert len(plots) == 4 and all(isinstance(p, LivePlot) for p in plots)
    assert [p._config.title for p in plots] == ["A", "B", "C", ""]
    assert all(p._config.y_min == -5 for p in plots)  # kwargs reach every cell
    assert dash.canvas.shape == (300, 400, 3)
    # only bottom-right shows fps/hints
    assert [p._config.show_fps for p in plots] == [False, False, False, True]


def test_cells_render_into_their_tile(grid):
    dash, plots = grid
    plots[3].add_series("x").push("x", np.zeros(50))
    img = dash.update_all({})
    np.testing.assert_array_equal(img[150:, 200:], plots[3].canvas)
    np.testing.assert_array_equal(img[:150, :200], plots[0].canvas)


def test_mouse_routed_to_cell(grid, monkeypatch):
    dash, plots = grid
    seen = {}
    for i, p in enumerate(plots):
        orig = p._do_render

        def spy(i=i, orig=orig, **kw):
            seen[i] = kw["mouse_pos"]
            return orig(**kw)

        monkeypatch.setattr(p, "_do_render", spy)
    monkeypatch.setattr(type(dash._mouse), "position", property(lambda self: (250, 20)))
    dash.update_all({})
    assert seen == {0: None, 1: (50, 20), 2: None, 3: None}


def test_keys_apply_to_all_cells(grid, tmp_path):
    dash, plots = grid
    dash._config.screenshot_dir = str(tmp_path)
    plots[0].add_series("t").push("t", [1, 2])
    plots[1].add_series("t").push("t", [3])
    dash._handle_key(ord("p"))
    assert all(p.paused for p in plots)
    plots[0].push("t", 9)
    assert plots[0]._series["t"].count == 2  # paused
    dash._handle_key(ord("p"))
    dash._handle_key(ord("t"))
    assert all(p._renderer.theme.name == "light" for p in plots)
    path = dash.export_csv()
    rows = list(csv.reader(open(path)))[1:]
    assert [r[0] for r in rows] == ["A/t", "A/t", "B/t"]
    assert process_key(ord("r")).reset
    dash._handle_key(ord("r"))
    assert all(s.count == 0 for p in plots for s in p._series.values())


def test_bad_cells():
    dash = Dashboard(1, 2)
    dash.add_plot(0, 0)
    with pytest.raises(ValueError):
        dash.add_plot(0, 0)
    with pytest.raises(IndexError):
        dash.add_plot(1, 0)
    with pytest.raises(ValueError):
        Dashboard(0, 1)
    dash.close()


def test_cell_size_overrides_config():
    dash = Dashboard(1, 1, cell_size=(300, 100))
    p = dash.add_plot(0, 0, PlotConfig(width=999, height=999))
    assert p.canvas.shape == (100, 300, 3)
    dash.close()


def test_dashboard_hidpi(monkeypatch):
    monkeypatch.setenv("LIVEPLOT_SCALE", "1.5")
    dash, plots = subplots(2, 3, cell_size=(201, 101))
    cw, ch = round(201 * 1.5), round(101 * 1.5)
    assert dash.canvas.shape == (2 * ch, 3 * cw, 3)
    assert plots[0].canvas.shape == (ch, cw, 3)
    plots[5].push(1.0)
    img = dash.update_all({})
    np.testing.assert_array_equal(img[ch:, 2 * cw :], plots[5].canvas)
    assert dash._recorder._width == 3 * cw
    dash.close()


def test_a_key_toggles_every_cell(grid):
    from live_plot import AutoScaleMode

    dash, plots = grid
    plots[0]._config.auto_scale = AutoScaleMode.AUTO  # mixed: one auto, rest fixed
    dash._handle_key(ord("a"))
    assert all(p._config.auto_scale == AutoScaleMode.FIXED for p in plots)
    dash._handle_key(ord("a"))
    assert all(p._config.auto_scale != AutoScaleMode.FIXED for p in plots)


def test_spanning_plot_fills_its_cells_and_gets_mouse_events():
    import cv2
    import numpy as np
    import pytest

    from live_plot import Dashboard, PlotConfig

    dash = Dashboard(3, 3, cell_size=(200, 100))
    big = dash.add_plot(0, 0, PlotConfig(time_window=10), rowspan=2, colspan=3)
    small = [dash.add_plot(2, c) for c in range(3)]
    assert big.canvas.shape[:2] == (200, 600)
    with pytest.raises(ValueError):
        dash.add_plot(1, 1)  # covered by the big plot
    with pytest.raises(IndexError):
        dash.add_plot(2, 2, colspan=2)  # off the grid
    big.add_series("d").push("d", np.arange(100.0), t=np.arange(100.0))
    for p in small:
        p.add_series("s").push("s", [1.0, 2.0])
    frame = dash._do_render()
    assert frame.shape[:2] == (300, 600)
    assert np.array_equal(frame[:200, :600], big.canvas)
    assert np.array_equal(frame[200:, 400:], small[2].canvas)
    assert dash._last_cell() == (2, 2) and small[2]._config.show_fps and not big._config.show_fps
    # a drag that starts in the right half of the big plot pans the big plot
    px, py, pw, ph = big._renderer._geom
    x, y = 450, py + 40
    dash._handle_mouse(
        [
            (cv2.EVENT_LBUTTONDOWN, x, y, 1),
            (cv2.EVENT_MOUSEMOVE, x + 100, y, cv2.EVENT_FLAG_LBUTTON),
            (cv2.EVENT_LBUTTONUP, x + 100, y, 0),
        ]
    )
    assert big._renderer.view is not None and all(p._renderer.view is None for p in small)
    dash.close()

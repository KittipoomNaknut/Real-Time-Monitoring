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

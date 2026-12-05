import csv
import time

import numpy as np

from live_plot import LivePlot, PlotConfig, subplots
from live_plot.logger import CsvLogger


def rows(path):
    return list(csv.reader(open(path)))


def test_logs_exact_plotted_samples_and_events(tmp_path):
    p = LivePlot(PlotConfig(time_window=10))
    p.add_series("temp").add_threshold(80, "max")
    p.log_to(str(tmp_path))
    p.push("temp", [70.0, 90.0, np.inf], t=[1.0, 2.0, 3.0])  # inf is stored as nan
    p.push("temp", 75.0, t=4.0)
    p.mark("pump on")
    files = p.stop_logging()
    data, events = files
    assert rows(data) == [
        ["t", "series", "value"],
        ["1.000000", "temp", "70"],
        ["2.000000", "temp", "90"],
        ["3.000000", "temp", "nan"],
        ["4.000000", "temp", "75"],
    ]
    kinds = [(r[1], r[2]) for r in rows(events)[1:]]
    assert kinds == [("alarm", "temp"), ("clear", "temp"), ("marker", "")]
    assert rows(events)[3][3] == "pump on"
    p.close()


def test_index_mode_batch_gets_increasing_wall_times(tmp_path):
    p = LivePlot(PlotConfig())
    p.add_series("a").log_to(str(tmp_path))
    p.push("a", 1.0)
    p.push("a", np.arange(5.0))
    data, _ = p.stop_logging()
    t = [float(r[0]) for r in rows(data)[1:]]
    assert len(t) == 6 and all(np.diff(t) >= 0)
    assert abs(t[-1] - time.time()) < 5
    p.close()


def test_rotation_starts_new_files(tmp_path):
    lg = CsvLogger(str(tmp_path), rotate=0.2)
    lg.write("x", np.array([1.0]), np.array([1.0]))
    time.sleep(0.35)
    lg.write("x", np.array([2.0]), np.array([2.0]))
    lg.close()
    data_files = [f for f in lg.files if not f.name.endswith("_events.csv")]
    assert len(data_files) == 2
    assert [rows(f)[1][2] for f in data_files] == ["1", "2"]


def test_names_with_commas_are_quoted(tmp_path):
    lg = CsvLogger(str(tmp_path), rotate=None)
    lg.write('a,"b"', np.array([1.0]), np.array([2.0]))
    lg.close()
    assert rows(lg.files[0])[1] == ["1.000000", 'a,"b"', "2"]


def test_dashboard_shared_log_prefixes_panels(tmp_path):
    dash, (a, b) = subplots(1, 2, titles=["Temp", "Flow"], cell_size=(200, 120))
    a.add_series("t")
    b.add_series("f")
    dash.log_to(str(tmp_path))
    a.push("t", 1.0)
    b.push("f", 2.0)
    data, _ = dash.stop_logging()
    assert sorted(r[1] for r in rows(data)[1:]) == ["Flow/f", "Temp/t"]
    a.push("t", 3.0)  # logging stopped: nothing more written, no error
    dash.close()


def test_close_flushes_log(tmp_path):
    p = LivePlot(PlotConfig())
    p.add_series("a").log_to(str(tmp_path))
    p.push("a", np.arange(1000.0))
    p.close()
    data = next(tmp_path.glob("liveplot_*[0-9].csv"))
    assert len(rows(data)) == 1001


def test_dashboard_marker_logged_once(tmp_path):
    dash, (a, b) = subplots(1, 2, cell_size=(200, 120))
    a.add_series("t").push("t", 1.0)
    b.add_series("f").push("f", 1.0)
    dash.log_to(str(tmp_path))
    dash._handle_key(ord("m"))
    _, events = dash.stop_logging()
    assert [r[1] for r in rows(events)[1:]] == ["marker"]
    assert all(len(q._renderer.markers) == 1 for q in (a, b))
    dash.close()

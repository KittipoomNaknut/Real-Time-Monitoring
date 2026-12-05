import urllib.request

import cv2
import numpy as np

from live_plot import LivePlot, PlotConfig, subplots


def get(url, n=None):
    with urllib.request.urlopen(url, timeout=5) as r:
        return r.headers.get("Content-Type"), (r.read(n) if n else r.read())


def test_headless_page_snapshot_and_stream():
    p = LivePlot(PlotConfig(width=320, height=200, title="Boiler"))
    p.add_series("t").push("t", np.arange(50.0))
    web = p.serve(port=0, fps=30)
    ctype, page = get(web.url + "/")
    assert "text/html" in ctype and b'src="/stream"' in page and b"Boiler" in page
    ctype, jpg = get(web.url + "/snapshot.jpg")
    img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    assert ctype == "image/jpeg" and img.shape == (200, 320, 3)
    with urllib.request.urlopen(web.url + "/stream", timeout=5) as r:
        assert r.headers["Content-Type"].startswith("multipart/x-mixed-replace")
        data = b""
        while data.count(b"--frame") < 3:
            data += r.read(4096)
    assert data.count(b"\xff\xd8") >= 2  # at least two JPEG frames
    p.close()  # stops the server
    try:
        get(web.url + "/")
        raise AssertionError("server still up after close()")
    except OSError:
        pass


def test_404():
    p = LivePlot(PlotConfig(width=200, height=100))
    web = p.serve(port=0)
    try:
        urllib.request.urlopen(web.url + "/missing", timeout=5)
        raise AssertionError("expected 404")
    except urllib.error.HTTPError as e:
        assert e.code == 404
    p.close()


def test_dashboard_streams_whole_grid():
    dash, plots = subplots(1, 2, cell_size=(160, 100))
    for q in plots:
        q.add_series("s").push("s", [1, 2, 3])
    web = dash.serve(port=0)
    _, jpg = get(web.url + "/snapshot.jpg")
    img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    assert img.shape == (100, 320, 3)
    dash.close()

import os
import socket
import sys
import time

import pytest

from live_plot import LivePlot, PlotConfig, sources
from live_plot.sources import parse_line


def test_parse_formats():
    assert parse_line("1.5, 2 ,3") == {"ch0": 1.5, "ch1": 2.0, "ch2": 3.0}
    assert parse_line("1;2", names=["a", "b"]) == {"a": 1.0, "b": 2.0}
    assert parse_line("temp=21.5 hum=40") == {"temp": 21.5, "hum": 40.0}
    assert parse_line("temp:21.5,hum:40") == {"temp": 21.5, "hum": 40.0}
    assert parse_line('{"t": 1, "on": true, "s": "x"}') == {"t": 1.0}
    assert parse_line("7", names=["only"]) == {"only": 7.0}
    assert parse_line("") == {} and parse_line("{bad json") == {} and parse_line("x=abc") == {}
    assert parse_line("1,oops,3") == {"ch0": 1.0, "ch2": 3.0}


def wait_for(cond, timeout=3.0):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if cond():
            return True
        time.sleep(0.02)
    return False


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_udp_source_creates_series_and_pushes():
    p = LivePlot(PlotConfig())
    port = free_port()
    src = sources.udp(p, port, host="127.0.0.1")
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as tx:
        tx.sendto(b"temp=20 hum=50\ntemp=21 hum=51\n", ("127.0.0.1", port))
        tx.sendto(b"garbage", ("127.0.0.1", port))
    assert wait_for(lambda: src.count == 4 and src.errors == 1)
    assert list(p._series["temp"].get_data()) == [20.0, 21.0]
    assert p._series["hum"].latest == 51.0
    src.stop()
    assert not src.running
    p.close()


@pytest.mark.skipif(sys.platform == "win32", reason="pty is POSIX only")
def test_serial_source_over_pty():
    pytest.importorskip("serial")
    master, slave = os.openpty()
    p = LivePlot(PlotConfig())
    src = sources.serial(p, os.ttyname(slave), names=["a", "b"])
    os.write(master, b"1.0,2.0\r\n3.0,4.0\n")
    assert wait_for(lambda: src.count == 4)
    assert list(p._series["a"].get_data()) == [1.0, 3.0]
    assert p._series["b"].latest == 4.0
    src.stop()
    os.close(master)
    os.close(slave)
    p.close()


def test_missing_optional_dependency_message(monkeypatch):
    import builtins

    real_import = builtins.__import__

    def fake(name, *a, **k):
        if name in ("serial", "paho.mqtt.client"):
            raise ImportError(name)
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", fake)
    p = LivePlot(PlotConfig())
    with pytest.raises(ImportError, match=r"live-plot\[serial\]"):
        sources.serial(p, "/dev/null")
    with pytest.raises(ImportError, match=r"live-plot\[mqtt\]"):
        sources.mqtt(p, "localhost", "x/#")
    p.close()

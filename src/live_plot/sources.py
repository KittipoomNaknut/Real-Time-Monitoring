"""
Data sources — feed a plot from UDP, a serial port or MQTT on a background thread.

    from live_plot import LivePlot, sources

    plot = LivePlot(PlotConfig(time_window=10))
    src = sources.udp(plot, port=9000)             # or sources.serial(plot, "/dev/ttyUSB0")
    plot.show()                                    # src.stop() to end early

Accepted message formats (one sample per line / datagram / MQTT payload):
    1.2,3.4,5            CSV  -> series named by `names`, else "ch0", "ch1", ...
    temp=1.2 hum=40      key=value pairs (space, comma or ; separated)
    {"temp": 1.2}        JSON object (numbers only are used)
    1.2                  a bare number -> `names[0]`, or the MQTT topic, or "ch0"

Unknown series are created on first sight. serial() needs ``pyserial`` and
mqtt() needs ``paho-mqtt``: ``pip install live-plot[serial]`` / ``[mqtt]``.
"""

from __future__ import annotations

import json
import re
import socket
import threading

_SPLIT_KV = re.compile(r"[\s,;]+")


def parse_line(text: str, names: list[str] | None = None) -> dict[str, float]:
    """Parse one message into {series: value}. Unparseable fields are skipped."""
    text = text.strip()
    if not text:
        return {}
    if text.startswith("{"):
        try:
            obj = json.loads(text)
        except ValueError:
            return {}
        return {
            str(k): float(v)
            for k, v in obj.items()
            if isinstance(v, (int, float)) and not isinstance(v, bool)
        }
    if "=" in text or ":" in text:
        out = {}
        for part in _SPLIT_KV.split(text):
            key, sep, val = part.partition("=") if "=" in part else part.partition(":")
            if sep:
                try:
                    out[key.strip()] = float(val)
                except ValueError:
                    pass
        return out
    out = {}
    for i, field in enumerate(f for f in re.split(r"[,;\s]+", text) if f):
        try:
            value = float(field)
        except ValueError:
            continue
        out[names[i] if names and i < len(names) else f"ch{i}"] = value
    return out


class Source:
    """A background reader. ``stop()`` ends it; ``count`` is samples delivered."""

    def __init__(self, plot, names: list[str] | None, target):
        """``target(source)`` runs on the background thread until ``source._stop`` is set."""
        self.plot, self.names = plot, names
        self.count = 0
        self.errors = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(
            target=target, args=(self,), daemon=True, name="liveplot-src"
        )

    def _start(self) -> Source:
        self._thread.start()
        return self

    @property
    def running(self) -> bool:
        return self._thread.is_alive()

    def deliver(self, text: str, default_name: str | None = None) -> None:
        """Parse one message and push it (creating series as needed)."""
        names = self.names
        if default_name and not names:
            names = [default_name]
        values = parse_line(text, names)
        if not values:
            self.errors += 1
            return
        plot = self.plot
        with plot._lock:
            for name in values:
                if name not in plot._series:
                    plot.add_series(name)
            plot.push_all(values)
        self.count += len(values)

    def stop(self, timeout: float = 2.0) -> None:
        self._stop.set()
        if self._thread.is_alive() and threading.current_thread() is not self._thread:
            self._thread.join(timeout)


# ── UDP ────────────────────────────────────────────────────
def udp(plot, port: int, host: str = "0.0.0.0", names: list[str] | None = None) -> Source:
    """Listen for datagrams on host:port; each line of a datagram is one message."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind((host, port))
    sock.settimeout(0.2)  # so stop() is noticed

    def run(src: Source) -> None:
        with sock:
            while not src._stop.is_set():
                try:
                    data, _ = sock.recvfrom(65535)
                except TimeoutError:
                    continue
                except OSError:
                    break
                for line in data.decode("utf-8", "replace").splitlines():
                    src.deliver(line)

    return Source(plot, names, run)._start()


# ── Serial ─────────────────────────────────────────────────
def serial(
    plot, port: str, baudrate: int = 115200, names: list[str] | None = None, **serial_kwargs
) -> Source:
    """Read newline-terminated messages from a serial port (needs pyserial)."""
    try:
        import serial as pyserial
    except ImportError as e:
        raise ImportError("serial() needs pyserial: pip install live-plot[serial]") from e
    conn = pyserial.Serial(port, baudrate, timeout=0.2, **serial_kwargs)

    def run(src: Source) -> None:
        with conn:
            while not src._stop.is_set():
                try:
                    raw = conn.readline()
                except pyserial.SerialException:
                    break  # device unplugged: the plot's stale_after shows it
                if raw:
                    src.deliver(raw.decode("utf-8", "replace"))

    return Source(plot, names, run)._start()


# ── MQTT ───────────────────────────────────────────────────
def mqtt(
    plot,
    broker: str,
    topic: str,
    port: int = 1883,
    names: list[str] | None = None,
    username: str | None = None,
    password: str | None = None,
) -> Source:
    """
    Subscribe to ``topic`` (wildcards ok). A bare-number payload is named after
    the last topic level, e.g. ``plant/boiler/temp`` -> series ``temp``.
    """
    try:
        import paho.mqtt.client as paho
    except ImportError as e:
        raise ImportError("mqtt() needs paho-mqtt: pip install live-plot[mqtt]") from e

    try:  # paho-mqtt >= 2
        client = paho.Client(paho.CallbackAPIVersion.VERSION2)
    except AttributeError:  # paho-mqtt 1.x
        client = paho.Client()
    if username:
        client.username_pw_set(username, password)

    def on_connect(c, userdata, flags, reason_code, properties=None):
        c.subscribe(topic)

    def on_message(c, userdata, msg):
        src.deliver(msg.payload.decode("utf-8", "replace"), msg.topic.rsplit("/", 1)[-1])

    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(broker, port)

    def run(s: Source) -> None:
        client.loop_start()
        s._stop.wait()
        client.loop_stop()
        client.disconnect()

    src = Source(plot, names, run)  # the callbacks above deliver through it
    return src._start()

"""
CsvLogger — append every sample to rotating CSV files, off the producer's thread.

    plot.log_to("data/", rotate=3600)

Files (one pair per rotation period, named by start time):
    data/liveplot_20261206_120000.csv          t,series,value
    data/liveplot_20261206_120000_events.csv   t,kind,series,detail

``t`` is the sample timestamp in epoch seconds. Writing happens on a
background thread fed by a queue, so push() never waits on the disk.
"""

from __future__ import annotations

import queue
import threading
import time
from datetime import datetime
from pathlib import Path

import numpy as np

_STOP = object()


def _csv_field(text: str) -> str:
    if any(c in text for c in ',"\n'):
        return '"' + text.replace('"', '""') + '"'
    return text


class CsvLogger:
    def __init__(self, directory: str, rotate: float | None = 3600.0, prefix: str = "liveplot"):
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)
        self.rotate = rotate
        self.prefix = prefix
        self.files: list[Path] = []  # every data/event file opened, in order
        self._q: queue.SimpleQueue = queue.SimpleQueue()
        self._data = self._events = None
        self._opened_at = 0.0
        self._thread = threading.Thread(target=self._run, name="liveplot-logger", daemon=True)
        self._thread.start()

    # ── producer side (any thread, cheap) ──
    def write(self, series: str, times: np.ndarray, values: np.ndarray) -> None:
        self._q.put(("d", series, times, values))

    def event(self, kind: str, series: str = "", detail: str = "", t: float | None = None) -> None:
        self._q.put(("e", time.time() if t is None else t, kind, series, detail))

    def close(self) -> None:
        """Flush everything queued and close the files. Blocks until written."""
        if self._thread.is_alive():
            self._q.put(_STOP)
            self._thread.join()

    # ── writer thread ──
    def _open(self, now: float) -> None:
        self._close_files()
        stamp = datetime.fromtimestamp(now).strftime("%Y%m%d_%H%M%S")
        base = self.directory / f"{self.prefix}_{stamp}"
        data_path, event_path = Path(f"{base}.csv"), Path(f"{base}_events.csv")
        n = 1
        while data_path.exists():  # two rotations within one second
            data_path, event_path = Path(f"{base}_{n}.csv"), Path(f"{base}_{n}_events.csv")
            n += 1
        self._data = open(data_path, "w", newline="", buffering=1 << 16)
        self._data.write("t,series,value\n")
        self._events = open(event_path, "w", newline="")
        self._events.write("t,kind,series,detail\n")
        self.files += [data_path, event_path]
        self._opened_at = now

    def _close_files(self) -> None:
        for f in (self._data, self._events):
            if f is not None:
                f.close()
        self._data = self._events = None

    def _run(self) -> None:
        try:
            while True:
                item = self._q.get()
                if item is _STOP:
                    break
                now = time.time()
                if self._data is None or (self.rotate and now - self._opened_at >= self.rotate):
                    self._open(now)
                if item[0] == "d":
                    _, series, times, values = item
                    name = _csv_field(series)
                    self._data.write(
                        "".join(
                            f"{t:.6f},{name},{v:.10g}\n"
                            for t, v in zip(times.tolist(), values.tolist(), strict=True)
                        )
                    )
                else:
                    _, t, kind, series, detail = item
                    self._events.write(
                        f"{t:.6f},{kind},{_csv_field(series)},{_csv_field(detail)}\n"
                    )
                    self._events.flush()  # events are rare and matter: write through
                if self._q.empty():
                    self._data.flush()
        finally:
            self._close_files()

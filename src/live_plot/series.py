"""
Series — Circular buffer data container with O(1) push and built-in statistics.

Circular Buffer Mechanism:
==========================
Fixed-size numpy array with a write head that wraps around.
When buffer is full, oldest data is silently overwritten.

    Buffer: [ d  e  f  g  a  b  c ]
                              ↑ head=4
    Logical order: a b c d e f g
    get_data() uses np.roll(-head) to unwrap.

Performance vs list:
    list.append + list.pop(0)  →  O(n) per pop (shift all elements)
    circular buffer push       →  O(1) always (write at head, increment)
    For buffer_size=1000: circular is ~100x faster per push.

Memory:
    Uses __slots__ to eliminate per-instance __dict__ overhead.
    Each Series: buffer_size × 8 bytes (float64) + ~64 bytes overhead.
    1000-point series = ~8 KB.
"""

from __future__ import annotations

import math
import time

import numpy as np

from .config import SeriesConfig


class Series:
    """A single data series backed by a circular buffer."""

    __slots__ = ("config", "_buffer", "_times", "_size", "_head", "_count", "total", "last_times")

    def __init__(self, config: SeriesConfig, buffer_size: int, track_time: bool = False):
        if config.color is None:  # used without LivePlot, which assigns palette colors
            config.color = (255, 100, 255)
        self.config = config
        self._size = buffer_size
        self._buffer = np.full(buffer_size, np.nan, dtype=np.float64)
        # timestamps (seconds) parallel to _buffer; only allocated for a time X-axis
        self._times = np.full(buffer_size, np.nan) if track_time else None
        self._head = 0
        self._count = 0
        self.total = 0  # samples ever pushed (not capped): anchors index-mode markers
        self.last_times: np.ndarray | None = None  # times of the last extend() batch

    def push(self, value: float, t: float | None = None) -> None:
        """Add a value. Handles None, NaN, inf gracefully.

        ``t`` is the sample time in seconds (default: time.time()); only kept
        when the series tracks time. Times must not decrease.
        """
        clean = self._clean(value)
        self._buffer[self._head] = clean
        if self._times is not None:
            self._times[self._head] = time.time() if t is None else t
        self._head = (self._head + 1) % self._size
        self._count = min(self._count + 1, self._size)
        self.total += 1

    @staticmethod
    def _clean(value) -> float:
        """float(value), or NaN for None / NaN / inf / anything non-numeric."""
        if value is None:
            return np.nan
        try:
            clean = float(value)
        except (ValueError, TypeError):
            return np.nan
        return clean if math.isfinite(clean) else np.nan

    def extend(self, values, t=None) -> np.ndarray:
        """Add many values at once (vectorized). NaN/inf/None become NaN.

        ``t``: array of sample times. If omitted, times are spread evenly
        between the previous sample and now. Returns the cleaned values
        (all of them, even those a small buffer can't keep).
        """
        try:
            arr = np.asarray(values, dtype=np.float64).ravel()
        except (TypeError, ValueError):  # mixed junk like [1, None, "x"]
            arr = np.array([self._clean(v) for v in values], dtype=np.float64)
        arr = np.where(np.isfinite(arr), arr, np.nan)
        k = len(arr)
        if k == 0:
            return arr
        if self._times is not None:
            if t is None:
                now = time.time()
                last = self.latest_time
                start = last if self._count and last < now else now
                t = np.linspace(start, now, k + 1)[1:]
            self.last_times = np.broadcast_to(np.asarray(t, np.float64), (k,))
            self._ring_write(self._times, self.last_times)
        self._ring_write(self._buffer, arr)
        self._head = (self._head + k) % self._size
        self._count = min(self._count + k, self._size)
        self.total += k
        return arr

    def _ring_write(self, buf: np.ndarray, arr: np.ndarray) -> None:
        """Write arr at the head with wraparound (head is not advanced)."""
        k, size, head = len(arr), self._size, self._head
        if k >= size:
            # keep the newest `size` values; the oldest lands where the head ends up
            buf[:] = np.roll(arr[-size:], (head + k) % size)
            return
        end = head + k
        if end <= size:
            buf[head:end] = arr
        else:
            first = size - head
            buf[head:] = arr[:first]
            buf[: k - first] = arr[first:]

    def get_data(self) -> np.ndarray:
        """Return data in chronological order (oldest → newest)."""
        if self._count < self._size:
            return self._buffer[: self._count].copy()
        return np.roll(self._buffer, -self._head).copy()

    def get_times(self) -> np.ndarray | None:
        """Timestamps in chronological order, or None if time isn't tracked."""
        if self._times is None:
            return None
        if self._count < self._size:
            return self._times[: self._count].copy()
        return np.roll(self._times, -self._head).copy()

    @property
    def latest_time(self) -> float:
        """Timestamp of the newest sample (nan if none or untracked)."""
        if self._times is None or self._count == 0:
            return np.nan
        return self._times[(self._head - 1) % self._size]

    @property
    def latest(self) -> float:
        """Most recently pushed value."""
        if self._count == 0:
            return np.nan
        idx = (self._head - 1) % self._size
        return self._buffer[idx]

    @property
    def count(self) -> int:
        """Number of data points stored (up to buffer_size)."""
        return self._count

    @property
    def valid_count(self) -> int:
        """Number of non-NaN data points."""
        if self._count < self._size:
            return int(np.count_nonzero(~np.isnan(self._buffer[: self._count])))
        return int(np.count_nonzero(~np.isnan(self._buffer)))

    def get_min_max(self) -> tuple[float, float]:
        """Return (min, max) of valid data. Returns (nan, nan) if no data."""
        data = self._buffer[: self._count]
        if self._count == 0:
            return (np.nan, np.nan)
        # fmin/fmax skip NaN without allocating a filtered copy; all-NaN -> NaN
        return (float(np.fmin.reduce(data)), float(np.fmax.reduce(data)))

    def clear(self) -> None:
        """Reset all data."""
        self._buffer[:] = np.nan
        if self._times is not None:
            self._times[:] = np.nan
        self._head = 0
        self._count = 0
        self.total = 0

"""
Interactions — Mouse tracking, keyboard shortcuts, screenshot & video recording.

Keyboard Shortcuts (cross-platform):
=====================================
  Q / ESC  — Quit
  P / SPACE — Pause/Resume data collection
  S        — Save screenshot (PNG)
  R        — Reset (clear all data)
  V        — Start/stop video recording (MP4)
  T        — Cycle theme (dark → light → midnight → ...)
  E        — Export all series to CSV
  A        — Toggle Y auto-scale / freeze current range
  M        — Drop an event marker at the newest sample
  I        — Show/hide min/avg/max/sd of the visible data
  Z / X    — Zoom the X axis in / out (around the mouse); left-drag pans,
             right-drag selects a range to zoom into
  L        — Back to live (also: double-click)
  +/-      — Increase/decrease target FPS by 10
"""

from __future__ import annotations

import csv
import itertools
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

_MOUSELEAVE = getattr(cv2, "EVENT_MOUSELEAVE", -1)


# ────────────────────────────────────────────────────────────
# Mouse State
# ────────────────────────────────────────────────────────────
class MouseTracker:
    """
    Tracks mouse position inside an OpenCV window.

    OpenCV mouse callbacks run on the HighGUI thread, same as the
    thread that called cv2.imshow(). No cross-thread concerns if
    you read mouse_pos from the same thread.
    """

    def __init__(self):
        self._pos: tuple[int, int] | None = None
        self._inside = False
        self._attached_window: str | None = None
        self._events: list[tuple[int, int, int, int]] = []  # clicks / drags for gestures

    def attach(self, window_name: str) -> bool:
        """
        Register mouse callback for a named window.

        Returns True if successful, False if window not ready.

        On Linux with Qt backend + Wayland, the window handle may not
        be ready immediately after cv2.namedWindow(). The caller should
        ensure cv2.waitKey(1) is called first to let Qt process events.
        """
        self._attached_window = window_name
        try:
            cv2.setMouseCallback(window_name, self._callback)
            return True
        except cv2.error:
            # Window not ready yet (Qt/Wayland race condition)
            # Will retry on next _ensure_window call
            return False

    _GESTURE_EVENTS = (
        cv2.EVENT_LBUTTONDOWN,
        cv2.EVENT_LBUTTONUP,
        cv2.EVENT_RBUTTONDOWN,
        cv2.EVENT_RBUTTONUP,
        cv2.EVENT_LBUTTONDBLCLK,
    )
    _DRAG_FLAGS = cv2.EVENT_FLAG_LBUTTON | cv2.EVENT_FLAG_RBUTTON

    def _callback(self, event: int, x: int, y: int, flags: int, param) -> None:
        if event in self._GESTURE_EVENTS or (
            event == cv2.EVENT_MOUSEMOVE and flags & self._DRAG_FLAGS
        ):
            self._events.append((event, x, y, flags))
        if event == cv2.EVENT_MOUSEMOVE:
            self._pos = (x, y)
            self._inside = True
        elif event == _MOUSELEAVE:  # not defined in every OpenCV build
            self._inside = False
            self._pos = None

    def drain(self) -> list[tuple[int, int, int, int]]:
        """Take the queued click/drag events (event, x, y, flags)."""
        events, self._events = self._events, []
        return events

    @property
    def position(self) -> tuple[int, int] | None:
        """Current mouse (x, y) or None if outside window."""
        return self._pos if self._inside else None


# ────────────────────────────────────────────────────────────
# CSV export
# ────────────────────────────────────────────────────────────
def export_csv(
    series_map: dict,
    order: list,
    path: str | None = None,
    directory: str = ".",
    labels: dict[str, str] | None = None,
) -> str:
    """
    Write every series' buffer as tidy CSV: ``series,t,value``.

    ``t`` is the sample timestamp in time mode, otherwise the sample index
    (0 = oldest kept). Missing samples are written as ``nan``. Loads directly
    with ``pandas.read_csv``. ``labels`` overrides the series column per name.
    Returns the file path.
    """
    if path is None:
        Path(directory).mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
        path = str(Path(directory) / f"liveplot_{stamp}.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["series", "t", "value"])
        for name in order:
            s = series_map.get(name)
            if s is None or s.count == 0:
                continue
            values = s.get_data()
            t = s.get_times()
            if t is None:
                t = np.arange(len(values))
            label = (labels or {}).get(name) or s.config.label or name
            w.writerows(zip(itertools.repeat(label), t.tolist(), values.tolist()))
    return path


# ────────────────────────────────────────────────────────────
# Screenshot
# ────────────────────────────────────────────────────────────
def save_screenshot(canvas: np.ndarray, directory: str = ".") -> str:
    """
    Save current canvas as PNG with timestamp filename.

    Returns the full path of the saved file.
    """
    path = Path(directory)
    path.mkdir(parents=True, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    filename = path / f"liveplot_{timestamp}.png"
    cv2.imwrite(str(filename), canvas)
    return str(filename)


# ────────────────────────────────────────────────────────────
# Video Recording
# ────────────────────────────────────────────────────────────
class VideoRecorder:
    """
    Record the plot to an MP4 file using OpenCV VideoWriter.

    Cross-platform codec selection:
      - Windows: 'mp4v' (MPEG-4) or 'H264' (if available)
      - Linux: 'mp4v' (MPEG-4) — most universally available
      - Fallback: 'XVID' (widely supported)
    """

    def __init__(self, width: int, height: int, fps: float = 30.0, directory: str = "."):
        self._width = width
        self._height = height
        self._fps = fps
        self._directory = directory
        self._writer: cv2.VideoWriter | None = None
        self._filepath: str | None = None
        self._recording = False

    def start(self, fps: float | None = None) -> str:
        """Start recording. Returns filepath.

        Pass the measured frame rate as ``fps`` so playback runs at real speed.
        """
        if fps and fps > 1:
            self._fps = fps
        path = Path(self._directory)
        path.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self._filepath = str(path / f"liveplot_{timestamp}.mp4")

        # Try codecs in order of preference
        codecs = ["mp4v", "avc1", "XVID"]
        for codec in codecs:
            fourcc = cv2.VideoWriter_fourcc(*codec)
            self._writer = cv2.VideoWriter(
                self._filepath, fourcc, self._fps, (self._width, self._height)
            )
            if self._writer.isOpened():
                self._recording = True
                return self._filepath
            self._writer.release()

        raise RuntimeError(
            f"No suitable video codec found. Tried: {codecs}. "
            f"Install ffmpeg: sudo apt install ffmpeg (Linux) / choco install ffmpeg (Windows)"
        )

    def write_frame(self, frame: np.ndarray) -> None:
        """Write a frame. No-op if not recording."""
        if self._recording and self._writer is not None:
            self._writer.write(frame)

    def stop(self) -> str | None:
        """Stop recording. Returns filepath or None."""
        if self._writer is not None:
            self._writer.release()
            self._writer = None
        self._recording = False
        return self._filepath

    @property
    def is_recording(self) -> bool:
        return self._recording

    @property
    def filepath(self) -> str | None:
        return self._filepath


# ────────────────────────────────────────────────────────────
# Keyboard Action Dispatcher
# ────────────────────────────────────────────────────────────
@dataclass
class KeyAction:
    """Result of processing a key press."""

    quit: bool = False
    toggle_pause: bool = False
    screenshot: bool = False
    reset: bool = False
    toggle_recording: bool = False
    cycle_theme: bool = False
    export_csv: bool = False
    toggle_autoscale: bool = False
    mark: bool = False
    toggle_stats: bool = False
    zoom: float = 0.0  # x zoom factor (<1 in, >1 out); 0 = none
    go_live: bool = False
    fps_delta: int = 0
    status_message: str = ""


def process_key(key: int) -> KeyAction:
    """
    Map a normalized key code to an action.

    Uses normalized 8-bit key codes (already masked by normalize_key).
    """
    if key < 0:
        return KeyAction()

    action = KeyAction()

    if key == ord("q") or key == 27:  # Q or ESC
        action.quit = True
    elif key == ord("p") or key == 32:  # P or Space
        action.toggle_pause = True
    elif key == ord("s"):
        action.screenshot = True
    elif key == ord("r"):
        action.reset = True
    elif key == ord("v"):
        action.toggle_recording = True
    elif key == ord("t"):
        action.cycle_theme = True
    elif key == ord("e"):
        action.export_csv = True
    elif key == ord("a"):
        action.toggle_autoscale = True
    elif key == ord("m"):
        action.mark = True
    elif key == ord("i"):
        action.toggle_stats = True
    elif key == ord("z"):
        action.zoom = 0.5
    elif key == ord("x"):
        action.zoom = 2.0
    elif key == ord("l"):
        action.go_live = True
    elif key == ord("+") or key == ord("="):
        action.fps_delta = 10
    elif key == ord("-") or key == ord("_"):
        action.fps_delta = -10

    return action

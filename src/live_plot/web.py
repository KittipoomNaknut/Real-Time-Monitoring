"""
Web view — stream a plot as MJPEG over HTTP (stdlib only), e.g. to a phone.

    plot.serve(8080)                       # http://127.0.0.1:8080
    plot.serve(8080, host="0.0.0.0")       # reachable from the LAN (read-only view)

Works next to the OpenCV window (frames come from it) or headless: without
a window loop the server renders frames itself, so a script can be just
producer thread(s) + ``plot.serve(8080, block=True)``.

Endpoints: ``/`` page, ``/stream`` multipart MJPEG, ``/snapshot.jpg``.
"""

from __future__ import annotations

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import cv2

_PAGE = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>html,body{{margin:0;height:100%;background:#191919}}
img{{display:block;width:100%;height:100%;object-fit:contain}}</style>
</head><body><img src="/stream" alt="{title} live plot"></body></html>"""


class WebServer:
    """MJPEG server for one LivePlot. ``url``, ``stop()``, ``frames_sent``."""

    def __init__(self, plot, port: int, host: str, fps: float, quality: int):
        self.plot, self.fps, self.quality = plot, fps, quality
        self.frames_sent = 0
        self._jpeg: bytes | None = None
        self._jpeg_at = 0.0
        self.stream_fps = 0.0  # measured publish rate (shown on headless frames)
        self._cond = threading.Condition()
        self._stop = threading.Event()
        server = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):  # keep the console quiet
                pass

            def do_GET(self):
                if self.path in ("/", "/index.html"):
                    title = plot._config.title or plot._window_name
                    body = _PAGE.format(title=title).encode()
                    self._send(200, "text/html; charset=utf-8", body)
                elif self.path.startswith("/snapshot"):
                    self._send(200, "image/jpeg", server.frame())
                elif self.path.startswith("/stream"):
                    self._stream()
                else:
                    self._send(404, "text/plain", b"not found")

            def _send(self, code, ctype, body):
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def _stream(self):
                self.send_response(200)
                self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                last = None
                try:
                    while not server._stop.is_set():
                        jpeg = server.frame(newer_than=last)
                        last = jpeg
                        self.wfile.write(
                            b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: "
                            + str(len(jpeg)).encode()
                            + b"\r\n\r\n"
                            + jpeg
                            + b"\r\n"
                        )
                        server.frames_sent += 1
                except (BrokenPipeError, ConnectionResetError):
                    pass  # client went away

        self._httpd = ThreadingHTTPServer((host, port), Handler)
        self._httpd.daemon_threads = True
        self.url = f"http://{host if host != '0.0.0.0' else '127.0.0.1'}:{self._httpd.server_port}"
        threading.Thread(target=self._httpd.serve_forever, daemon=True, name="liveplot-web").start()

    def publish(self, img, force: bool = False) -> None:
        """Called with each frame the window shows (encoded at most at ``fps``)."""
        now = time.monotonic()
        if not force and now - self._jpeg_at < 1.0 / self.fps:
            return
        ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, self.quality])
        if ok:
            with self._cond:
                if self._jpeg_at:
                    rate = 1.0 / max(now - self._jpeg_at, 1e-6)
                    self.stream_fps = (
                        rate if not self.stream_fps else 0.8 * self.stream_fps + 0.2 * rate
                    )
                self._jpeg, self._jpeg_at = buf.tobytes(), now
                self._cond.notify_all()

    def frame(self, newer_than: bytes | None = None) -> bytes:
        """Latest JPEG; renders one itself when no window loop is feeding frames."""
        deadline = time.monotonic() + 1.0 / self.fps
        with self._cond:
            while self._jpeg is None or self._jpeg is newer_than:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._cond.wait(remaining)
            fresh = self._jpeg is not None and self._jpeg is not newer_than
        if not fresh:  # headless (or window paused): draw a frame here
            with self.plot._lock:
                img = self.plot._do_render(fps=self.stream_fps).copy()
            self.publish(img, force=True)
        with self._cond:
            return self._jpeg

    def stop(self) -> None:
        self._stop.set()
        self._httpd.shutdown()
        self._httpd.server_close()

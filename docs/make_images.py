"""
Regenerate the README images (offscreen, no window needed):

    uv run --with pillow python docs/make_images.py

Deterministic: synthetic signals with a fixed seed.
"""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np

from live_plot import AutoScaleMode, LivePlot, PlotConfig, SeriesConfig, subplots

OUT = Path(__file__).parent / "images"
SCALE = 1.5
rng = np.random.default_rng(7)
T0 = time.time() - 60  # epoch seconds so history ticks show wall-clock time


def signals(t):
    """Synthetic plant: temperature, vibration (noisy, high rate), pressure, flow."""
    temp = 72 + 9 * np.sin(t * 0.45) + 4 * np.sin(t * 1.7) + rng.normal(0, 0.25, len(t))
    vib = rng.normal(0, 0.6, len(t)) * (1 + 0.8 * (np.sin(t * 0.8) > 0.6))
    pres = 4.2 + 0.5 * np.sin(t * 0.3) + rng.normal(0, 0.03, len(t))
    flow = 12 + 2 * np.cos(t * 0.6) + rng.normal(0, 0.1, len(t))
    return temp, vib, pres, flow


def save(name, img):
    cv2.imwrite(str(OUT / name), img, [cv2.IMWRITE_PNG_COMPRESSION, 9])
    print("wrote", name, img.shape[1], "x", img.shape[0])


def settle(p, n=40, **kw):
    img = None
    for _ in range(n):
        img = p._do_render(fps=60.0, **kw)
    return img.copy()


def build_dashboard(scale):
    dash, (a, b, c, d) = subplots(
        2,
        2,
        titles=["Boiler temperature  °C", "Vibration  g", "Line pressure  bar", "Flow  m³/h"],
        cell_size=(640, 300),
        time_window=10,
        auto_scale=AutoScaleMode.AUTO,
        smooth_auto_scale=False,
        scale=scale,
    )
    a.add_series("temp").add_zone(80, None, "critical", "trip").add_zone(76, 80, "warning", "high")
    b.add_series("x", SeriesConfig(label="axial"))
    c.add_series("p").add_threshold(4.6, "max", hysteresis=0.05)
    d.add_series("flow", SeriesConfig(label="actual")).add_series(
        "sp", SeriesConfig(label="setpoint")
    )
    return dash, (a, b, c, d)


def feed(plots, t):
    a, b, c, d = plots
    temp, vib, pres, flow = signals(t - T0)
    ts = t[::10]
    a.push("temp", temp[::10], t=ts)
    b.push("x", vib, t=t)
    c.push("p", pres[::10], t=ts)
    d.push("flow", flow[::10], t=ts)
    d.push("sp", np.full(len(ts), 12.0), t=ts)


def hero():
    dash, plots = build_dashboard(SCALE)
    t = T0 + np.arange(0, 30, 0.001)  # 30 s at 1 kHz
    feed(plots, t)
    plots[0].mark("burner on", t=T0 + 26)
    save("hero.png", settle(dash))
    dash.close()


def hero_gif():
    """Animated preview. Smooth signals only: per-frame noise makes GIFs huge."""
    from PIL import Image

    dash, (a, d) = subplots(
        1,
        2,
        titles=["Boiler temperature  °C", "Flow  m³/h"],
        cell_size=(560, 260),
        time_window=10,
        auto_scale=AutoScaleMode.AUTO,
        smooth_auto_scale=False,
        scale=1.0,
    )
    a.add_series("temp").add_zone(80, None, "critical", "trip").add_zone(76, 80, "warning", "high")
    d.add_series("flow", SeriesConfig(label="actual")).add_series(
        "sp", SeriesConfig(label="setpoint")
    )

    def push(t):
        k = t - T0
        a.push("temp", 72 + 9 * np.sin(k * 0.45) + 4 * np.sin(k * 1.7), t=t)
        d.push("flow", 12 + 2 * np.cos(k * 0.6) + 0.4 * np.sin(k * 3.1), t=t)
        d.push("sp", np.full(len(t), 12.0), t=t)

    push(T0 + np.arange(0, 12, 0.02))
    frames, t_now = [], T0 + 12
    for i in range(90):  # 6 s at 15 fps
        t = t_now + np.arange(0, 1 / 15, 0.02)
        push(t)
        t_now = t[-1] + 0.02
        if i == 40:
            a.mark("burner on")
        img = dash._do_render(fps=60.0)
        frames.append(
            Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).quantize(
                32, dither=Image.Dither.NONE
            )
        )
    frames[0].save(
        OUT / "hero.gif",
        save_all=True,
        append_images=frames[1:],
        duration=66,
        loop=0,
        optimize=True,
    )
    print("wrote hero.gif", len(frames), "frames")
    dash.close()


def monitor():
    """Zones, a tripped threshold, markers and a tooltip in one shot."""
    p = LivePlot(
        PlotConfig(
            title="Reactor  ·  zones, alarm, markers",
            width=900,
            height=420,
            time_window=20,
            auto_scale=AutoScaleMode.AUTO,
            smooth_auto_scale=False,
            y_min_span=10,
            scale=SCALE,
        )
    )
    p.add_series("temp", SeriesConfig(label="core"))
    p.add_zone(None, 60, "good", "normal").add_zone(85, None, "critical", "danger")
    p.add_threshold(80, "alarm", delay=0.5, hysteresis=2)
    t = T0 + np.arange(0, 20, 0.02)
    k = t - T0
    temp = (
        66 + 6 * np.sin(k * 0.5) + np.where(k > 14, (k - 14) * 3.2, 0) + rng.normal(0, 0.4, len(t))
    )
    p.push("temp", temp, t=t)
    p.mark("valve open", t=T0 + 6).mark("pump trip", t=T0 + 14)
    px, py, pw, ph = p._renderer._geom
    img = settle(p)
    img = p._do_render(fps=60.0, mouse_pos=(px + int(pw * 0.55), py + ph // 2)).copy()
    save("monitor.png", img)
    p.close()


def stats_and_band():
    p = LivePlot(
        PlotConfig(
            title="1 kHz sensor  ·  min/max band + stats (I)",
            width=900,
            height=380,
            time_window=10,
            auto_scale=AutoScaleMode.AUTO,
            smooth_auto_scale=False,
            show_stats=True,
            scale=SCALE,
        )
    )
    p.add_series("a", SeriesConfig(label="accel")).add_series("b", SeriesConfig(label="filtered"))
    t = T0 + np.arange(0, 10, 0.001)
    k = t - T0
    raw = np.sin(k * 1.3) * 2 + rng.normal(0, 0.5, len(t))
    p.push("a", raw, t=t)
    p.push("b", np.convolve(raw, np.ones(200) / 200, mode="same"), t=t)
    save("stats.png", settle(p))
    p.close()


def history():
    p = LivePlot(
        PlotConfig(
            title="History  ·  drag to pan, right-drag to zoom",
            width=900,
            height=380,
            time_window=10,
            auto_scale=AutoScaleMode.AUTO,
            smooth_auto_scale=False,
            scale=SCALE,
        )
    )
    p.add_series("v", SeriesConfig(label="signal"))
    t = T0 + np.arange(0, 40, 0.004)
    k = t - T0
    p.push("v", np.sin(k * 2) + 0.6 * (k > 21) - 0.9 * (k > 27) + rng.normal(0, 0.05, len(t)), t=t)
    p.mark("valve open", t=T0 + 21).mark("pump trip", t=T0 + 27)
    p._do_render()
    p.pan_x(-1.6)
    px, py, pw, ph = p._renderer._geom
    p._renderer.selection = (px + int(pw * 0.30), px + int(pw * 0.55))
    save("history.png", settle(p, mouse_pos=None))
    p.close()


def stale():
    p = LivePlot(
        PlotConfig(
            title="Signal loss  ·  stale_after=2",
            width=900,
            height=300,
            time_window=10,
            auto_scale=AutoScaleMode.AUTO,
            smooth_auto_scale=False,
            stale_after=2,
            scale=SCALE,
        )
    )
    p.add_series("ok", SeriesConfig(label="line A")).add_series(
        "lost", SeriesConfig(label="line B")
    )
    now = time.time()
    t = now - 10 + np.arange(0, 10, 0.01)
    p.push("ok", 50 + 5 * np.sin(t), t=t)
    cut = t < now - 4
    p.push("lost", 40 + 4 * np.cos(t[cut] * 1.3), t=t[cut])
    p._last_data["lost"] = time.monotonic() - 4  # stopped 4 s ago
    save("stale.png", settle(p))
    p.close()


def themes():
    tiles = []
    for name in ("dark", "light", "midnight"):
        p = LivePlot(
            PlotConfig(
                title=f'theme="{name}"',
                width=420,
                height=260,
                theme=name,
                auto_scale=AutoScaleMode.AUTO,
                smooth_auto_scale=False,
                show_shortcuts_hint=False,
                show_fps=False,
                scale=SCALE,
            )
        )
        x = np.linspace(0, 4 * np.pi, 200)
        for i, n in enumerate(("a", "b", "c")):
            p.add_series(n)
            p.push(n, np.sin(x + i * 1.1) * (1 + 0.3 * i))
        tiles.append(settle(p))
        p.close()
    gap = np.full((tiles[0].shape[0], 12, 3), 255, np.uint8)
    save("themes.png", np.hstack([tiles[0], gap, tiles[1], gap, tiles[2]]))


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    hero()
    monitor()
    stats_and_band()
    history()
    stale()
    themes()
    hero_gif()

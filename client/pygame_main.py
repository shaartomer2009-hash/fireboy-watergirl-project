from __future__ import annotations

import argparse
import array
import json
import math
import random
import socket
import struct
import threading
import time
from typing import Any, Dict, List, Tuple, Optional

import pygame as pg

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 5555

SCREEN_W, SCREEN_H = 960, 540
FPS = 60


# =========================
# Protocol
# =========================
def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("socket closed")
        buf += chunk
    return buf


def send_msg(sock: socket.socket, obj: dict) -> None:
    data = json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    sock.sendall(struct.pack("!I", len(data)) + data)


def recv_msg(sock: socket.socket) -> dict:
    raw_len = _recv_exact(sock, 4)
    (ln,) = struct.unpack("!I", raw_len)
    if ln <= 0 or ln > 2_000_000:
        raise ValueError(f"invalid message length: {ln}")
    data = _recv_exact(sock, ln)
    return json.loads(data.decode("utf-8"))


# =========================
# UI / Theme
# =========================
OUTLINE = (10, 10, 12)

COL_TEXT = (245, 245, 248)
COL_SUB = (200, 205, 215)
COL_DIM = (160, 170, 180)

COL_ACCENT = (80, 210, 255)    # water highlight (bright cyan-blue)
COL_ACCENT2 = (255, 120, 40)   # fire highlight (vivid orange)


LEVEL_INFO = {
    "level1": {
        "tag": "Tutorial • Moving Bridge",
        "desc": "Learn hazards + diamonds. Acid gap is too wide — you must use the moving bridge."
    },
    "level2": {
        "tag": "New • Elevator + Timing Spikes",
        "desc": "Use a vertical elevator to reach the upper route. Moving spikes teach timing."
    },
    "level3": {
        "tag": "New • Swing Chasm",
        "desc": "A big chasm blocks progress. You must time the swing platform to cross safely."
    },
    "level4": {
        "tag": "New • Platform Chain",
        "desc": "Two moving platforms in a row. You must jump P1→P2 over long acid."
    },
    "level5": {
        "tag": "New • Double Swing",
        "desc": "Two swing platforms back-to-back. Momentum + timing like the original game."
    },
    "level6": {
        "tag": "Final • Split Routes",
        "desc": "Parallel routes + a dangerous center platform. Finish both doors together."
    },
}

THEMES = {
    "cave": {"top": (38, 22, 55), "bottom": (55, 30, 35), "fire": 1.0, "water": 1.0, "accent": (150, 120, 190)},
    "lava": {"top": (42, 18, 30), "bottom": (80, 28, 18), "fire": 1.35, "water": 0.75, "accent": (255, 110, 35)},
    "water": {"top": (18, 28, 54), "bottom": (20, 54, 74), "fire": 0.75, "water": 1.35, "accent": (70, 190, 255)},
    "crystal": {"top": (28, 24, 58), "bottom": (30, 48, 64), "fire": 0.95, "water": 1.15, "accent": (180, 130, 255)},
    "final": {"top": (18, 18, 28), "bottom": (58, 32, 54), "fire": 1.25, "water": 1.25, "accent": (255, 210, 90)},
}


# =========================
# Visual helpers
# =========================
def clamp(x: float, a: float, b: float) -> float:
    return a if x < a else b if x > b else x


def draw_gradient_bg(surf: pg.Surface, t: float = 0.0, theme_name: str = "cave") -> None:
    """Animated Fire & Water cave background — dark stone with lava glow left, water glow right."""
    w, h = surf.get_size()
    pulse_fire = 0.5 + 0.5 * math.sin(t * 0.8)
    pulse_water = 0.5 + 0.5 * math.sin(t * 0.6 + 1.2)

    theme = THEMES.get(theme_name, THEMES["cave"])

    # Base cave gradient: dark stone ceiling → themed cavern floor
    top = theme["top"]
    bot_mid = theme["bottom"]
    for y in range(h):
        a = y / max(1, h - 1)
        # Blend left (warm/fire) vs right (cool/water) at bottom
        base_r = int(top[0] * (1 - a) + bot_mid[0] * a)
        base_g = int(top[1] * (1 - a) + bot_mid[1] * a)
        base_b = int(top[2] * (1 - a) + bot_mid[2] * a)
        c = (base_r, base_g, base_b)
        pg.draw.line(surf, c, (0, y), (w, y))

    # Lava/fire glow from bottom-left — strong orange bloom
    fire_glow = pg.Surface((w, h), pg.SRCALPHA)
    fa = min(255, int((110 + 55 * pulse_fire) * float(theme["fire"])))
    pg.draw.circle(fire_glow, (255, 110, 20, fa),       (-w // 8, h), int(w * 0.65))
    pg.draw.circle(fire_glow, (255, 70, 10, min(255, fa + 40)), (-w // 8, h), int(w * 0.38))
    pg.draw.circle(fire_glow, (255, 200, 80, 60),       (-w // 8, h), int(w * 0.18))
    surf.blit(fire_glow, (0, 0))

    # Water glow from bottom-right — strong blue bloom
    water_glow = pg.Surface((w, h), pg.SRCALPHA)
    wa = min(255, int((100 + 48 * pulse_water) * float(theme["water"])))
    pg.draw.circle(water_glow, (20, 150, 255, wa),       (w + w // 8, h), int(w * 0.65))
    pg.draw.circle(water_glow, (10, 100, 255, min(255, wa + 40)), (w + w // 8, h), int(w * 0.38))
    pg.draw.circle(water_glow, (120, 220, 255, 60),      (w + w // 8, h), int(w * 0.18))
    surf.blit(water_glow, (0, 0))

    # Stalactites — stone spikes hanging from ceiling
    stl_col = (18, 12, 24)
    stl_hi = (34, 24, 40)
    for i in range(22):
        sx = (hash2(i, 3) & 0x7FF) % w
        sh = int(h * 0.06) + int((hash2(i, 7) & 0x3F) * h // 640)
        sw = 8 + (hash2(i, 11) & 0x12)
        pts = [(sx - sw // 2, 0), (sx + sw // 2, 0), (sx, sh)]
        pg.draw.polygon(surf, stl_col, pts)
        pg.draw.line(surf, stl_hi, (sx - sw // 4, 1), (sx, sh - 2), width=2)

    # Stalagmites — stone spikes rising from floor
    for i in range(16):
        sx = (hash2(i + 70, 5) & 0x7FF) % w
        sh = int(h * 0.045) + int((hash2(i, 9) & 0x28) * h // 640)
        sw = 6 + (hash2(i + 70, 13) & 0xC)
        pts = [(sx - sw // 2, h), (sx + sw // 2, h), (sx, h - sh)]
        pg.draw.polygon(surf, stl_col, pts)

    # Floating embers (left/fire side) and water sparkles (right/water side)
    for i in range(55):
        hv = hash2(i, 41) & 0xFF
        side = hv & 1
        half_w = max(1, w // 2)
        ex = (hash2(i, 17) & 0x7FF) % half_w
        if side == 1:
            ex = w - ex  # water side (right half)
        ey_range = max(1, int(h * 0.78))
        ey_base = hash2(i, 23) % ey_range + int(h * 0.08)
        speed = 22 + (hv % 22)
        ey = int(ey_base - (t * speed) % ey_range)
        if ey < int(h * 0.08):
            ey += ey_range
        br = int(110 + 100 * math.sin(t * 2.8 + i * 0.85))
        if side == 0:  # fire ember
            col = (min(255, br + 90), max(0, br // 2 - 20), 8)
        else:          # water sparkle
            col = (8, max(0, br // 3), min(255, br + 90))
        rr = 1 if hv % 3 != 0 else 2
        pg.draw.circle(surf, col, (ex, ey), rr)

    accent = theme["accent"]
    deco = pg.Surface((w, h), pg.SRCALPHA)
    for i in range(18):
        sx = (hash2(i + 31, 97) & 0x7FF) % w
        sy = int(h * 0.16) + ((hash2(i + 43, 29) & 0x7FF) % max(1, int(h * 0.68)))
        if theme_name == "crystal":
            size = 14 + (hash2(i, 51) & 18)
            pts = [(sx, sy - size), (sx + size // 2, sy), (sx, sy + size), (sx - size // 2, sy)]
            pg.draw.polygon(deco, (*accent, 50), pts)
            pg.draw.polygon(deco, (230, 220, 255, 70), pts, width=2)
        elif theme_name == "water":
            pg.draw.circle(deco, (*accent, 28), (sx, sy), 12 + (hash2(i, 17) & 16), width=2)
            pg.draw.line(deco, (*accent, 45), (sx, sy - 18), (sx - 4, sy + 22), width=2)
        elif theme_name == "lava":
            pg.draw.line(deco, (*accent, 55), (sx - 20, sy), (sx + 18, sy + 8), width=3)
            pg.draw.line(deco, (255, 210, 90, 45), (sx - 14, sy + 1), (sx + 12, sy + 6), width=1)
        elif theme_name == "final":
            pg.draw.circle(deco, (*accent, 36), (sx, sy), 7 + (hash2(i, 17) & 7))
    surf.blit(deco, (0, 0))


def blit_text_center(surf: pg.Surface, font: pg.font.Font, text: str, y: int, color: Tuple[int, int, int]) -> None:
    img = font.render(text, True, color)
    surf.blit(img, (surf.get_width() // 2 - img.get_width() // 2, y))


def draw_panel(surf: pg.Surface, rect: pg.Rect, fill: Tuple[int, int, int, int], border: Tuple[int, int, int, int],
               radius: int = 18, border_w: int = 2) -> None:
    tmp = pg.Surface((rect.w, rect.h), pg.SRCALPHA)
    pg.draw.rect(tmp, fill, tmp.get_rect(), border_radius=radius)
    pg.draw.rect(tmp, border, tmp.get_rect(), width=border_w, border_radius=radius)
    surf.blit(tmp, rect.topleft)


def hash2(a: int, b: int) -> int:
    return (a * 73856093) ^ (b * 19349663)


def draw_stone_tile(surf: pg.Surface, x: int, y: int, ts: int) -> None:
    # Cave stone: dark warm grey-brown — rough cavern rock
    hv = hash2(x // ts, y // ts) & 255
    var = (hv % 14) - 7
    base = (60 + var, 50 + var // 2, 46 + var)
    hi = (88, 74, 66)
    lo = (34, 26, 22)
    r = pg.Rect(x, y, ts, ts)

    pg.draw.rect(surf, base, r, border_radius=4)
    pg.draw.rect(surf, lo, r, width=2, border_radius=4)
    # top-left highlight (stone bevel)
    pg.draw.line(surf, hi, (x + 3, y + 3), (x + ts - 4, y + 3))
    pg.draw.line(surf, hi, (x + 3, y + 3), (x + 3, y + ts - 4))
    # bottom-right shadow
    pg.draw.line(surf, lo, (x + 3, y + ts - 4), (x + ts - 4, y + ts - 4))
    pg.draw.line(surf, lo, (x + ts - 3, y + 4), (x + ts - 3, y + ts - 4))

    # Lava crack (glowing orange-red)
    if hv < 62:
        px = x + 5 + (hv % (ts - 10))
        py = y + 5
        pg.draw.line(surf, (155, 55, 8), (px, py), (px - 6, py + ts - 9), width=2)
        pg.draw.line(surf, (230, 105, 28), (px, py), (px - 3, py + ts // 2), width=1)
    # Horizontal crack (dark)
    if 112 < hv < 148:
        cy2 = y + 5 + (hv % (ts - 10))
        pg.draw.line(surf, (28, 18, 14), (x + 5, cy2), (x + ts - 7, cy2 + 3), width=2)
    # Water moss / drip spot (teal-blue)
    if 193 < hv < 222:
        mx = x + 8 + (hv % (ts - 16))
        my = y + ts - 9
        pg.draw.circle(surf, (32, 90, 112), (mx, my), 3)
    # Water drip streak (very faint blue-white line)
    if 228 < hv < 252:
        dx2 = x + 10 + (hv % max(1, ts - 20))
        pg.draw.line(surf, (48, 112, 170), (dx2, y + 4), (dx2 - 1, y + ts - 5), width=1)


def draw_solid_block(surf: pg.Surface, rect_like: list) -> None:
    rx, ry, rw, rh = rect_like
    rr = pg.Rect(int(rx), int(ry), int(rw), int(rh))
    if rr.w <= 0 or rr.h <= 0:
        return

    pg.draw.rect(surf, OUTLINE, rr.inflate(4, 4), border_radius=6)
    pg.draw.rect(surf, (72, 60, 54), rr, border_radius=5)
    pg.draw.rect(surf, (34, 26, 22), rr, width=2, border_radius=5)
    pg.draw.line(surf, (104, 88, 78), (rr.left + 4, rr.top + 3), (rr.right - 5, rr.top + 3), width=2)
    pg.draw.line(surf, (30, 22, 19), (rr.left + 4, rr.bottom - 3), (rr.right - 5, rr.bottom - 3), width=2)


def draw_tunnel(surf: pg.Surface, d: dict, theme_name: str) -> None:
    x, y = int(d["x"]), int(d["y"])
    w, h = int(d["w"]), int(d["h"])
    rr = pg.Rect(x, y, w, h)
    theme = THEMES.get(theme_name, THEMES["cave"])
    accent = theme["accent"]
    glow = pg.Surface((w + 34, h + 34), pg.SRCALPHA)
    pg.draw.ellipse(glow, (*accent, 42), glow.get_rect())
    surf.blit(glow, (x - 17, y - 17))
    pg.draw.ellipse(surf, OUTLINE, rr.inflate(12, 12))
    pg.draw.ellipse(surf, (8, 7, 12), rr)
    inner = rr.inflate(-18, -18)
    pg.draw.ellipse(surf, (2, 2, 5), inner)
    pg.draw.arc(surf, (*accent, 180), rr.inflate(-8, -8), math.pi, math.tau, width=4)


def draw_waterfall(surf: pg.Surface, d: dict, t: float) -> None:
    x, y = int(d["x"]), int(d["y"])
    w, h = int(d["w"]), int(d["h"])
    rr = pg.Rect(x, y, w, h)
    water = pg.Surface((w, h), pg.SRCALPHA)
    pg.draw.rect(water, (55, 170, 255, 70), water.get_rect(), border_radius=10)
    for i in range(max(4, w // 14)):
        sx = int((i + 0.25) * w / max(1, w // 14))
        offset = int((t * 90 + i * 23) % max(1, h))
        pg.draw.line(water, (180, 240, 255, 120), (sx, -offset), (sx - 8, h - offset), width=3)
        pg.draw.line(water, (80, 200, 255, 80), (sx + 7, h - offset // 2), (sx + 2, -offset // 2), width=2)
    surf.blit(water, rr.topleft)
    pg.draw.rect(surf, (180, 240, 255, 95), rr, width=2, border_radius=10)


def draw_lavafall(surf: pg.Surface, d: dict, t: float) -> None:
    x, y = int(d["x"]), int(d["y"])
    w, h = int(d["w"]), int(d["h"])
    rr = pg.Rect(x, y, w, h)
    lava = pg.Surface((w, h), pg.SRCALPHA)
    pg.draw.rect(lava, (255, 75, 18, 85), lava.get_rect(), border_radius=10)
    for i in range(max(4, w // 12)):
        sx = int((i + 0.5) * w / max(1, w // 12))
        offset = int((t * 70 + i * 31) % max(1, h))
        pg.draw.line(lava, (255, 210, 80, 125), (sx, -offset), (sx + 6, h - offset), width=3)
        pg.draw.line(lava, (255, 85, 20, 120), (sx - 7, h - offset // 2), (sx - 2, -offset // 2), width=2)
    surf.blit(lava, rr.topleft)
    pg.draw.rect(surf, (255, 180, 60, 100), rr, width=2, border_radius=10)


def draw_crystal_cluster(surf: pg.Surface, d: dict, t: float) -> None:
    x, y = int(d["x"]), int(d["y"])
    count = int(d.get("count", 7))
    base = tuple(d.get("color", (180, 130, 255)))
    for i in range(count):
        sx = x + (hash2(i, x) % 90) - 45
        sy = y + (hash2(i, y) % 42) - 21
        size = 14 + (hash2(i + 9, x + y) % 24)
        pulse = 35 + int(25 * math.sin(t * 2.0 + i))
        pts = [(sx, sy - size), (sx + size // 3, sy), (sx, sy + size), (sx - size // 3, sy)]
        pg.draw.polygon(surf, OUTLINE, pts, width=4)
        pg.draw.polygon(surf, (*base, 255), pts)
        pg.draw.polygon(surf, (255, 255, 255, 95 + pulse), pts, width=2)


def draw_rune_gate(surf: pg.Surface, d: dict, t: float) -> None:
    x, y = int(d["x"]), int(d["y"])
    radius = int(d.get("r", 44))
    col = tuple(d.get("color", (255, 210, 90)))
    glow = pg.Surface((radius * 3, radius * 3), pg.SRCALPHA)
    c = (radius * 3 // 2, radius * 3 // 2)
    pg.draw.circle(glow, (*col, 40), c, radius + 22)
    pg.draw.circle(glow, (*col, 110), c, radius, width=5)
    for i in range(10):
        a = t * 0.8 + i * math.tau / 10
        p1 = (int(c[0] + math.cos(a) * (radius - 8)), int(c[1] + math.sin(a) * (radius - 8)))
        p2 = (int(c[0] + math.cos(a) * (radius + 5)), int(c[1] + math.sin(a) * (radius + 5)))
        pg.draw.line(glow, (*col, 170), p1, p2, width=3)
    surf.blit(glow, (x - c[0], y - c[1]))


def draw_decorations(surf: pg.Surface, level: dict, t: float) -> None:
    theme_name = str(level.get("theme", "cave"))
    for d in level.get("decorations", []):
        dtype = str(d.get("type", ""))
        if dtype == "tunnel":
            draw_tunnel(surf, d, theme_name)
        elif dtype == "waterfall":
            draw_waterfall(surf, d, t)
        elif dtype == "lavafall":
            draw_lavafall(surf, d, t)
        elif dtype == "crystals":
            draw_crystal_cluster(surf, d, t)
        elif dtype == "rune_gate":
            draw_rune_gate(surf, d, t)


def build_static_world(level: dict) -> pg.Surface:
    world_w = int(level.get("world_w", 1700))
    world_h = int(level.get("world_h", 950))
    ts = 32

    surf = pg.Surface((world_w, world_h))
    draw_gradient_bg(surf, 0.0, str(level.get("theme", "cave")))
    draw_decorations(surf, level, 0.0)

    # background cave rock wall texture (rough cavern stone, staggered rows)
    for yy in range(0, world_h, 50):
        row_offset = 38 if (yy // 50) % 2 == 1 else 0
        for xx in range(-row_offset, world_w, 76):
            hv = hash2(xx // 76, yy // 50) & 255
            var = (hv % 12) - 6
            # Left side warmer (fire), right side cooler (water)
            warm_t = max(0.0, 1.0 - (xx / max(1, world_w)))
            rock_col = (
                22 + var + int(warm_t * 10),
                15 + var // 2 + int(warm_t * 2),
                16 + var + int((1 - warm_t) * 8),
            )
            border_col = (12, 8, 10)
            rr = pg.Rect(xx + 4, yy + 6, 70, 42)
            pg.draw.rect(surf, rock_col, rr, border_radius=5)
            pg.draw.rect(surf, border_col, rr, width=2, border_radius=5)
            # top bevel highlight
            if hv > 170:
                pg.draw.line(surf, (32, 24, 22), (rr.x + 4, rr.y + 3), (rr.x + rr.w - 4, rr.y + 3))
            # lava vein accent (left half of world)
            if hv > 220 and xx < world_w * 0.45:
                pg.draw.line(surf, (130, 45, 8), (rr.x + 3, rr.y + rr.h // 2),
                             (rr.x + rr.w - 3, rr.y + rr.h // 2 + 2), width=1)
            # water seep accent (right half of world)
            elif hv > 215 and xx > world_w * 0.55:
                pg.draw.line(surf, (25, 80, 140), (rr.x + 3, rr.y + 4),
                             (rr.x + 5, rr.y + rr.h - 4), width=1)

    for r in level.get("solids", []):
        rx, ry, rw, rh = r
        for yy in range(int(ry), int(ry + rh), ts):
            for xx in range(int(rx), int(rx + rw), ts):
                draw_stone_tile(surf, xx, yy, ts)

    # base glow pools
    hz = level.get("hazards", {})
    for (col, key) in [((255, 80, 40), "lava"), ((60, 170, 255), "water"), ((120, 255, 140), "acid")]:
        for r in hz.get(key, []):
            rr = pg.Rect(*r)
            base = pg.Surface((rr.w, rr.h), pg.SRCALPHA)
            pg.draw.rect(base, (*col, 160), base.get_rect(), border_radius=10)
            glow = pg.Surface((rr.w + 26, rr.h + 26), pg.SRCALPHA)
            pg.draw.rect(glow, (*col, 55), glow.get_rect(), border_radius=14)
            surf.blit(glow, (rr.x - 13, rr.y - 13))
            surf.blit(base, (rr.x, rr.y))

    # Vignette — dark cave edges
    v = pg.Surface((world_w, world_h), pg.SRCALPHA)
    pg.draw.rect(v, (6, 3, 10, 145), v.get_rect(), width=70, border_radius=40)
    pg.draw.rect(v, (3, 1, 6, 70), v.get_rect(), width=22, border_radius=22)
    surf.blit(v, (0, 0))

    # Cave ceiling darkness — dripping stone atmosphere
    ceil_glow = pg.Surface((world_w, 90), pg.SRCALPHA)
    for gy in range(90):
        alpha = int(50 * (1 - gy / 90))
        pg.draw.line(ceil_glow, (8, 4, 14, alpha), (0, gy), (world_w, gy))
    surf.blit(ceil_glow, (0, 0))

    return surf


def draw_wavy_surface(surf: pg.Surface, rr: pg.Rect, t: float, col: Tuple[int, int, int]) -> None:
    x0, y0, w = rr.x, rr.y, rr.w
    body = pg.Surface((rr.w, rr.h), pg.SRCALPHA)
    pg.draw.rect(body, (*col, 80), body.get_rect(), border_radius=8)
    surf.blit(body, rr.topleft)
    amp, speed, step = 4, 3.0, 8
    pts = []
    for x in range(0, w + 1, step):
        y = int(y0 + 6 + math.sin((x * 0.06) + t * speed) * amp)
        pts.append((x0 + x, y))
    if len(pts) >= 2:
        pg.draw.lines(surf, col, False, pts, width=3)
        pg.draw.lines(surf, (255, 255, 255), False, pts, width=1)


def draw_spikes(surf: pg.Surface, rr: pg.Rect) -> None:
    r = rr
    pg.draw.rect(surf, OUTLINE, r.inflate(6, 6), border_radius=8)
    pg.draw.rect(surf, (118, 52, 62), r, border_radius=8)
    pg.draw.rect(surf, (205, 110, 110), r.inflate(-4, -5), border_radius=6)
    step = max(8, r.w // 10)
    for x in range(r.left, r.right, step):
        pg.draw.polygon(surf, OUTLINE, [(x - 2, r.top), (x + step // 2, r.top - 14), (x + step + 2, r.top)])
        pg.draw.polygon(surf, (245, 230, 230), [(x, r.top), (x + step // 2, r.top - 11), (x + step, r.top)])


def draw_diamond(surf: pg.Surface, d: dict, t: float) -> None:
    if bool(d.get("collected", False)):
        return
    who = str(d.get("who", "fire"))
    col = (255, 210, 120) if who == "fire" else (200, 240, 255)

    x = float(d["x"]); y = float(d["y"])
    cx = int(x + 9); cy = int(y + 9)

    tw = 1.0 + 0.10 * math.sin(t * 6.0 + (x * 0.01))
    r = int(8 * tw)
    pts = [(cx, cy - r), (cx + r, cy), (cx, cy + r), (cx - r, cy)]
    pg.draw.polygon(surf, OUTLINE, pts, width=4)
    pg.draw.polygon(surf, col, pts)
    pg.draw.line(surf, (255, 255, 255), (cx, cy - r + 2), (cx + r - 2, cy), width=2)


def draw_platform(surf: pg.Surface, p: dict, theme_name: str = "cave") -> None:
    rr = pg.Rect(int(float(p["x"])), int(float(p["y"])), int(float(p["w"])), int(float(p["h"])))
    kind = str(p.get("kind", "moving"))
    theme = THEMES.get(theme_name, THEMES["cave"])
    accent = theme["accent"]

    pg.draw.rect(surf, OUTLINE, rr.inflate(8, 8), border_radius=10)
    pg.draw.rect(surf, (75, 78, 86), rr, border_radius=9)
    inner = rr.inflate(-8, -6)
    pg.draw.rect(surf, (185, 190, 205), inner, border_radius=7)
    pg.draw.line(surf, accent, (rr.left + 10, rr.top + 4), (rr.right - 10, rr.top + 4), width=2)

    if kind == "swing":
        px = int(float(p.get("pivot_x", 0.0)))
        py = int(float(p.get("pivot_y", 0.0)))
        pg.draw.line(surf, OUTLINE, (px, py), rr.center, width=6)
        pg.draw.line(surf, (220, 220, 230), (px, py), rr.center, width=3)
        pg.draw.circle(surf, OUTLINE, (px, py), 8)
        pg.draw.circle(surf, accent, (px, py), 5)


def draw_moving_hazard(surf: pg.Surface, h: dict, t: float) -> None:
    rr = pg.Rect(int(float(h["x"])), int(float(h["y"])), int(float(h["w"])), int(float(h["h"])))
    htype = str(h.get("type", "spike"))
    if htype == "blade":
        c = rr.center
        radius = max(16, min(rr.w, rr.h) // 2 + 10)
        pg.draw.circle(surf, OUTLINE, c, radius + 4)
        for i in range(8):
            a = t * 4.0 + i * math.tau / 8
            tip = (int(c[0] + math.cos(a) * radius), int(c[1] + math.sin(a) * radius))
            left = (int(c[0] + math.cos(a + 0.28) * 8), int(c[1] + math.sin(a + 0.28) * 8))
            right = (int(c[0] + math.cos(a - 0.28) * 8), int(c[1] + math.sin(a - 0.28) * 8))
            pg.draw.polygon(surf, (220, 225, 230), [tip, left, right])
        pg.draw.circle(surf, (95, 95, 105), c, 12)
        pg.draw.circle(surf, (235, 235, 240), c, 6)
    elif htype == "crusher":
        pg.draw.rect(surf, OUTLINE, rr.inflate(8, 8), border_radius=6)
        pg.draw.rect(surf, (74, 66, 72), rr, border_radius=5)
        for x in range(rr.left + 8, rr.right - 8, 18):
            pg.draw.line(surf, (170, 160, 165), (x, rr.top + 4), (x + 8, rr.bottom - 5), width=2)
        pg.draw.rect(surf, (220, 90, 90), rr.inflate(-10, -8), width=2, border_radius=4)
    else:
        draw_spikes(surf, rr)


def draw_door(surf: pg.Surface, d: dict, t: float) -> None:
    x, y, w, h = float(d["x"]), float(d["y"]), float(d["w"]), float(d["h"])
    who = str(d.get("who", "fire"))
    opened = bool(d.get("open", False))

    base = (255, 120, 70) if who == "fire" else (90, 190, 255)
    inner = (255, 230, 170) if who == "fire" else (220, 250, 255)

    rr = pg.Rect(int(x), int(y), int(w), int(h))
    pg.draw.rect(surf, OUTLINE, rr.inflate(10, 10), border_radius=18)
    pg.draw.rect(surf, base, rr, border_radius=18)

    inn = rr.inflate(-14, -18)
    if opened:
        glow = pg.Surface((inn.w + 40, inn.h + 40), pg.SRCALPHA)
        pg.draw.ellipse(glow, (*inner, 70), glow.get_rect())
        surf.blit(glow, (inn.x - 20, inn.y - 20))

        a = 0.5 + 0.5 * math.sin(t * 4.0)
        col = (
            int(inner[0] * (0.7 + 0.3 * a)),
            int(inner[1] * (0.7 + 0.3 * a)),
            int(inner[2] * (0.7 + 0.3 * a)),
        )
        pg.draw.rect(surf, col, inn, border_radius=14)
        pg.draw.rect(surf, (255, 255, 255), inn, width=2, border_radius=14)
    else:
        pg.draw.rect(surf, (20, 20, 24), inn, border_radius=14)
        bar = pg.Rect(inn.centerx - 10, inn.centery - 4, 20, 8)
        pg.draw.rect(surf, (200, 200, 200), bar, border_radius=4)
        pg.draw.rect(surf, OUTLINE, bar, width=2, border_radius=4)


def render_character(who: str, size: Tuple[int, int], t: float, state: str) -> pg.Surface:
    w, h = size
    if who == "fire":
        base = (255, 90, 35)
        accent = (255, 220, 120)
    else:
        base = (60, 170, 255)
        accent = (210, 245, 255)

    phase = t * (10.0 if state == "run" else 2.0)
    leg = int(math.sin(phase) * (w * 0.08))

    surf = pg.Surface((w, h), pg.SRCALPHA)

    body = pg.Rect(int(w * 0.26), int(h * 0.30), int(w * 0.48), int(h * 0.44))
    pg.draw.rect(surf, OUTLINE, body.inflate(10, 10), border_radius=18)
    pg.draw.rect(surf, base, body, border_radius=18)

    leg_w = int(w * 0.16); leg_h = int(h * 0.26)
    y_leg = int(h * 0.70)
    r1 = pg.Rect(int(w * 0.32) + leg, y_leg, leg_w, leg_h)
    r2 = pg.Rect(int(w * 0.54) - leg, y_leg, leg_w, leg_h)
    for r in (r1, r2):
        pg.draw.rect(surf, OUTLINE, r.inflate(6, 6), border_radius=12)
        pg.draw.rect(surf, base, r, border_radius=12)

    cx = w // 2
    cy = int(h * 0.18)

    pg.draw.circle(surf, OUTLINE, (cx, cy), 18)
    pg.draw.circle(surf, base, (cx, cy), 16)
    pg.draw.circle(surf, accent, (cx, cy), 8)

    eye_y = cy + 6
    dx = 10
    pg.draw.circle(surf, (245, 245, 245), (cx - dx, eye_y), 5)
    pg.draw.circle(surf, (245, 245, 245), (cx + dx, eye_y), 5)
    pg.draw.circle(surf, OUTLINE, (cx - dx, eye_y), 2)
    pg.draw.circle(surf, OUTLINE, (cx + dx, eye_y), 2)

    return surf


def fit_to_screen(world_w: int, world_h: int) -> Tuple[float, int, int]:
    scale = min(SCREEN_W / world_w, SCREEN_H / world_h)
    view_w = int(world_w * scale)
    view_h = int(world_h * scale)
    off_x = (SCREEN_W - view_w) // 2
    off_y = (SCREEN_H - view_h) // 2
    return scale, off_x, off_y


# SDL physical scancodes. These keep WASD working even when the OS keyboard
# layout is Hebrew or another non-Latin layout.
SC_A = 4
SC_D = 7
SC_M = 16
SC_R = 21
SC_W = 26
SC_SPACE = 44
SC_F1 = 58
SC_RIGHT = 79
SC_LEFT = 80
SC_UP = 82


def physical_down(keys: pg.key.ScancodeWrapper, scancodes_down: set[int], key: int, scancode: int) -> bool:
    return bool(keys[key]) or scancode in scancodes_down


def draw_hud_button(surf: pg.Surface, rect: pg.Rect, label: str, font: pg.font.Font,
                    fill: Tuple[int, int, int, int], border: Tuple[int, int, int, int]) -> None:
    draw_panel(surf, rect, fill, border, radius=8, border_w=1)
    img = font.render(label, True, COL_TEXT)
    surf.blit(img, (rect.centerx - img.get_width() // 2, rect.centery - img.get_height() // 2))


def format_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    mins = int(seconds // 60)
    secs = int(seconds % 60)
    tenths = int((seconds - int(seconds)) * 10)
    return f"{mins:02d}:{secs:02d}.{tenths}"


def make_tone(freq: float, duration: float, volume: float = 0.35, wave: str = "sine") -> Optional[pg.mixer.Sound]:
    if not pg.mixer.get_init():
        return None

    sample_rate = int(pg.mixer.get_init()[0])
    n = max(1, int(sample_rate * duration))
    buf = array.array("h")
    for i in range(n):
        t = i / sample_rate
        env = min(1.0, i / max(1, int(sample_rate * 0.02)), (n - i) / max(1, int(sample_rate * 0.05)))
        if wave == "square":
            v = 1.0 if math.sin(2 * math.pi * freq * t) >= 0 else -1.0
        else:
            v = math.sin(2 * math.pi * freq * t)
        sample = int(v * env * volume * 32767)
        buf.append(sample)
        buf.append(sample)
    return pg.mixer.Sound(buffer=buf.tobytes())


def make_ambient_loop() -> Optional[pg.mixer.Sound]:
    if not pg.mixer.get_init():
        return None

    sample_rate = int(pg.mixer.get_init()[0])
    duration = 12.0
    n = int(sample_rate * duration)
    notes = (73.42, 87.31, 98.00, 110.00, 98.00, 87.31)
    buf = array.array("h")
    for i in range(n):
        t = i / sample_rate
        beat = int((t / duration) * len(notes)) % len(notes)
        base = notes[beat]
        trem = 0.38 + 0.10 * math.sin(2 * math.pi * 0.18 * t)
        v = (
            math.sin(2 * math.pi * base * t) * 0.34
            + math.sin(2 * math.pi * base * 2.0 * t) * 0.08
            + math.sin(2 * math.pi * 36.71 * t) * 0.10
        ) * trem
        sample = int(v * 0.10 * 32767)
        buf.append(sample)
        buf.append(sample)
    return pg.mixer.Sound(buffer=buf.tobytes())


class Audio:
    def __init__(self) -> None:
        self.enabled = False
        self.sounds: Dict[str, Optional[pg.mixer.Sound]] = {}
        self.music: Optional[pg.mixer.Sound] = None
        self.music_channel: Optional[pg.mixer.Channel] = None

    def init(self) -> None:
        try:
            pg.mixer.init(frequency=22050, size=-16, channels=2, buffer=512)
            self.sounds = {
                "diamond": make_tone(880, 0.12, 0.30),
                "respawn": make_tone(160, 0.20, 0.35, "square"),
                "door_open": make_tone(520, 0.28, 0.32),
                "win": make_tone(1046, 0.45, 0.32),
            }
            self.music = make_ambient_loop()
            self.enabled = True
        except Exception:
            self.enabled = False

    def start_music(self) -> None:
        if not self.enabled or self.music is None:
            return
        if self.music_channel is None or not self.music_channel.get_busy():
            self.music_channel = self.music.play(loops=-1, fade_ms=600)
            if self.music_channel:
                self.music_channel.set_volume(0.12)

    def play(self, name: str) -> None:
        if not self.enabled:
            return
        snd = self.sounds.get(name)
        if snd:
            snd.play()


# =========================
# Particles for menu
# =========================
class Particle:
    __slots__ = ("x", "y", "vx", "vy", "r", "a", "kind")

    def __init__(self, w: int, h: int) -> None:
        self.kind = "fire" if random.random() < 0.5 else "water"
        self.r = random.randint(1, 3)
        self.a = random.randint(90, 190)
        if self.kind == "fire":
            # Fire embers: rise from the bottom, drift left/center
            self.x = random.random() * w * 0.65
            self.y = float(h + self.r + 10)
            self.vx = (random.random() * 2 - 1) * 20
            self.vy = -(random.random() * 45 + 22)   # float upward
        else:
            # Water sparkles: drift gently on the right side
            self.x = random.random() * w * 0.65 + w * 0.35
            self.y = random.random() * h
            self.vx = (random.random() * 2 - 1) * 14
            self.vy = (random.random() * 2 - 1) * 16 - 6  # mostly up, slight sway

    def update(self, dt: float, w: int, h: int) -> None:
        self.x += self.vx * dt
        self.y += self.vy * dt
        if self.kind == "fire":
            if self.y < -20:
                self.y = float(h + self.r + 10)
                self.x = random.random() * w * 0.65
                self.vx = (random.random() * 2 - 1) * 20
        else:
            if self.y < -20:
                self.y = float(h + 20)
                self.x = random.random() * w * 0.65 + w * 0.35
        if self.x < -20:
            self.x = float(w + 20)
        if self.x > w + 20:
            self.x = -20.0

    def draw(self, surf: pg.Surface) -> None:
        if self.kind == "fire":
            col = (255, 105, 18, self.a)   # vivid orange ember
        else:
            col = (55, 185, 255, self.a)   # bright water sparkle
        pg.draw.circle(surf, col, (int(self.x), int(self.y)), self.r)


def draw_menu_background(screen: pg.Surface, t: float, particles: List[Particle]) -> None:
    draw_gradient_bg(screen, t)

    # Fire glow — bottom-left corner (lava pool effect)
    glow = pg.Surface((SCREEN_W, SCREEN_H), pg.SRCALPHA)
    a_fire = int(75 + 42 * (0.5 + 0.5 * math.sin(t * 0.95)))
    pg.draw.circle(glow, (255, 100, 18, a_fire), (110, SCREEN_H - 60), 240)
    pg.draw.circle(glow, (255, 55, 8, a_fire // 2), (110, SCREEN_H - 60), 130)

    # Water glow — bottom-right corner (water pool effect)
    a_water = int(68 + 36 * (0.5 + 0.5 * math.sin(t * 0.75 + 1.6)))
    pg.draw.circle(glow, (18, 148, 255, a_water), (SCREEN_W - 110, SCREEN_H - 60), 240)
    pg.draw.circle(glow, (8, 90, 255, a_water // 2), (SCREEN_W - 110, SCREEN_H - 60), 130)

    # Faint center ambient (cave mist)
    pg.draw.circle(glow, (90, 70, 110, 28), (SCREEN_W // 2, SCREEN_H // 2), 280)
    screen.blit(glow, (0, 0), special_flags=pg.BLEND_PREMULTIPLIED)

    # particles (fire embers + water sparkles)
    p_surf = pg.Surface((SCREEN_W, SCREEN_H), pg.SRCALPHA)
    for p in particles:
        p.draw(p_surf)
    screen.blit(p_surf, (0, 0))


def get_level_ui(levels: List[dict], idx: int) -> Tuple[str, str, str]:
    if not levels:
        return ("", "", "")
    lv = levels[idx]
    lv_id = str(lv.get("id", ""))
    lv_name = str(lv.get("name", lv_id))
    info = LEVEL_INFO.get(lv_id, {"tag": "Adventure", "desc": "A mysterious dungeon awaits."})
    return (lv_id, lv_name, f"{info['tag']}\n{info['desc']}")


# =========================
# Main
# =========================
def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    ap.add_argument("--name", default="local")
    args = ap.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    sock.connect((args.host, args.port))
    send_msg(sock, {"type": "hello", "name": args.name})

    welcome = recv_msg(sock)
    assert welcome.get("type") == "welcome", "expected welcome"

    role = str(welcome.get("role", "spectator"))
    server_hz = welcome.get("server_hz", {"state": 20})
    hz_state = int(server_hz.get("state", 20))
    state_dt = 1.0 / max(1, hz_state)

    levels: List[dict] = list(welcome.get("levels", []) or [])
    current_level = str(welcome.get("current_level", ""))

    selected = 0
    for i, lv in enumerate(levels):
        if str(lv.get("id", "")) == current_level:
            selected = i
            break

    # networking state
    state_lock = threading.Lock()
    latest: Dict[str, Any] = {}
    net_ok = threading.Event()
    net_ok.set()

    prev_state: Optional[Dict[str, Any]] = None
    curr_state: Optional[Dict[str, Any]] = None
    curr_recv_t = time.perf_counter()

    def recv_loop() -> None:
        nonlocal prev_state, curr_state, curr_recv_t
        try:
            while net_ok.is_set():
                msg = recv_msg(sock)
                if msg.get("type") == "state":
                    with state_lock:
                        prev_state = curr_state
                        curr_state = msg
                        curr_recv_t = time.perf_counter()
                        latest.clear()
                        latest.update(msg)
        except Exception:
            net_ok.clear()

    threading.Thread(target=recv_loop, daemon=True).start()

    pg.init()
    audio = Audio()
    audio.init()
    audio.start_music()
    screen = pg.display.set_mode((SCREEN_W, SCREEN_H))
    pg.display.set_caption(f"Fire & Water • role={role}")
    clock = pg.time.Clock()

    font = pg.font.SysFont("arial", 18, bold=True)
    font_small = pg.font.SysFont("arial", 14, bold=False)
    font_big = pg.font.SysFont("arial", 56, bold=True)
    font_mid = pg.font.SysFont("arial", 28, bold=True)

    # Game render cache
    level: dict = {"name": "none", "world_w": 1700, "world_h": 950, "solids": [], "hazards": {}}
    level_id = ""
    static_world = build_static_world(level)
    world_w = int(level.get("world_w", 1700))
    world_h = int(level.get("world_h", 950))
    frame_world = pg.Surface((world_w, world_h), pg.SRCALPHA)

    # menu visuals
    particles = [Particle(SCREEN_W, SCREEN_H) for _ in range(70)]
    tip = random.choice([
        "Tip: Fire cannot touch Water pools. Water cannot touch Lava pools.",
        "Tip: Diamonds open doors — each hero must collect their own color.",
        "Tip: Moving platforms carry you. Time your jumps.",
        "Tip: Full-map view helps you plan your route.",
    ])

    # UI states
    # SPLASH -> MAIN -> LEVELS -> GAME -> (WIN -> LEVELS)
    UI_SPLASH = "splash"
    UI_MAIN = "main_menu"
    UI_LEVELS = "level_select"
    UI_HELP = "help"
    UI_GAME = "game"

    ui = UI_SPLASH if role == "controller" else UI_LEVELS  # spectator goes straight to waiting screen
    splash_t = 0.0
    splash_skip = False

    # controls
    send_hz = 45
    send_dt = 1.0 / send_hz
    next_send = time.perf_counter()
    scancodes_down: set[int] = set()

    debug = False
    t_anim = 0.0
    last_audio_tick = -1

    def lerp(a: float, b: float, t: float) -> float:
        return a + (b - a) * t

    running = True
    while running:
        dt = clock.tick(FPS) / 1000.0
        t_anim += dt
        hud_menu_rect = pg.Rect(10, 8, 86, 30)
        hud_reset_rect = pg.Rect(108, 8, 92, 30)
        hud_debug_rect = pg.Rect(212, 8, 106, 30)

        for p in particles:
            p.update(dt, SCREEN_W, SCREEN_H)

        # snapshot state (thread-safe)
        with state_lock:
            st = dict(latest)
            ps = prev_state
            cs = curr_state
            cs_t = curr_recv_t

        won = bool(st.get("won", False)) if st else False

        for ev in pg.event.get():
            if ev.type == pg.QUIT:
                running = False

            elif ev.type == pg.KEYDOWN:
                scancodes_down.add(int(getattr(ev, "scancode", -1)))
                if ev.key == pg.K_ESCAPE:
                    # Esc = back / quit
                    if ui == UI_GAME:
                        ui = UI_LEVELS if role == "controller" else UI_LEVELS
                    elif ui == UI_LEVELS:
                        ui = UI_MAIN if role == "controller" else UI_LEVELS
                    elif ui == UI_HELP:
                        ui = UI_MAIN
                    elif ui == UI_MAIN:
                        running = False
                    else:
                        running = False

                if ui == UI_SPLASH and role == "controller":
                    splash_skip = True

                elif ui == UI_MAIN and role == "controller":
                    # simple main menu mapping
                    if ev.key in (pg.K_RETURN, pg.K_KP_ENTER):
                        ui = UI_LEVELS
                    elif ev.key == pg.K_h:
                        ui = UI_HELP

                elif ui == UI_HELP and role == "controller":
                    if ev.key in (pg.K_RETURN, pg.K_KP_ENTER, pg.K_BACKSPACE):
                        ui = UI_MAIN

                elif ui == UI_LEVELS:
                    if role != "controller":
                        # spectator just watches, no input
                        pass
                    else:
                        if ev.key == pg.K_UP:
                            if levels:
                                selected = (selected - 1) % len(levels)
                        elif ev.key == pg.K_DOWN:
                            if levels:
                                selected = (selected + 1) % len(levels)
                        elif ev.key in (pg.K_RETURN, pg.K_KP_ENTER):
                            if levels:
                                lvl_id = str(levels[selected].get("id", ""))
                                try:
                                    send_msg(sock, {"type": "select_level", "id": lvl_id})
                                except Exception:
                                    net_ok.clear()
                                ui = UI_GAME
                        elif ev.key == pg.K_r:
                            try:
                                send_msg(sock, {"type": "reset_level"})
                            except Exception:
                                net_ok.clear()

                elif ui == UI_GAME:
                    ev_scancode = int(getattr(ev, "scancode", -1))
                    if ev.key == pg.K_F1 or ev_scancode == SC_F1:
                        debug = not debug
                    if (ev.key == pg.K_m or ev_scancode == SC_M) and role == "controller":
                        ui = UI_LEVELS
                    if (ev.key == pg.K_r or ev_scancode == SC_R) and role == "controller":
                        try:
                            send_msg(sock, {"type": "reset_level"})
                        except Exception:
                            net_ok.clear()
                    if won and ev.key in (pg.K_RETURN, pg.K_KP_ENTER) and role == "controller":
                        ui = UI_LEVELS

            elif ev.type == pg.KEYUP:
                scancodes_down.discard(int(getattr(ev, "scancode", -1)))

            elif ev.type == pg.MOUSEBUTTONDOWN and ev.button == 1 and ui == UI_GAME:
                if hud_debug_rect.collidepoint(ev.pos):
                    debug = not debug
                elif hud_menu_rect.collidepoint(ev.pos) and role == "controller":
                    ui = UI_LEVELS
                elif hud_reset_rect.collidepoint(ev.pos) and role == "controller":
                    try:
                        send_msg(sock, {"type": "reset_level"})
                    except Exception:
                        net_ok.clear()

        # =========================
        # SPLASH
        # =========================
        if ui == UI_SPLASH and role == "controller":
            splash_t += dt
            draw_menu_background(screen, t_anim, particles)

            # logo card
            card = pg.Rect(120, 120, SCREEN_W - 240, 260)
            draw_panel(screen, card, (0, 0, 0, 140), (255, 255, 255, 60), radius=22, border_w=2)

            # title
            blit_text_center(screen, font_big, "FIRE  &  WATER", 160, COL_TEXT)
            blit_text_center(screen, font_mid, "Co-op Dungeon Adventure", 230, COL_SUB)

            # characters
            f_img = render_character("fire", (80, 120), t_anim, "idle")
            w_img = render_character("water", (80, 120), t_anim, "idle")
            screen.blit(f_img, (SCREEN_W // 2 - 140, 265))
            screen.blit(w_img, (SCREEN_W // 2 + 60, 265))

            # prompt
            a = 0.5 + 0.5 * math.sin(t_anim * 3.0)
            prompt_col = (int(200 + 55 * a), int(200 + 55 * a), int(200 + 55 * a))
            blit_text_center(screen, font, "Press any key to start", 410, prompt_col)

            # fade in
            fade = int(255 * clamp(1.0 - splash_t / 0.7, 0.0, 1.0))
            if fade > 0:
                overlay = pg.Surface((SCREEN_W, SCREEN_H))
                overlay.fill((0, 0, 0))
                overlay.set_alpha(fade)
                screen.blit(overlay, (0, 0))

            # auto-advance
            if splash_skip or splash_t >= 2.2:
                ui = UI_MAIN

            pg.display.flip()
            continue

        # =========================
        # MAIN MENU
        # =========================
        if ui == UI_MAIN and role == "controller":
            draw_menu_background(screen, t_anim, particles)

            # main card
            card = pg.Rect(90, 85, SCREEN_W - 180, 360)
            draw_panel(screen, card, (0, 0, 0, 140), (255, 255, 255, 55), radius=22, border_w=2)

            blit_text_center(screen, font_big, "FIRE & WATER", 110, COL_TEXT)
            blit_text_center(screen, font_mid, "Choose your adventure", 175, COL_SUB)

            # buttons
            btn1 = pg.Rect(SCREEN_W // 2 - 180, 240, 360, 54)
            btn2 = pg.Rect(SCREEN_W // 2 - 180, 305, 360, 46)
            btn3 = pg.Rect(SCREEN_W // 2 - 180, 360, 360, 46)

            draw_panel(screen, btn1, (20, 25, 34, 210), (*COL_ACCENT, 160), radius=18, border_w=2)
            draw_panel(screen, btn2, (20, 25, 34, 170), (255, 255, 255, 50), radius=18, border_w=2)
            draw_panel(screen, btn3, (20, 25, 34, 170), (255, 255, 255, 50), radius=18, border_w=2)

            blit_text_center(screen, font_mid, "PLAY (Enter)", 252, COL_TEXT)
            blit_text_center(screen, font, "How to Play (H)", 317, COL_TEXT)
            blit_text_center(screen, font, "Quit (Esc)", 372, COL_TEXT)

            # tip
            tip_img = font_small.render(tip, True, COL_DIM)
            screen.blit(tip_img, (SCREEN_W // 2 - tip_img.get_width() // 2, 455))

            pg.display.flip()
            continue

        # =========================
        # HELP
        # =========================
        if ui == UI_HELP and role == "controller":
            draw_menu_background(screen, t_anim, particles)

            card = pg.Rect(80, 70, SCREEN_W - 160, 400)
            draw_panel(screen, card, (0, 0, 0, 150), (255, 255, 255, 55), radius=22, border_w=2)

            blit_text_center(screen, font_mid, "How to Play", 95, COL_TEXT)

            lines = [
                "• Fire (orange): A / D to move, W or Space to jump.",
                "• Water (blue): Left / Right to move, Up to jump.",
                "• Fire dies in WATER pools. Water dies in LAVA pools.",
                "• Both die in ACID + SPIKES.",
                "• Collect diamonds to open your own door.",
                "• Win when both stand inside their open doors.",
                "",
                "In-game:",
                "• M = Level Menu   • R = Reset Level   • F1 = Debug overlay",
                "",
                "Press Enter to go back"
            ]

            y = 140
            for s in lines:
                img = font.render(s, True, COL_SUB if s else COL_SUB)
                screen.blit(img, (110, y))
                y += 28

            pg.display.flip()
            continue

        # =========================
        # LEVEL SELECT (nice)
        # =========================
        if ui == UI_LEVELS:
            draw_menu_background(screen, t_anim, particles)

            # header
            blit_text_center(screen, font_big, "Level Select", 40, COL_TEXT)

            # left list panel
            left = pg.Rect(70, 120, 420, 360)
            draw_panel(screen, left, (0, 0, 0, 150), (255, 255, 255, 55), radius=20, border_w=2)

            # right info panel
            right = pg.Rect(510, 120, 380, 360)
            draw_panel(screen, right, (0, 0, 0, 150), (255, 255, 255, 55), radius=20, border_w=2)

            if role != "controller":
                # spectator message
                msg = font.render("Spectator mode — waiting for controller...", True, (255, 220, 160))
                screen.blit(msg, (SCREEN_W // 2 - msg.get_width() // 2, 86))
            else:
                hint = font_small.render("↑/↓ choose • Enter start • R reset • Esc back", True, COL_DIM)
                screen.blit(hint, (SCREEN_W // 2 - hint.get_width() // 2, 86))

            # list items
            if not levels:
                img = font.render("No levels found on server.", True, (255, 140, 140))
                screen.blit(img, (left.x + 20, left.y + 20))
            else:
                start_y = left.y + 18
                row_h = 44
                visible = min(7, len(levels))
                # keep selection visible
                top_i = max(0, min(selected - visible // 2, len(levels) - visible))

                for i in range(top_i, top_i + visible):
                    lv = levels[i]
                    lv_id = str(lv.get("id", ""))
                    lv_name = str(lv.get("name", lv_id))
                    r = pg.Rect(left.x + 14, start_y + (i - top_i) * row_h, left.w - 28, row_h - 8)

                    sel = (i == selected)
                    if sel:
                        draw_panel(screen, r, (30, 35, 48, 230), (*COL_ACCENT, 180), radius=14, border_w=2)
                    else:
                        draw_panel(screen, r, (18, 20, 28, 170), (255, 255, 255, 35), radius=14, border_w=2)

                    txt = font.render(lv_name, True, COL_TEXT if sel else COL_SUB)
                    screen.blit(txt, (r.x + 12, r.y + 10))

                    # small tag
                    info = LEVEL_INFO.get(lv_id)
                    if info:
                        tag = font_small.render(info["tag"], True, (170, 190, 210) if sel else (150, 165, 180))
                        screen.blit(tag, (r.x + 12, r.y + 26))

                # scrollbar
                if len(levels) > visible:
                    bar_h = int((visible / len(levels)) * (left.h - 30))
                    bar_y = left.y + 15 + int((selected / (len(levels) - 1)) * ((left.h - 30) - bar_h))
                    pg.draw.rect(screen, (255, 255, 255, 35), pg.Rect(left.right - 12, left.y + 15, 6, left.h - 30), border_radius=3)
                    pg.draw.rect(screen, (*COL_ACCENT, 140), pg.Rect(left.right - 12, bar_y, 6, bar_h), border_radius=3)

            # right info content
            lv_id, lv_name, info_text = get_level_ui(levels, selected) if levels else ("", "", "")
            title = font_mid.render(lv_name if lv_name else "—", True, COL_TEXT)
            screen.blit(title, (right.x + 18, right.y + 18))

            # two characters
            f_img = render_character("fire", (52, 78), t_anim, "idle")
            w_img = render_character("water", (52, 78), t_anim, "idle")
            screen.blit(f_img, (right.right - 130, right.y + 16))
            screen.blit(w_img, (right.right - 70, right.y + 16))

            # tag/desc
            yy = right.y + 90
            for line in info_text.split("\n"):
                img = font.render(line, True, COL_SUB)
                screen.blit(img, (right.x + 18, yy))
                yy += 26

            # controls box
            ctl = pg.Rect(right.x + 18, right.bottom - 110, right.w - 36, 92)
            draw_panel(screen, ctl, (12, 14, 20, 170), (255, 255, 255, 35), radius=16, border_w=2)
            l1 = font_small.render("Fire: A/D + W/Space", True, COL_DIM)
            l2 = font_small.render("Water: ←/→ + ↑", True, COL_DIM)
            l3 = font_small.render("Win: both doors open + both inside", True, COL_DIM)
            screen.blit(l1, (ctl.x + 12, ctl.y + 10))
            screen.blit(l2, (ctl.x + 12, ctl.y + 34))
            screen.blit(l3, (ctl.x + 12, ctl.y + 58))

            # net status
            net = "OK" if net_ok.is_set() else "DISCONNECTED"
            net_img = font_small.render(f"Network: {net}", True, (200, 255, 200) if net_ok.is_set() else (255, 160, 160))
            screen.blit(net_img, (20, SCREEN_H - 22))

            pg.display.flip()
            continue

        # =========================
        # GAME (full-map view)
        # =========================
        if ui == UI_GAME:
            if not st:
                screen.fill((0, 0, 0))
                blit_text_center(screen, font, "Waiting for server state...", 20, (255, 255, 255))
                pg.display.flip()
                continue

            # ALWAYS take level from server
            srv_level = st.get("level")
            srv_level_id = str(st.get("level_id", ""))

            if isinstance(srv_level, dict) and srv_level_id and srv_level_id != level_id:
                level = srv_level
                level_id = srv_level_id
                static_world = build_static_world(level)
                world_w = int(level.get("world_w", 1700))
                world_h = int(level.get("world_h", 950))
                frame_world = pg.Surface((world_w, world_h), pg.SRCALPHA)

            world_w = int(level.get("world_w", 1700))
            world_h = int(level.get("world_h", 950))

            # interpolation
            blend = 1.0
            if ps is not None and cs is not None:
                now = time.perf_counter()
                blend = min(1.0, max(0.0, (now - cs_t) / state_dt))

            # players render (interp)
            players_render: Dict[str, dict] = {}
            if ps is None or cs is None:
                players_render = (st.get("players", {}) or {})
            else:
                p_prev = (ps.get("players", {}) or {})
                p_now = (cs.get("players", {}) or {})
                for who, pc in p_now.items():
                    pp = p_prev.get(who, pc)
                    players_render[who] = {
                        **pc,
                        "x": lerp(float(pp.get("x", pc["x"])), float(pc["x"]), blend),
                        "y": lerp(float(pp.get("y", pc["y"])), float(pc["y"]), blend),
                        "vx": lerp(float(pp.get("vx", pc.get("vx", 0.0))), float(pc.get("vx", 0.0)), blend),
                        "vy": lerp(float(pp.get("vy", pc.get("vy", 0.0))), float(pc.get("vy", 0.0)), blend),
                    }

            doors = st.get("doors", {}) or {}
            diamonds = st.get("diamonds", {}) or {}
            platforms = st.get("platforms", {}) or {}
            moving_hazards = st.get("moving_hazards", {}) or {}
            tick = int(st.get("tick", 0))
            elapsed_time = float(st.get("elapsed_time", tick * state_dt))
            total_deaths = sum(int(p.get("deaths", 0)) for p in (st.get("players", {}) or {}).values())

            if tick != last_audio_tick:
                for event in st.get("events", []) or []:
                    et = str(event.get("type", ""))
                    if et in ("diamond", "respawn", "door_open", "win"):
                        audio.play(et)
                last_audio_tick = tick

            # input send
            now = time.perf_counter()
            keys = pg.key.get_pressed()
            fire_left_down = physical_down(keys, scancodes_down, pg.K_a, SC_A)
            fire_right_down = physical_down(keys, scancodes_down, pg.K_d, SC_D)
            fire_jump_down = (
                physical_down(keys, scancodes_down, pg.K_w, SC_W)
                or physical_down(keys, scancodes_down, pg.K_SPACE, SC_SPACE)
            )
            water_left_down = physical_down(keys, scancodes_down, pg.K_LEFT, SC_LEFT)
            water_right_down = physical_down(keys, scancodes_down, pg.K_RIGHT, SC_RIGHT)
            water_jump_down = physical_down(keys, scancodes_down, pg.K_UP, SC_UP)

            if role == "controller" and now >= next_send and net_ok.is_set():
                next_send += send_dt
                try:
                    fire = {"left": fire_left_down, "right": fire_right_down, "jump": fire_jump_down}
                    water = {"left": water_left_down, "right": water_right_down, "jump": water_jump_down}
                    send_msg(sock, {"type": "input2", "fire": fire, "water": water})
                except Exception:
                    net_ok.clear()

            # draw world frame
            frame_world.blit(static_world, (0, 0))
            draw_decorations(frame_world, level, t_anim)
            for r in level.get("solids", []):
                draw_solid_block(frame_world, r)

            hz = level.get("hazards", {})
            for r in hz.get("lava", []):
                draw_wavy_surface(frame_world, pg.Rect(*r), t_anim, (255, 120, 60))
            for r in hz.get("water", []):
                draw_wavy_surface(frame_world, pg.Rect(*r), t_anim, (120, 220, 255))
            for r in hz.get("acid", []):
                draw_wavy_surface(frame_world, pg.Rect(*r), t_anim, (170, 255, 190))
            for r in hz.get("spikes", []):
                draw_spikes(frame_world, pg.Rect(*r))

            theme_name = str(level.get("theme", "cave"))
            for p in platforms.values():
                draw_platform(frame_world, p, theme_name)
            for h in moving_hazards.values():
                draw_moving_hazard(frame_world, h, t_anim)
            for d in doors.values():
                draw_door(frame_world, d, t_anim)
            for d in diamonds.values():
                draw_diamond(frame_world, d, t_anim)

            for who, p in players_render.items():
                pr = pg.Rect(int(p["x"]), int(p["y"]), int(p["w"]), int(p["h"]))
                on_ground = bool(p.get("on_ground", False))
                vx = float(p.get("vx", 0.0))
                vy = float(p.get("vy", 0.0))

                state = "idle"
                if not on_ground:
                    state = "jump" if vy < 0 else "fall"
                else:
                    state = "run" if abs(vx) > 10 else "idle"

                img = render_character(who, (pr.w, pr.h), t_anim, state)
                frame_world.blit(img, pr.topleft)

            if debug:
                for r in level.get("solids", []):
                    rr = pg.Rect(int(r[0]), int(r[1]), int(r[2]), int(r[3]))
                    pg.draw.rect(frame_world, (60, 255, 120), rr, width=2)

            # fit to screen
            scale, off_x, off_y = fit_to_screen(world_w, world_h)
            view_w = int(world_w * scale)
            view_h = int(world_h * scale)
            scaled = pg.transform.smoothscale(frame_world, (view_w, view_h))

            screen.fill((6, 4, 8))   # deep cave black for letterbox
            screen.blit(scaled, (off_x, off_y))

            # HUD
            hud = pg.Surface((SCREEN_W, 78), pg.SRCALPHA)
            pg.draw.rect(hud, (0, 0, 0, 165), (0, 0, SCREEN_W, 78))
            # Fire accent bar (left half) + Water accent bar (right half)
            pg.draw.line(hud, (255, 110, 25, 200), (0, 77), (SCREEN_W // 2, 77), 2)
            pg.draw.line(hud, (55, 185, 255, 200), (SCREEN_W // 2, 77), (SCREEN_W, 77), 2)
            draw_hud_button(hud, hud_menu_rect, "M Menu", font_small, (20, 24, 30, 210), (255, 255, 255, 50))
            draw_hud_button(hud, hud_reset_rect, "R Reset", font_small, (32, 22, 20, 210), (255, 130, 80, 90))
            draw_hud_button(hud, hud_debug_rect, "F1 Debug", font_small, (20, 28, 38, 210), (80, 210, 255, 90))
            hud.blit(font.render("Fire: A/D + W/Space  |  Water: ←/→ + ↑", True, COL_SUB), (12, 32))
            hud.blit(font.render(f"level={level.get('name','')}  time={format_time(elapsed_time)}  deaths={total_deaths}", True, COL_DIM), (12, 54))
            screen.blit(hud, (0, 0))

            if won:
                big = pg.font.SysFont("arial", 46, bold=True)
                # WIN screen: warm golden glow with dark shadow
                txt = big.render("YOU WIN!", True, (255, 220, 80))
                shadow = big.render("YOU WIN!", True, (120, 40, 5))
                glow_win = pg.Surface((txt.get_width() + 60, txt.get_height() + 40), pg.SRCALPHA)
                pg.draw.ellipse(glow_win, (255, 180, 40, 80), glow_win.get_rect())
                wx = SCREEN_W // 2 - txt.get_width() // 2
                screen.blit(glow_win, (wx - 30, 72))
                screen.blit(shadow, (wx + 3, 92))
                screen.blit(txt, (wx, 90))
                if role == "controller":
                    hint = font.render(f"Time {format_time(elapsed_time)}  •  Deaths {total_deaths}  •  Press Enter for Level Menu", True, (220, 200, 255))
                    screen.blit(hint, (SCREEN_W // 2 - hint.get_width() // 2, 150))

            pg.display.flip()
            continue

    try:
        sock.close()
    except Exception:
        pass
    pg.quit()


if __name__ == "__main__":
    main()

from __future__ import annotations

import json
import logging
import math
import socket
import struct
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Tuple, Optional


HOST = "0.0.0.0"
PORT = 5555

HZ_GAME = 60
HZ_STATE = 20
SOCKET_TIMEOUT = 5.0
MAX_CLIENTS = 8

GRAVITY = 2200.0
MOVE_SPEED = 420.0
JUMP_VEL = 850.0

COYOTE_TIME = 0.08
JUMP_BUFFER = 0.10
RESPAWN_I_FRAMES = 0.6

MAX_CATCHUP_STEPS = 6


# =========================
# Logging
# =========================
log = logging.getLogger("server")
log.setLevel(logging.INFO)
fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

ch = logging.StreamHandler()
ch.setFormatter(fmt)
log.addHandler(ch)

fh = logging.FileHandler("server.log", encoding="utf-8")
fh.setFormatter(fmt)
log.addHandler(fh)


# =========================
# Protocol (length-prefixed JSON)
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
# Geometry
# =========================
@dataclass
class Rect:
    x: float
    y: float
    w: float
    h: float

    def left(self) -> float: return self.x
    def right(self) -> float: return self.x + self.w
    def top(self) -> float: return self.y
    def bottom(self) -> float: return self.y + self.h

    def colliderect(self, other: "Rect") -> bool:
        return (
            self.left() < other.right()
            and self.right() > other.left()
            and self.top() < other.bottom()
            and self.bottom() > other.top()
        )


@dataclass
class SolidRef:
    rect: Rect
    dx: float = 0.0
    dy: float = 0.0
    moving: bool = False


# =========================
# Level loading (robust path)
# =========================
def find_project_root() -> Path:
    here = Path(__file__).resolve()
    for p in [here.parent] + list(here.parents):
        if (p / "assets" / "levels").exists():
            return p
    return here.parents[1]


ROOT = find_project_root()
LEVEL_DIR = ROOT / "assets" / "levels"


DEFAULT_LEVEL: dict = {
    "name": "DEFAULT_LEVEL",
    "world_w": 1700,
    "world_h": 950,
    "solids": [
        [0, 910, 1700, 40], [0, 0, 40, 950], [1660, 0, 40, 950], [0, 0, 1700, 40],
        [120, 780, 520, 28], [720, 740, 420, 28], [1180, 700, 360, 28],
        [220, 610, 420, 28], [720, 570, 380, 28], [1220, 540, 320, 28],
        [160, 440, 520, 28], [760, 410, 420, 28], [1280, 380, 300, 28],
        [120, 260, 520, 28], [760, 240, 420, 28], [1280, 220, 300, 28],
        [640, 780, 28, 140], [1140, 740, 28, 170], [680, 440, 28, 180], [1200, 410, 28, 210],
    ],
    "hazards": {
        "lava": [[520, 882, 180, 28], [1260, 672, 160, 28]],
        "water": [[760, 882, 180, 28], [300, 582, 170, 28]],
        "acid": [[1040, 882, 140, 28]],
        "spikes": [[980, 712, 80, 18]],
    },
    "moving_hazards": [],
    "platforms": [],
    "diamonds": [],
    "objects": [
        {"type": "spawn", "who": "fire", "x": 90, "y": 850},
        {"type": "spawn", "who": "water", "x": 150, "y": 850},
        {"type": "door", "id": "DF", "who": "fire", "x": 80, "y": 820, "w": 46, "h": 90},
        {"type": "door", "id": "DW", "who": "water", "x": 1570, "y": 820, "w": 46, "h": 90}
    ],
}


def normalize_level(level: dict) -> dict:
    level = dict(level)
    level.setdefault("hazards", {})
    hz = level["hazards"]
    hz.setdefault("lava", [])
    hz.setdefault("water", [])
    hz.setdefault("acid", [])
    hz.setdefault("spikes", [])
    level.setdefault("moving_hazards", [])
    level.setdefault("platforms", [])
    level.setdefault("diamonds", [])
    level.setdefault("objects", [])
    level.setdefault("decorations", [])
    level.setdefault("world_w", 1700)
    level.setdefault("world_h", 950)
    level.setdefault("theme", "cave")
    return level


def load_level(path: Path) -> dict:
    log.info("Project root=%s", ROOT)
    log.info("Loading level from: %s (exists=%s)", path, path.exists())
    try:
        with path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        assert "solids" in data and "objects" in data, "level missing required fields (solids/objects)"
        data = normalize_level(data)
        log.info("LOADED LEVEL name=%s solids=%d objects=%d", data.get("name"), len(data["solids"]), len(data["objects"]))
        return data
    except Exception as e:
        log.warning("Failed to load level: %s. Using DEFAULT_LEVEL.", e)
        return normalize_level(DEFAULT_LEVEL)


def level_snapshot(level: dict) -> dict:
    return {
        "name": level.get("name", "level"),
        "world_w": level.get("world_w", 1700),
        "world_h": level.get("world_h", 950),
        "solids": level.get("solids", []),
        "hazards": level.get("hazards", {}),
        "moving_hazards": level.get("moving_hazards", []),
        "platforms": level.get("platforms", []),
        "diamonds": level.get("diamonds", []),
        "objects": level.get("objects", []),
        "decorations": level.get("decorations", []),
        "theme": level.get("theme", "cave"),
    }


def build_level_index() -> List[dict]:
    levels: List[dict] = []
    if not LEVEL_DIR.exists():
        return levels

    for fp in sorted(LEVEL_DIR.glob("*.json")):
        display_name = fp.stem
        try:
            with fp.open("r", encoding="utf-8") as f:
                data = json.load(f)
            display_name = str(data.get("name", fp.stem))
        except Exception:
            pass
        levels.append({"id": fp.stem, "file": fp.name, "name": display_name})
    return levels


# =========================
# Game state
# =========================
@dataclass
class InputState:
    left: bool = False
    right: bool = False
    jump: bool = False  # held (edge handled server-side)


@dataclass
class Player:
    who: str
    x: float
    y: float
    w: float = 40
    h: float = 60
    vx: float = 0.0
    vy: float = 0.0
    on_ground: bool = False
    coyote: float = 0.0
    jump_buf: float = 0.0
    prev_jump: bool = False
    deaths: int = 0
    i_frames: float = 0.0
    ground_dx: float = 0.0
    ground_dy: float = 0.0

    def rect(self) -> Rect:
        return Rect(self.x, self.y, self.w, self.h)


@dataclass
class Door:
    id: str
    who: str
    rect: Rect
    open: bool = False


@dataclass
class Diamond:
    id: str
    who: str
    rect: Rect
    collected: bool = False


@dataclass
class MovingPlatform:
    id: str
    kind: str  # "moving" | "swing"
    w: float
    h: float

    # moving params
    x0: float = 0.0
    y0: float = 0.0
    axis: str = "x"
    rng: float = 0.0
    speed: float = 1.0
    phase: float = 0.0

    # swing params
    pivot_x: float = 0.0
    pivot_y: float = 0.0
    length: float = 0.0
    angle_deg: float = 0.0

    rect: Rect = field(default_factory=lambda: Rect(0.0, 0.0, 0.0, 0.0), init=False)
    prev_rect: Rect = field(default_factory=lambda: Rect(0.0, 0.0, 0.0, 0.0), init=False)

    def update(self, t: float) -> None:
        self.prev_rect = Rect(self.rect.x, self.rect.y, self.rect.w, self.rect.h)

        if self.kind == "moving":
            s = math.sin(t * self.speed + self.phase) * self.rng
            x = self.x0 + (s if self.axis == "x" else 0.0)
            y = self.y0 + (s if self.axis == "y" else 0.0)
            self.rect = Rect(x, y, self.w, self.h)

        elif self.kind == "swing":
            a = math.radians(self.angle_deg) * math.sin(t * self.speed + self.phase)
            end_x = self.pivot_x + math.sin(a) * self.length
            end_y = self.pivot_y + math.cos(a) * self.length
            self.rect = Rect(end_x - self.w / 2, end_y - self.h / 2, self.w, self.h)

    def delta(self) -> Tuple[float, float]:
        return (self.rect.x - self.prev_rect.x, self.rect.y - self.prev_rect.y)


@dataclass
class MovingHazard:
    id: str
    htype: str
    w: float
    h: float
    x0: float
    y0: float
    axis: str
    rng: float
    speed: float
    phase: float

    rect: Rect = field(default_factory=lambda: Rect(0.0, 0.0, 0.0, 0.0), init=False)

    def update(self, t: float) -> None:
        s = math.sin(t * self.speed + self.phase) * self.rng
        x = self.x0 + (s if self.axis == "x" else 0.0)
        y = self.y0 + (s if self.axis == "y" else 0.0)
        self.rect = Rect(x, y, self.w, self.h)


class Game:
    def __init__(self, level: dict, level_id: Optional[str] = None):
        self.level = level_snapshot(level)
        self.level_id = level_id or str(self.level.get("name", "level"))

        self.world_w = int(self.level.get("world_w", 1700))
        self.world_h = int(self.level.get("world_h", 950))

        self.solids_static = [Rect(*r) for r in self.level.get("solids", [])]

        hz = self.level.get("hazards", {})
        self.hazards_static: Dict[str, List[Rect]] = {k: [Rect(*r) for r in v] for k, v in hz.items()}

        # Objects: spawns/doors
        self.spawns: Dict[str, Tuple[float, float]] = {}
        self.doors: Dict[str, Door] = {}

        for o in self.level.get("objects", []):
            if o.get("type") == "spawn":
                self.spawns[str(o["who"])] = (float(o["x"]), float(o["y"]))
            elif o.get("type") == "door":
                r = Rect(float(o["x"]), float(o["y"]), float(o["w"]), float(o["h"]))
                self.doors[str(o["id"])] = Door(str(o["id"]), str(o["who"]), r, open=False)

        # Diamonds
        self.diamonds: Dict[str, Diamond] = {}
        for d in self.level.get("diamonds", []):
            r = Rect(float(d["x"]), float(d["y"]), float(d["w"]), float(d["h"]))
            self.diamonds[str(d["id"])] = Diamond(str(d["id"]), str(d["who"]), r, collected=False)

        # Platforms
        self.platforms: List[MovingPlatform] = []
        for p in self.level.get("platforms", []):
            kind = str(p.get("kind", "moving"))
            pid = str(p.get("id", f"P{len(self.platforms)+1}"))
            w = float(p.get("w", 120))
            h = float(p.get("h", 20))

            if kind == "moving":
                mp = MovingPlatform(
                    id=pid, kind="moving", w=w, h=h,
                    x0=float(p.get("x", 0)), y0=float(p.get("y", 0)),
                    axis=str(p.get("axis", "x")),
                    rng=float(p.get("range", 100)),
                    speed=float(p.get("speed", 1.2)),
                    phase=float(p.get("phase", 0.0)),
                )
                mp.rect = Rect(mp.x0, mp.y0, mp.w, mp.h)
                mp.prev_rect = Rect(mp.x0, mp.y0, mp.w, mp.h)
                self.platforms.append(mp)

            elif kind == "swing":
                mp = MovingPlatform(
                    id=pid, kind="swing", w=w, h=h,
                    pivot_x=float(p.get("pivot_x", 0)),
                    pivot_y=float(p.get("pivot_y", 0)),
                    length=float(p.get("length", 160)),
                    angle_deg=float(p.get("angle", 35)),
                    speed=float(p.get("speed", 1.2)),
                    phase=float(p.get("phase", 0.0)),
                )
                start_x = mp.pivot_x
                start_y = mp.pivot_y + mp.length
                mp.rect = Rect(start_x - mp.w / 2, start_y - mp.h / 2, mp.w, mp.h)
                mp.prev_rect = Rect(mp.rect.x, mp.rect.y, mp.rect.w, mp.rect.h)
                self.platforms.append(mp)

        # Moving hazards
        self.moving_hazards: List[MovingHazard] = []
        for h in self.level.get("moving_hazards", []):
            hid = str(h.get("id", f"H{len(self.moving_hazards)+1}"))
            mh = MovingHazard(
                id=hid,
                htype=str(h.get("type", "spike")),
                w=float(h.get("w", 80)),
                h=float(h.get("h", 20)),
                x0=float(h.get("x", 0)),
                y0=float(h.get("y", 0)),
                axis=str(h.get("axis", "x")),
                rng=float(h.get("range", 140)),
                speed=float(h.get("speed", 1.8)),
                phase=float(h.get("phase", 0.0)),
            )
            mh.update(0.0)
            self.moving_hazards.append(mh)

        assert self.spawns.get("fire") and self.spawns.get("water"), "Need both spawns"

        fx, fy = self.spawns["fire"]
        wx, wy = self.spawns["water"]
        self.players: Dict[str, Player] = {
            "fire": Player("fire", fx, fy),
            "water": Player("water", wx, wy),
        }

        self.sim_t = 0.0
        self.tick = 0
        self.won = False
        self._events: List[dict] = [{"type": "level_start", "name": self.level_id}]

    def pop_events(self) -> List[dict]:
        ev, self._events = self._events, []
        return ev

    def respawn(self, who: str) -> None:
        p = self.players[who]
        sx, sy = self.spawns[who]
        p.x, p.y = sx, sy
        p.vx = p.vy = 0.0
        p.on_ground = False
        p.coyote = 0.0
        p.jump_buf = 0.0
        p.prev_jump = False
        p.deaths += 1
        p.i_frames = RESPAWN_I_FRAMES
        self._events.append({"type": "respawn", "who": who})

    def _update_dynamics(self, dt: float) -> None:
        self.sim_t += dt
        for pl in self.platforms:
            pl.update(self.sim_t)
        for mh in self.moving_hazards:
            mh.update(self.sim_t)

    def _solids_all(self) -> List[SolidRef]:
        solids: List[SolidRef] = [SolidRef(r, 0.0, 0.0, False) for r in self.solids_static]
        for pl in self.platforms:
            dx, dy = pl.delta()
            solids.append(SolidRef(pl.rect, dx, dy, True))
        return solids

    def _is_deadly(self, who: str, r: Rect) -> bool:
        p = self.players[who]
        if p.i_frames > 0.0:
            return False

        hz = self.hazards_static
        if any(r.colliderect(h) for h in hz.get("acid", [])):
            return True
        if any(r.colliderect(h) for h in hz.get("spikes", [])):
            return True
        if who == "fire" and any(r.colliderect(h) for h in hz.get("water", [])):
            return True
        if who == "water" and any(r.colliderect(h) for h in hz.get("lava", [])):
            return True

        if any(r.colliderect(mh.rect) for mh in self.moving_hazards):
            return True

        return False

    def _decoration_rect(self, d: dict) -> Optional[Rect]:
        dtype = str(d.get("type", ""))
        if dtype in ("waterfall", "lavafall", "tunnel"):
            return Rect(float(d.get("x", 0)), float(d.get("y", 0)), float(d.get("w", 0)), float(d.get("h", 0)))
        if dtype == "rune_gate":
            radius = float(d.get("r", 44))
            x = float(d.get("x", 0)) - radius
            y = float(d.get("y", 0)) - radius
            return Rect(x, y, radius * 2, radius * 2)
        return None

    def _apply_decoration_effects(self, who: str, p: Player, dt: float) -> bool:
        r = p.rect()
        for d in self.level.get("decorations", []):
            dr = self._decoration_rect(d)
            if dr is None or not r.colliderect(dr):
                continue

            dtype = str(d.get("type", ""))
            if dtype == "waterfall":
                lift = float(d.get("lift", 620 if who == "water" else 460))
                p.vy = min(p.vy, -lift)
                center_pull = float(d.get("center_pull", 90))
                dc = (dr.x + dr.w / 2) - (p.x + p.w / 2)
                p.vx += max(-center_pull, min(center_pull, dc * 2.5)) * dt
                p.on_ground = False

            elif dtype == "lavafall":
                if who == "water":
                    return True
                lift = float(d.get("lift", 760))
                p.vy = min(p.vy, -lift)
                p.on_ground = False

            elif dtype == "tunnel":
                default_push = 760 if dr.x < self.world_w / 2 else -760
                push_x = float(d.get("push_x", default_push))
                push_y = float(d.get("push_y", -120))
                p.vx = push_x
                p.vy = min(p.vy, push_y) if push_y < 0 else max(p.vy, push_y)
                p.x += push_x * dt * 0.35
                p.y += push_y * dt * 0.20
                p.on_ground = False

            elif dtype == "rune_gate":
                boost = float(d.get("boost", 980))
                p.vy = min(p.vy, -boost)
                p.on_ground = False

        return False

    def _resolve_collisions(self, p: Player, dt: float) -> None:
        solids = self._solids_all()
        r = p.rect()
        p.ground_dx = 0.0
        p.ground_dy = 0.0

        # X
        r_x = Rect(r.x + p.vx * dt, r.y, r.w, r.h)
        for s in solids:
            if r_x.colliderect(s.rect):
                if p.vx > 0:
                    r_x.x = s.rect.left() - r_x.w
                elif p.vx < 0:
                    r_x.x = s.rect.right()
                p.vx = 0.0
        r = r_x

        # Y
        p.on_ground = False
        r_y = Rect(r.x, r.y + p.vy * dt, r.w, r.h)
        for s in solids:
            if r_y.colliderect(s.rect):
                if p.vy > 0:
                    r_y.y = s.rect.top() - r_y.h
                    p.on_ground = True
                    if s.moving:
                        p.ground_dx = s.dx
                        p.ground_dy = s.dy
                elif p.vy < 0:
                    r_y.y = s.rect.bottom()
                p.vy = 0.0

        p.x, p.y = r_y.x, r_y.y

        # carry by moving platform
        if p.on_ground and (abs(p.ground_dx) > 1e-6 or abs(p.ground_dy) > 1e-6):
            p.x += p.ground_dx
            p.y += p.ground_dy

    def step(self, dt: float, inputs: Dict[str, InputState]) -> None:
        if self.won:
            return

        self.tick += 1
        self._update_dynamics(dt)

        for who in ("fire", "water"):
            p = self.players[who]
            inp = inputs.get(who, InputState())

            p.i_frames = max(0.0, p.i_frames - dt)
            p.jump_buf = max(0.0, p.jump_buf - dt)

            jump_pressed = inp.jump and (not p.prev_jump)
            p.prev_jump = inp.jump
            if jump_pressed:
                p.jump_buf = JUMP_BUFFER

            move = (-1.0 if inp.left else 0.0) + (1.0 if inp.right else 0.0)
            p.vx = move * MOVE_SPEED

            p.vy += GRAVITY * dt

            if p.on_ground:
                p.coyote = COYOTE_TIME
            else:
                p.coyote = max(0.0, p.coyote - dt)

            can_jump = p.on_ground or (p.coyote > 0.0)
            if p.jump_buf > 0.0 and can_jump:
                p.vy = -JUMP_VEL
                p.jump_buf = 0.0
                p.coyote = 0.0

            self._resolve_collisions(p, dt)

            decoration_killed = self._apply_decoration_effects(who, p, dt)
            if decoration_killed or self._is_deadly(who, p.rect()):
                self.respawn(who)

        # collect diamonds
        for d in self.diamonds.values():
            if d.collected:
                continue
            if self.players[d.who].rect().colliderect(d.rect):
                d.collected = True
                self._events.append({"type": "diamond", "id": d.id, "who": d.who})

        # doors open when each collected all their diamonds
        fire_done = all(di.collected for di in self.diamonds.values() if di.who == "fire")
        water_done = all(di.collected for di in self.diamonds.values() if di.who == "water")

        for door in self.doors.values():
            before = door.open
            door.open = fire_done if door.who == "fire" else water_done
            if door.open and not before:
                self._events.append({"type": "door_open", "id": door.id, "who": door.who})

        # win condition (both in their doors)
        df = next((d for d in self.doors.values() if d.who == "fire"), None)
        dw = next((d for d in self.doors.values() if d.who == "water"), None)
        if df and dw and df.open and dw.open:
            if self.players["fire"].rect().colliderect(df.rect) and self.players["water"].rect().colliderect(dw.rect):
                self.won = True
                self._events.append({"type": "win"})

    def state_dict(self) -> dict:
        return {
            "type": "state",
            "tick": self.tick,
            "won": self.won,
            "elapsed_time": self.sim_t,
            "level_id": self.level_id,
            "level": self.level,

            "players": {
                who: {
                    "x": p.x, "y": p.y, "w": p.w, "h": p.h,
                    "vx": p.vx, "vy": p.vy,
                    "on_ground": p.on_ground,
                    "deaths": p.deaths,
                    "i_frames": p.i_frames,
                }
                for who, p in self.players.items()
            },
            "doors": {
                did: {
                    "x": d.rect.x, "y": d.rect.y, "w": d.rect.w, "h": d.rect.h,
                    "who": d.who, "open": d.open
                }
                for did, d in self.doors.items()
            },
            "diamonds": {
                did: {
                    "x": d.rect.x, "y": d.rect.y, "w": d.rect.w, "h": d.rect.h,
                    "who": d.who, "collected": d.collected
                }
                for did, d in self.diamonds.items()
            },
            "platforms": {
                pl.id: {
                    "id": pl.id, "kind": pl.kind,
                    "x": pl.rect.x, "y": pl.rect.y, "w": pl.rect.w, "h": pl.rect.h,
                    "pivot_x": pl.pivot_x, "pivot_y": pl.pivot_y
                }
                for pl in self.platforms
            },
            "moving_hazards": {
                mh.id: {
                    "id": mh.id, "type": mh.htype,
                    "x": mh.rect.x, "y": mh.rect.y, "w": mh.rect.w, "h": mh.rect.h
                }
                for mh in self.moving_hazards
            },
            "events": self.pop_events(),
        }


# =========================
# Networking server
# =========================
class ClientConn:
    def __init__(self, sock: socket.socket, addr: Tuple[str, int]):
        self.sock = sock
        self.addr = addr
        self.role: str = "spectator"
        self.name: str = "anon"
        self.alive: bool = True


def run_server() -> None:
    levels_index = build_level_index()
    assert levels_index, f"No level json files found in {LEVEL_DIR}"

    level_map = {lv["id"]: (LEVEL_DIR / lv["file"]) for lv in levels_index}

    start_level_id = "level1" if "level1" in level_map else levels_index[0]["id"]
    level = load_level(level_map[start_level_id])

    game_lock = threading.Lock()
    game = Game(level, level_id=start_level_id)
    current_level_id = start_level_id

    controller_present = threading.Event()
    inputs: Dict[str, InputState] = {"fire": InputState(), "water": InputState()}
    inputs_lock = threading.Lock()

    clients: List[ClientConn] = []
    clients_lock = threading.Lock()
    stop = threading.Event()

    def client_recv_loop(c: ClientConn) -> None:
        nonlocal game, current_level_id
        try:
            c.sock.settimeout(SOCKET_TIMEOUT)
            c.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

            hello = recv_msg(c.sock)
            assert hello.get("type") == "hello", "expected hello"
            c.name = str(hello.get("name", "anon"))[:32]

            with clients_lock:
                if not controller_present.is_set():
                    c.role = "controller"
                    controller_present.set()
                else:
                    c.role = "spectator"
                clients.append(c)

            send_msg(c.sock, {
                "type": "welcome",
                "role": c.role,
                "server_hz": {"game": HZ_GAME, "state": HZ_STATE},
                "level_id": game.level_id,
                "current_level": current_level_id,
                "levels": levels_index
            })

            log.info("Client connected: %s:%d name=%s role=%s", c.addr[0], c.addr[1], c.name, c.role)

            while not stop.is_set():
                try:
                    msg = recv_msg(c.sock)
                except socket.timeout:
                    # Menus can be idle for a while; don't drop healthy clients just
                    # because they are not sending gameplay input yet.
                    continue
                mtype = msg.get("type")

                if mtype == "input2" and c.role == "controller":
                    f = msg.get("fire", {})
                    w = msg.get("water", {})
                    with inputs_lock:
                        inputs["fire"] = InputState(
                            left=bool(f.get("left", False)),
                            right=bool(f.get("right", False)),
                            jump=bool(f.get("jump", False)),
                        )
                        inputs["water"] = InputState(
                            left=bool(w.get("left", False)),
                            right=bool(w.get("right", False)),
                            jump=bool(w.get("jump", False)),
                        )

                elif mtype == "select_level" and c.role == "controller":
                    req_id = str(msg.get("id", ""))
                    if req_id in level_map:
                        new_level = load_level(level_map[req_id])
                        with game_lock:
                            game = Game(new_level, level_id=req_id)
                            current_level_id = req_id
                        with inputs_lock:
                            inputs["fire"] = InputState()
                            inputs["water"] = InputState()
                        send_msg(c.sock, {"type": "level_loaded", "id": req_id})
                    else:
                        send_msg(c.sock, {"type": "error", "message": "unknown_level"})

                elif mtype == "reset_level" and c.role == "controller":
                    with game_lock:
                        new_level = load_level(level_map[current_level_id])
                        game = Game(new_level, level_id=current_level_id)
                    with inputs_lock:
                        inputs["fire"] = InputState()
                        inputs["water"] = InputState()
                    send_msg(c.sock, {"type": "level_loaded", "id": current_level_id})

                elif mtype == "ping":
                    send_msg(c.sock, {"type": "pong", "t": msg.get("t", 0)})

        except Exception as e:
            log.info("Client disconnected (%s:%d): %s", c.addr[0], c.addr[1], e)
        finally:
            c.alive = False
            try:
                c.sock.close()
            except Exception:
                pass
            with clients_lock:
                if c in clients:
                    clients.remove(c)

            if c.role == "controller":
                controller_present.clear()
                with inputs_lock:
                    inputs["fire"] = InputState()
                    inputs["water"] = InputState()

    def accept_loop(server_sock: socket.socket) -> None:
        server_sock.settimeout(1.0)
        while not stop.is_set():
            try:
                cs, addr = server_sock.accept()
                with clients_lock:
                    if len(clients) >= MAX_CLIENTS:
                        try:
                            send_msg(cs, {"type": "error", "message": "server_full"})
                        finally:
                            cs.close()
                        continue
                cs.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                c = ClientConn(cs, addr)
                threading.Thread(target=client_recv_loop, args=(c,), daemon=True).start()
            except socket.timeout:
                continue
            except OSError:
                break

    ss = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    ss.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    ss.bind((HOST, PORT))
    ss.listen()
    log.info("Server listening on %s:%d", HOST, PORT)

    threading.Thread(target=accept_loop, args=(ss,), daemon=True).start()

    dt_game = 1.0 / HZ_GAME
    dt_state = 1.0 / HZ_STATE
    next_game = time.perf_counter()
    next_state = time.perf_counter()

    try:
        while True:
            now = time.perf_counter()

            steps = 0
            while now >= next_game and steps < MAX_CATCHUP_STEPS:
                next_game += dt_game

                with inputs_lock:
                    inps = dict(inputs)

                with game_lock:
                    game.step(dt_game, inps)

                steps += 1

            if now >= next_state:
                while now >= next_state:
                    next_state += dt_state

                with game_lock:
                    state = game.state_dict()

                with clients_lock:
                    for c in list(clients):
                        if not c.alive:
                            continue
                        try:
                            send_msg(c.sock, state)
                        except OSError:
                            c.alive = False

            time.sleep(0.001)

    except KeyboardInterrupt:
        log.info("Shutting down...")
    finally:
        stop.set()
        try:
            ss.close()
        except Exception:
            pass


if __name__ == "__main__":
    run_server()

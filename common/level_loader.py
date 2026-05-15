# common/level_loader.py
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[1]
LEVELS_DIR = PROJECT_ROOT / "assets" / "levels"


@dataclass(frozen=True)
class LevelInfo:
    level_id: str
    name: str
    path: Path


def list_levels() -> List[LevelInfo]:
    LEVELS_DIR.mkdir(parents=True, exist_ok=True)
    out: List[LevelInfo] = []

    for p in sorted(LEVELS_DIR.glob("*.json")):
        name = p.stem
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("name"):
                name = str(data["name"])
        except Exception:
            pass

        out.append(LevelInfo(level_id=p.stem, name=name, path=p))

    return out


def load_level(level_id: str) -> Dict[str, Any]:
    path = LEVELS_DIR / f"{level_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"Level not found: {path}")

    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Level JSON must be an object/dict")

    data.setdefault("name", level_id)
    data.setdefault("world", {"width": 1000, "height": 600})
    data.setdefault("platforms", [])
    data.setdefault("hazards", [])
    data.setdefault("doors", {})
    data.setdefault("spawns", {"p1": [130, 420], "p2": [200, 420]})
    data.setdefault("background", None)

    return data
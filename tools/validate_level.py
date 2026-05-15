import json
import sys
from dataclasses import dataclass
from typing import List, Tuple, Dict, Any

@dataclass(frozen=True)
class R:
    x: float; y: float; w: float; h: float
    def left(self): return self.x
    def right(self): return self.x + self.w
    def top(self): return self.y
    def bottom(self): return self.y + self.h
    def coll(self, o:"R") -> bool:
        return self.left() < o.right() and self.right() > o.left() and self.top() < o.bottom() and self.bottom() > o.top()

def load(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)

def rects_from_solids(solids) -> List[Tuple[str, R]]:
    out=[]
    for i,(x,y,w,h) in enumerate(solids):
        out.append((f"solid#{i}", R(x,y,w,h)))
    return out

def rects_from_list(key: str, lst) -> List[Tuple[str,R]]:
    out=[]
    for i,(x,y,w,h) in enumerate(lst):
        out.append((f"{key}#{i}", R(x,y,w,h)))
    return out

def rects_from_diamonds(ds) -> List[Tuple[str,R]]:
    out=[]
    for d in ds:
        out.append((f"diamond:{d.get('id','?')}", R(d["x"], d["y"], d["w"], d["h"])))
    return out

def rects_from_doors(objs) -> List[Tuple[str,R]]:
    out=[]
    for o in objs:
        if o.get("type") == "door":
            out.append((f"door:{o.get('id','?')}", R(o["x"], o["y"], o["w"], o["h"])))
    return out

def rects_from_spawns(objs) -> List[Tuple[str,R]]:
    out=[]
    for o in objs:
        if o.get("type") == "spawn":
            who = o.get("who", "?")
            # Player hitbox in server_main.Player defaults to 40x60.
            out.append((f"spawn:{who}", R(o["x"], o["y"], 40, 60)))
    return out

def rects_from_platforms(plats) -> List[Tuple[str,R]]:
    out=[]
    for p in plats:
        pid = p.get("id","?")
        # רק “מיקום התחלתי” כדי למצוא חפיפות בסיסיות
        if p.get("kind") == "moving":
            out.append((f"plat:{pid}", R(p["x"], p["y"], p["w"], p["h"])))
        elif p.get("kind") == "swing":
            # מיקום מקורב (הסוף למטה)
            x = p["pivot_x"] - p["w"]/2
            y = p["pivot_y"] + p["length"] - p["h"]/2
            out.append((f"swing:{pid}", R(x, y, p["w"], p["h"])))
    return out

def rects_from_moving_hazards(hazards) -> List[Tuple[str,R]]:
    out=[]
    for h in hazards:
        hid = h.get("id", "?")
        x = h.get("x", 0)
        y = h.get("y", 0)
        w = h.get("w", 0)
        hh = h.get("h", 0)
        out.append((f"moving_hazard:{hid}", R(x, y, w, hh)))
    return out

def rects_from_effect_decorations(decorations) -> List[Tuple[str,R]]:
    out=[]
    for i, d in enumerate(decorations):
        dtype = d.get("type", "")
        if dtype in ("waterfall", "lavafall", "tunnel"):
            out.append((f"decor:{dtype}#{i}", R(d["x"], d["y"], d["w"], d["h"])))
        elif dtype == "rune_gate":
            r = d.get("r", 44)
            out.append((f"decor:{dtype}#{i}", R(d["x"]-r, d["y"]-r, r*2, r*2)))
    return out

def swept_rects_from_moving(items, prefix: str) -> List[Tuple[str,R]]:
    out=[]
    for item in items:
        if item.get("kind") not in (None, "moving") and prefix == "platform_path":
            continue
        if item.get("kind") == "swing" and prefix == "platform_path":
            continue
        iid = item.get("id", "?")
        x = float(item.get("x", 0))
        y = float(item.get("y", 0))
        w = float(item.get("w", 0))
        h = float(item.get("h", 0))
        rng = abs(float(item.get("range", 0)))
        axis = item.get("axis", "x")
        if axis == "y":
            out.append((f"{prefix}:{iid}", R(x, y-rng, w, h+rng*2)))
        else:
            out.append((f"{prefix}:{iid}", R(x-rng, y, w+rng*2, h)))
    return out

def check_overlaps(A, B, allowed_touch=False) -> List[str]:
    errs=[]
    for an, ar in A:
        for bn, br in B:
            if ar.coll(br):
                errs.append(f"OVERLAP: {an} overlaps {bn}  | A={ar}  B={br}")
    return errs

def validate(path: str) -> List[str]:
    lvl = load(path)

    solids = rects_from_solids(lvl.get("solids", []))

    hz = lvl.get("hazards", {})
    lava   = rects_from_list("lava", hz.get("lava", []))
    water  = rects_from_list("water", hz.get("water", []))
    acid   = rects_from_list("acid", hz.get("acid", []))
    spikes = rects_from_list("spikes", hz.get("spikes", []))

    diamonds = rects_from_diamonds(lvl.get("diamonds", []))
    doors    = rects_from_doors(lvl.get("objects", []))
    spawns   = rects_from_spawns(lvl.get("objects", []))
    plats    = rects_from_platforms(lvl.get("platforms", []))
    moving_h = rects_from_moving_hazards(lvl.get("moving_hazards", []))
    effect_decor = rects_from_effect_decorations(lvl.get("decorations", []))
    moving_h_paths = swept_rects_from_moving(lvl.get("moving_hazards", []), "moving_hazard_path")
    platform_paths = swept_rects_from_moving(lvl.get("platforms", []), "platform_path")
    all_deadly = lava+water+acid+spikes+moving_h
    all_pickups_and_goals = diamonds+doors

    errors=[]
    # דברים שלא אמורים לחפוף לקירות:
    errors += check_overlaps(doors, solids)
    errors += check_overlaps(diamonds, solids)
    errors += check_overlaps(plats, solids)
    errors += check_overlaps(moving_h, solids)

    # מלכודות בתוך קיר זה גם בעייתי:
    errors += check_overlaps(lava, solids)
    errors += check_overlaps(water, solids)
    errors += check_overlaps(acid, solids)
    errors += check_overlaps(spikes, solids)

    # דלת/יהלום על מלכודת:
    errors += check_overlaps(doors, all_deadly)
    errors += check_overlaps(diamonds, all_deadly)

    # מיקומי התחלה חייבים להיות פנויים ממכשולים, דלתות ויהלומים:
    errors += check_overlaps(spawns, all_deadly)
    errors += check_overlaps(spawns, doors+diamonds)
    errors += check_overlaps(spawns, effect_decor)
    errors += check_overlaps(effect_decor, solids)
    errors += check_overlaps(effect_decor, all_deadly)

    # מכשולים לא אמורים להתחיל אחד על השני:
    errors += check_overlaps(lava, water+acid+spikes+moving_h)
    errors += check_overlaps(water, acid+spikes+moving_h)
    errors += check_overlaps(acid, spikes+moving_h)
    errors += check_overlaps(spikes, moving_h)

    # בדיקה בסיסית למסלול תנועה של מכשולים: שלא יעבור דרך spawn/יהלום/דלת.
    errors += check_overlaps(moving_h_paths, spawns+all_pickups_and_goals)
    errors += check_overlaps(platform_paths, spawns)

    return errors

def main():
    paths = sys.argv[1:] or ["assets/levels/level1.json"]
    total = 0
    for path in paths:
        errors = validate(path)
        total += len(errors)
        print(f"{path}: " + ("OK" if not errors else f"{len(errors)} overlaps found"))
        for e in errors[:200]:
            print(" -", e)

    if total:
        raise SystemExit(1)

if __name__ == "__main__":
    main()

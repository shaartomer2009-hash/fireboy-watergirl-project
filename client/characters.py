import math
import pygame as pg

OUTLINE = (15, 15, 15)

def _col(who: str):
    if who == "fire":
        return (255, 80, 40), (255, 210, 80)   # base, accent
    return (70, 170, 255), (200, 240, 255)

def render_player(who: str, size: tuple[int, int], t: float, state: str) -> pg.Surface:
    """
    who: 'fire' / 'water'
    state: 'idle' / 'run' / 'jump' / 'fall' / 'land'
    t: time in seconds (accumulated)
    """
    w, h = size
    base, accent = _col(who)

    # --- squash & stretch (מרגיש מייד "משחק")
    sx, sy = 1.0, 1.0
    if state == "jump":
        sy = 1.10; sx = 0.95
    elif state == "land":
        sy = 0.90; sx = 1.05

    surf = pg.Surface((w, h), pg.SRCALPHA)

    # --- ריצה: תזוזת רגליים לפי סינוס
    phase = t * (10.0 if state == "run" else 2.0)
    leg_swing = int(math.sin(phase) * (w * 0.08))  # swing in pixels

    # פרופורציות
    head_r = int(min(w, h) * 0.18)
    head_cx = w // 2
    head_cy = int(h * 0.22)

    body = pg.Rect(int(w * 0.28), int(h * 0.32), int(w * 0.44), int(h * 0.38))

    # רגליים (שתי "קפסולות" קטנות)
    leg_w = int(w * 0.14)
    leg_h = int(h * 0.22)
    leg_y = int(h * 0.70)
    leg1 = pg.Rect(int(w * 0.33) + leg_swing, leg_y, leg_w, leg_h)
    leg2 = pg.Rect(int(w * 0.53) - leg_swing, leg_y, leg_w, leg_h)

    # --- ציור עם outline עבה (וקטורי, נקי)
    # Legs outline + fill
    for r in (leg1, leg2):
        pg.draw.rect(surf, OUTLINE, r.inflate(6, 6), border_radius=10)
        pg.draw.rect(surf, base, r, border_radius=10)

    # Body outline + fill
    pg.draw.rect(surf, OUTLINE, body.inflate(8, 8), border_radius=16)
    pg.draw.rect(surf, base, body, border_radius=16)

    # Accent (חזה/סמל קטן)
    emblem = pg.Rect(int(w * 0.40), int(h * 0.42), int(w * 0.20), int(h * 0.16))
    pg.draw.rect(surf, accent, emblem, border_radius=10)

    # Head outline + fill
    pg.draw.circle(surf, OUTLINE, (head_cx, head_cy), head_r + 4)
    pg.draw.circle(surf, base, (head_cx, head_cy), head_r)

    # Eyes
    eye_y = head_cy - int(head_r * 0.15)
    eye_dx = int(head_r * 0.45)
    pg.draw.circle(surf, (245, 245, 245), (head_cx - eye_dx, eye_y), int(head_r * 0.22))
    pg.draw.circle(surf, (245, 245, 245), (head_cx + eye_dx, eye_y), int(head_r * 0.22))
    pg.draw.circle(surf, OUTLINE, (head_cx - eye_dx, eye_y), int(head_r * 0.10))
    pg.draw.circle(surf, OUTLINE, (head_cx + eye_dx, eye_y), int(head_r * 0.10))

    # --- להחיל squash/stretch בלי לשבור את המרכז
    if sx != 1.0 or sy != 1.0:
        new_w = max(1, int(w * sx))
        new_h = max(1, int(h * sy))
        scaled = pg.transform.smoothscale(surf, (new_w, new_h))
        final = pg.Surface((w, h), pg.SRCALPHA)
        final.blit(scaled, ((w - new_w)//2, (h - new_h)//2))
        return final

    return surf
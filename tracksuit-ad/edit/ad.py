"""BASIC ESSENTIALS - tracksuit ad (bordeaux / chocolat / noir).

Shot-for-shot rebuild of the 13.67 s reference reel, re-timed on its measured
motion curves and beats, with the brand's photos, French copy and logo.

    python3 ad.py preview 0.5 3.2 6.0        # stills -> ../export/preview/
    python3 ad.py render                      # full video -> ../export/

Timeline (seconds, from the reference):
  0.00-1.70  A  hero 1, diagonal camera move + giant logo scroll
  1.70-2.45     push left to B
  2.45-4.77  B  hero 2: hold on face, tilt down to the feet, stacked headline rises
  4.77-5.10     push up into the carousel
  5.07-7.37  C  filmstrip of 9 looks, ends on the white card page
  7.27-7.67     caption shrinks under card 1, "3 COLORIS" slides in
  8.40-8.90  D  card 2 slides over card 1, right-hand word ticks to "& COL MONTANT"
  9.50-11.50 E  page scrolls away into a zooming photo wall that lands on the last look
 11.50-12.50    hold on the last look
 12.50-12.87    push to the end card
 12.87-13.67 F  logo end card
"""
from __future__ import annotations

import math
import os
import subprocess
import sys
from functools import lru_cache

import numpy as np
from PIL import Image

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from lib import (H, INK, W, WHITE, Canvas, LogoMask, TextBlock, clamp01, ease_in_out_cubic,
                 ease_out_cubic, photo, prog, rect_cov, smooth_table)

FPS = 30
NFRAMES = 410  # 13.667 s, same as the reference
DT = 1.0 / FPS
F = float(W)
HERE = os.path.dirname(os.path.abspath(__file__))
EXPORT = os.path.join(HERE, "..", "export")
REF_VIDEO = os.environ.get("REF_VIDEO", "")

# ------------------------------------------------------------------ copy (French)
STACK = ["DÉCOUVREZ", "L’ENSEMBLE", "LE PLUS", "ICONIQUE", "DE LA", "SAISON"]
CAPTION = ["COUPE", "OVERSIZE"]
WORD1 = "3 COLORIS"
WORD2 = "& COL MONTANT"

# ------------------------------------------------------------------ photos
A_IMG = "noir-04-monolithe.jpg"
B_IMG = "bordeaux-01-bras-croises.jpg"
CAROUSEL = [  # name, zoom over "cover", focus x, focus y (fractions) - half-body crops
    ("chocolat-06-colonne.jpg", 1.35, 0.60, 0.38),
    ("noir-05-colonnes.jpg", 1.30, 0.50, 0.36),
    ("bordeaux-04-persiennes.jpg", 1.25, 0.50, 0.36),
    ("chocolat-04-escalier.jpg", 1.45, 0.62, 0.47),
    ("noir-06-contre-jour.jpg", 1.30, 0.50, 0.38),
    ("bordeaux-05-fauteuil.jpg", 1.45, 0.45, 0.40),
    ("chocolat-02-spirale-plongee.jpg", 1.30, 0.50, 0.40),
    ("noir-01-dos-sac.jpg", 1.35, 0.50, 0.38),
    ("bordeaux-02-mur-col.jpg", 1.35, 0.50, 0.35),
]
CARD1 = "trio-01-trois-monolithes.jpg"
CARD2 = "chocolat-05-ajustement.jpg"
FINAL = "bordeaux-06-fenetre.jpg"

# 4:5 crops (centre x, centre y, width) as fractions of each photo
CROP45 = {
    "bordeaux-01-bras-croises.jpg": (0.50, 0.45, 1.0),
    "bordeaux-02-mur-col.jpg": (0.50, 0.42, 1.0),
    "bordeaux-03-cocon-gros-plan.jpg": (0.50, 0.45, 1.0),
    "bordeaux-04-persiennes.jpg": (0.50, 0.42, 1.0),
    "bordeaux-05-fauteuil.jpg": (0.50, 0.50, 1.0),
    "bordeaux-06-fenetre.jpg": (0.50, 0.60, 1.0),
    "chocolat-01-face-hijab.jpg": (0.50, 0.42, 1.0),
    "chocolat-02-spirale-plongee.jpg": (0.50, 0.44, 1.0),
    "chocolat-03-recto-verso.jpg": (0.50, 0.45, 1.0),
    "chocolat-04-escalier.jpg": (0.50, 0.55, 1.0),
    "chocolat-05-ajustement.jpg": (0.50, 0.42, 1.0),
    "chocolat-06-colonne.jpg": (0.50, 0.45, 1.0),
    "noir-01-dos-sac.jpg": (0.50, 0.45, 1.0),
    "noir-02-assise-bloc.jpg": (0.50, 0.55, 1.0),
    "noir-03-gros-plan-main-col.jpg": (0.50, 0.45, 1.0),
    "noir-04-monolithe.jpg": (0.50, 0.55, 1.0),
    "noir-05-colonnes.jpg": (0.50, 0.52, 1.0),
    "noir-06-contre-jour.jpg": (0.50, 0.45, 1.0),
    "trio-01-trois-monolithes.jpg": (0.50, 0.55, 1.0),
    "trio-02-trois-ourlets.jpg": (0.50, 0.50, 1.0),
    "trio-03-trois-pas.jpg": (0.50, 0.55, 1.0),
}


def crop45(name):
    im = photo(name)
    cx, cy, wf = CROP45.get(name, (0.5, 0.5, 1.0))
    w = im.width * wf
    h = w * 1.25
    if h > im.height:
        h = im.height
        w = h / 1.25
    u0 = min(max(cx * im.width - w / 2, 0), im.width - w)
    v0 = min(max(cy * im.height - h / 2, 0), im.height - h)
    return (u0 + 0.5, v0 + 0.5, u0 + w - 0.5, v0 + h - 0.5)


def cover(name, zoom=1.0, fx=0.5, fy=0.5, pw=F, ph=float(H)):
    """Source rect so photo covers a pw x ph panel at `zoom`, centred on focus."""
    im = photo(name)
    s = max(pw / im.width, ph / im.height) * zoom
    w, h = pw / s, ph / s
    u0 = min(max(fx * im.width - w / 2, 0), im.width - w)
    v0 = min(max(fy * im.height - h / 2, 0), im.height - h)
    return (u0, v0, u0 + w, v0 + h)


def view_rect(name, z, px, py, dx=0.0, dy=0.0):
    """Screen rect of the whole photo when image point (px,py) sits at screen centre."""
    im = photo(name)
    x0 = W / 2 - px * z + dx
    y0 = H / 2 - py * z + dy
    return (x0, y0, x0 + im.width * z, y0 + im.height * z), (0, 0, im.width, im.height)


# ------------------------------------------------------------------ measured curves
# All normalised to 0..1; sampled from the reference with phase correlation.
PAN_A = smooth_table([(0, 0), (0.068, .013), (0.136, .047), (0.204, .101), (0.272, .171),
                      (0.340, .275), (0.408, .367), (0.476, .464), (0.544, .562), (0.612, .658),
                      (0.680, .770), (0.748, .849), (0.816, .915), (0.884, .964), (0.952, .993),
                      (1.0, 1.0)])
_txt = [0, 1, 4, 18, 28, 54, 70, 88, 128, 150, 199, 226, 254, 313, 344, 409, 443, 477, 548, 584,
        657, 694, 731, 805, 842, 916, 953, 989, 1060, 1094, 1161, 1193, 1224, 1283, 1311, 1363,
        1387, 1410, 1450, 1468, 1498, 1510, 1520, 1534, 1537, 1538]
TEXT_A = smooth_table([(i / (len(_txt) - 1), v / _txt[-1]) for i, v in enumerate(_txt)])
PUSH_AB = smooth_table([(0, 0), (.1, .02), (.2, .07), (.3, .17), (.4, .33), (.5, .52), (.6, .69),
                        (.7, .82), (.8, .91), (.9, .97), (1, 1)])
_tilt = [0, .029, .134, .193, .316, .377, .499, .559, .617, .730, .783, .884, .930, .948, .979,
         .990, 1.0]
TILT_B = smooth_table([(i / (len(_tilt) - 1), v) for i, v in enumerate(_tilt)])
PUSH_BC = smooth_table([(0, 0), (.1, .006), (.2, .052), (.3, .125), (.4, .2), (.5, .346),
                        (.6, .55), (.7, .72), (.8, .86), (.9, .96), (1, 1)])
_car = [(5.07, 0), (5.17, .37), (5.27, .70), (5.37, 1.05), (5.47, 1.43), (5.57, 1.83),
        (5.67, 2.25), (5.77, 2.78), (5.87, 3.25), (5.97, 3.71), (6.07, 4.17), (6.17, 4.64),
        (6.27, 5.18), (6.37, 5.66), (6.47, 6.12), (6.57, 6.56), (6.67, 7.02), (6.77, 7.45),
        (6.87, 7.85), (6.97, 8.22), (7.07, 8.52), (7.17, 8.76), (7.27, 8.92), (7.37, 9.0)]
CAR_T0, CAR_T1 = _car[0][0], _car[-1][0]
CAR = smooth_table([((t - CAR_T0) / (CAR_T1 - CAR_T0), u / 9.0) for t, u in _car])
PAGE2 = smooth_table([(0, 0), (0.111, .12), (0.267, .27), (0.333, .39), (0.40, .55),
                      (0.489, .77), (0.556, .84), (0.711, .95), (0.844, .99), (1, 1)])
_S = [(9.50, 0), (9.533, .052), (9.567, .113), (9.60, .251), (9.633, .326), (9.667, .477),
      (9.70, .582), (9.733, .688), (9.767, .816), (9.80, .927), (9.833, 1.155), (9.867, 1.27),
      (9.90, 1.383), (9.933, 1.617), (9.967, 1.734), (10.0, 1.979), (10.033, 2.098),
      (10.067, 2.220), (10.10, 2.464), (10.133, 2.584), (10.167, 2.822), (10.20, 2.944),
      (10.233, 3.065), (10.267, 3.307), (10.30, 3.425), (10.333, 3.663), (10.367, 3.782),
      (10.40, 3.902), (10.433, 4.140), (10.467, 4.253), (10.50, 4.479), (10.533, 4.590),
      (10.567, 4.701), (10.60, 4.921), (10.633, 5.025), (10.667, 5.230), (10.70, 5.331),
      (10.733, 5.429), (10.767, 5.621), (10.80, 5.715), (10.833, 5.808), (10.867, 5.981),
      (10.90, 6.065), (10.933, 6.224), (10.967, 6.301), (11.0, 6.377), (11.033, 6.519),
      (11.067, 6.586), (11.10, 6.711), (11.133, 6.770), (11.167, 6.824), (11.20, 6.923),
      (11.233, 6.967), (11.267, 7.046), (11.30, 7.082), (11.333, 7.113), (11.367, 7.167),
      (11.40, 7.190), (11.433, 7.224), (11.467, 7.236), (11.50, 7.245)]
G_T0, G_T1 = 9.50, 11.50
S_TOT = _S[-1][1]
S_CURVE = smooth_table([((t - G_T0) / (G_T1 - G_T0), s / S_TOT) for t, s in _S])
ZOOM = smooth_table([(0, 0), (0.05, .045), (0.15, .14), (0.285, .419), (0.45, .651),
                     (0.585, .767), (0.735, .953), (0.915, 1.0), (1, 1.0)])
Z0, Z1 = 0.27, 0.72  # tile width as a fraction of frame width, start/end of the wall
END = smooth_table([(0, 0), (0.08, .035), (0.27, .30), (0.46, .56), (0.62, .73), (0.81, .93),
                    (1, 1)])

# ------------------------------------------------------------------ layout (1080x1920)
A_Z = 1.6
A_P0 = (337.5, 1400.0)
A_P1 = (692.0, 860.0)
LOGO_H = 0.33 * H
B_Z = 1.75
B_TOP = (558.0, 960 / B_Z)
B_BOT = (558.0, 2000 - 960 / B_Z)
SAFE_BOTTOM = 0.805 * H           # nothing important below this (Reels caption + CTA)
STACK_CAP, STACK_PITCH, STACK_LEFT = 92.0, 114.0, 56.0
STACK_TOP = SAFE_BOTTOM - (STACK_PITCH * 5 + STACK_CAP)
CAP_CAP, CAP_PITCH, CAP_LEFT = 97.0, 135.5, 108.0
CAP_TOP = SAFE_BOTTOM - 10 - (CAP_PITCH + CAP_CAP)
CARD = (108.0, 150.0, 972.0, 1230.0)   # 864 x 1080, exactly 4:5
CARD_TXT_SCALE = 61.0 / CAP_CAP
CARD_TXT_TOP = CARD[3] + 36
WORD_CAP = 61.0
WORD_TOP = CARD_TXT_TOP + CAP_PITCH * CARD_TXT_SCALE + 115
WORD_RIGHT = CARD[2]
TICKER = 1010.0
LOGO_END_W = 0.64 * F

# photo wall
CP, RP = 1.62, 1.56     # column / row pitch in tile widths (tile = 1 x 1.25)
STAGGER = 0.32
Y_ANCHOR = 0.55 * H     # final tile centre
WALL_POOL = [
    "chocolat-03-recto-verso.jpg", "noir-02-assise-bloc.jpg", "bordeaux-03-cocon-gros-plan.jpg",
    "chocolat-01-face-hijab.jpg", "noir-03-gros-plan-main-col.jpg", "trio-02-trois-ourlets.jpg",
    "bordeaux-04-persiennes.jpg", "chocolat-04-escalier.jpg", "noir-05-colonnes.jpg",
    "bordeaux-05-fauteuil.jpg", "chocolat-06-colonne.jpg", "noir-06-contre-jour.jpg",
    "trio-01-trois-monolithes.jpg", "bordeaux-02-mur-col.jpg", "chocolat-02-spirale-plongee.jpg",
    "noir-01-dos-sac.jpg", "trio-03-trois-pas.jpg", "chocolat-05-ajustement.jpg",
    "noir-04-monolithe.jpg", "bordeaux-01-bras-croises.jpg",
]


@lru_cache(maxsize=None)
def logo_basic():
    return LogoMask("basic")


@lru_cache(maxsize=None)
def logo_full():
    return LogoMask("full")


@lru_cache(maxsize=None)
def tb_stack():
    return TextBlock(STACK, STACK_CAP, STACK_PITCH)


@lru_cache(maxsize=None)
def tb_caption():
    return TextBlock(CAPTION, CAP_CAP, CAP_PITCH)


@lru_cache(maxsize=None)
def tb_word(s):
    return TextBlock([s], WORD_CAP, WORD_CAP * 1.4, align="right")


# ------------------------------------------------------------------ photo wall geometry
class Wall:
    def __init__(self):
        ts = np.linspace(G_T0, G_T1, 4001)
        z = np.array([self.z(t) for t in ts])
        s = np.array([S_CURVE(prog(t, G_T0, G_T1)) * S_TOT for t in ts])
        ds = np.gradient(s, ts)
        dcam = ds / z                       # wall units per second
        cam = np.concatenate([[0], np.cumsum((dcam[1:] + dcam[:-1]) / 2 * np.diff(ts))])
        travel = cam[-1]
        z0 = self.z(G_T0)
        # leftmost column (index 0) starts just off the right edge of the frame
        self.c_final = int(math.floor((travel + (0.5 - 0.88) / z0 - 0.5) / CP))
        x_end = self.c_final * CP
        self.ts, self.cam = ts, cam - travel + x_end
        # gentle downward drift of the wall content (0.17 H in the reference)
        drift = 0.17 * H * (s / S_TOT)
        ddrift = np.gradient(drift, ts) / (z * F)
        camy = np.concatenate([[0], np.cumsum((ddrift[1:] + ddrift[:-1]) / 2 * np.diff(ts))])
        y_end = 0.0 + self.stagger(self.c_final)
        self.camy = -(camy - camy[-1]) + y_end
        self.ncol = self.c_final + 3
        # tile assignment: final column is fixed, the rest cycles through the pool
        self.tiles = {}
        k = 0
        for c in range(self.ncol):
            for r in range(-3, 4):
                self.tiles[(c, r)] = WALL_POOL[(k * 7 + c * 3) % len(WALL_POOL)]
                k += 1
        self.tiles[(self.c_final, 0)] = FINAL
        self.tiles[(self.c_final, -1)] = "trio-02-trois-ourlets.jpg"
        self.tiles[(self.c_final, 1)] = "chocolat-05-ajustement.jpg"
        self.tiles[(self.c_final - 1, 0)] = "noir-06-contre-jour.jpg"
        self.tiles[(self.c_final + 1, 0)] = "chocolat-04-escalier.jpg"

    @staticmethod
    def z(t):
        return Z0 + (Z1 - Z0) * ZOOM(prog(t, G_T0, G_T1))

    @staticmethod
    def stagger(c):
        return STAGGER * RP if c % 2 else 0.0

    def cam_at(self, t):
        t = min(max(t, G_T0), G_T1)
        return float(np.interp(t, self.ts, self.cam)), float(np.interp(t, self.ts, self.camy))

    def tile_rect(self, c, r, t, dx=0.0):
        z = self.z(t)
        cx, cy = self.cam_at(t)
        tw = z * F
        X = W / 2 + (c * CP - cx) * tw + dx
        Y = Y_ANCHOR + (r * RP + self.stagger(c) - cy) * tw
        return (X - tw / 2, Y - tw * 0.625, X + tw / 2, Y + tw * 0.625)


WALL = Wall()


# ------------------------------------------------------------------ scene
def scene(t):
    """List of draw ops for time t. Each op: (kind, key, payload...)."""
    ops = []
    bgc = (255, 255, 255)

    # ---------------- A + B (0 .. 5.10)
    if t < 2.47:
        p = PUSH_AB(prog(t, 1.70, 2.45))
        u = PAN_A(prog(t, 0.0, 1.47))
        px = A_P0[0] + (A_P1[0] - A_P0[0]) * u
        py = A_P0[1] + (A_P1[1] - A_P0[1]) * u
        rect, src = view_rect(A_IMG, A_Z, px, py, dx=-p * F)
        ops.append(("photo", "A", A_IMG, rect, src, None))
        lg = logo_basic()
        lw = LOGO_H * lg.w / lg.h
        x0 = 0.30 * F
        x1 = 0.65 * F - lw
        lx = x0 + (x1 - x0) * TEXT_A(prog(t, 0.0, 1.50)) - p * F
        ops.append(("logo", "A_logo", "basic", lx, H * 0.5, lw, "left", WHITE))
        if p > 0:
            bx = (1 - p) * F
            rect, src = view_rect(B_IMG, B_Z, *B_TOP, dx=bx)
            ops.append(("photo", "B", B_IMG, rect, src, (bx, 0, bx + F, H)))
    elif t < 5.10:
        k = TILT_B(prog(t, 2.97, 3.53))
        py = B_TOP[1] + (B_BOT[1] - B_TOP[1]) * k
        q = PUSH_BC(prog(t, 4.77, 5.10))
        rect, src = view_rect(B_IMG, B_Z, B_TOP[0], py, dy=-q * H)
        ops.append(("photo", "B", B_IMG, rect, src, (0, -q * H, F, H - q * H)))
        # stacked headline rises from below the frame with the tilt (slower = parallax)
        r = ease_out_cubic(prog(t, 3.00, 3.53))
        y = H + 20 + (STACK_TOP - H - 20) * r
        y -= min(1.0, q * 1.7) * H * 1.05
        if y < H:
            ops.append(("text", "stack", "stack", STACK_LEFT, y, 1.0, WHITE))

    # ---------------- C carousel + page 1 (4.77 .. 8.95)
    if 4.77 <= t < 8.95:
        q = PUSH_BC(prog(t, 4.77, 5.10))
        oy = (1 - q) * H
        u = 9.0 * CAR(prog(t, CAR_T0, CAR_T1))
        for i, (name, zm, fx, fy) in enumerate(CAROUSEL):
            x0 = (i - u) * F
            if x0 > F or x0 + F < 0:
                continue
            src = cover(name, zm, fx, fy)
            ops.append(("photo", f"C{i}", name, (x0, oy, x0 + F, oy + H), src,
                        (x0, oy, x0 + F, oy + H)))
        px0 = (9 - u) * F
        if px0 < F:
            ops.append(("fill", "page1", (px0, 0, px0 + F, H), bgc))
            ops.append(("photo", "card1", CARD1, (CARD[0] + px0, CARD[1], CARD[2] + px0, CARD[3]),
                        crop45(CARD1), None))
        # card 2 slides over card 1
        if t >= 8.45:
            p2 = PAGE2(prog(t, 8.45, 8.90))
            qx = (1 - p2) * F
            ops.append(("fill", "page2", (qx, 0, qx + F, H), bgc))
            ops.append(("photo", "card2", CARD2, (CARD[0] + qx, CARD[1], CARD[2] + qx, CARD[3]),
                        crop45(CARD2), None))

    # ---------------- E photo wall (8.95 .. 12.87)
    if t >= 8.95:
        S = S_CURVE(prog(t, G_T0, G_T1)) * S_TOT * F if t >= G_T0 else 0.0
        e = END(prog(t, 12.50, 12.87))
        shift = -e * F
        page_x = -S
        ops.append(("fill", "bgE", (0, 0, F, H), bgc))
        if page_x + F > 0:
            ops.append(("photo", "card2", CARD2,
                        (CARD[0] + page_x, CARD[1], CARD[2] + page_x, CARD[3]), crop45(CARD2), None))
        if t >= G_T0 - 0.01:
            clip = (page_x + F, 0, F + 10, H)
            tt = min(t, G_T1)
            for (c, r), name in WALL.tiles.items():
                rect = WALL.tile_rect(c, r, tt, dx=shift)
                if rect[2] < max(0, clip[0]) or rect[0] > F or rect[3] < 0 or rect[1] > H:
                    continue
                ops.append(("photo", f"T{c}_{r}", name, rect, crop45(name), clip))
        if e > 0:
            ex = (1 - e) * F
            ops.append(("fill", "endpage", (ex, 0, ex + F, H), bgc))
            ops.append(("logo", "endlogo", "full", ex + F / 2, H / 2, LOGO_END_W, "center", INK))

    # ---------------- caption / card text (overlays)
    if 4.80 <= t < 9.95:
        # caption position: carousel size -> under-card size
        s = ease_in_out_cubic(prog(t, 7.27, 7.67))
        scale = 1 + (CARD_TXT_SCALE - 1) * s
        top = CAP_TOP + (CARD_TXT_TOP - CAP_TOP) * s
        left = CAP_LEFT
        # entry: rises with the first carousel photo
        rise = 1 - ease_out_cubic(prog(t, 4.83, 4.96))
        top += rise * 0.16 * H
        if t >= G_T0:
            left -= S_CURVE(prog(t, G_T0, G_T1)) * S_TOT * F
        # colour: white over photos, ink over the white page
        page_edge = None
        if t < 7.40:
            u = 9.0 * CAR(prog(t, CAR_T0, CAR_T1))
            page_edge = (9 - u) * F
        color = ("split", page_edge) if page_edge is not None and page_edge < F else (
            WHITE if t < 7.0 else INK)
        if t < 5.07 and page_edge is not None:
            color = WHITE
        ops.append(("text", "caption", "caption", left, top, scale, color))
        # right-hand words
        if t >= 7.40:
            w_in = ease_out_cubic(prog(t, 7.45, 7.72))
            tk = ease_in_out_cubic(prog(t, 8.40, 8.82)) * TICKER
            dxw = (1 - w_in) * 0.52 * F - tk
            if t >= G_T0:
                dxw -= S_CURVE(prog(t, G_T0, G_T1)) * S_TOT * F
            r1 = WORD_RIGHT + dxw
            if r1 > 0:
                ops.append(("text", "w1", WORD1, r1, WORD_TOP, 1.0, INK))
            r2 = WORD_RIGHT + TICKER + dxw
            if r2 - 700 < F:
                ops.append(("text", "w2", WORD2, r2, WORD_TOP, 1.0, INK))
    return ops


# ------------------------------------------------------------------ rendering
def op_signature(op):
    kind = op[0]
    if kind == "photo":
        return np.array(op[3], dtype=np.float64)
    if kind == "fill":
        return np.array(op[2], dtype=np.float64)
    if kind == "text":
        return np.array([op[3], op[4], op[5] * 400], dtype=np.float64)
    if kind == "logo":
        return np.array([op[3], op[4], op[5]], dtype=np.float64)
    return np.zeros(1)


def motion_px(t):
    a = {op[1]: op_signature(op) for op in scene(t - DT / 2)}
    b = {op[1]: op_signature(op) for op in scene(t + DT / 2)}
    m = 0.0
    for k, v in a.items():
        if k in b and b[k].shape == v.shape:
            m = max(m, float(np.abs(b[k] - v).max()))
    return m


def draw(t):
    cv = Canvas((255, 255, 255))
    for op in scene(t):
        kind = op[0]
        if kind == "photo":
            _, _, name, rect, src, clip = op
            cv.photo(name, rect, src, clip)
        elif kind == "fill":
            _, _, rect, color = op
            cv.fill_rect(*rect, color)
        elif kind == "logo":
            _, _, which, x, y, wpx, anchor, color = op
            lg = logo_basic() if which == "basic" else logo_full()
            cv.mask(lg.render(x, y, wpx, anchor), color)
        elif kind == "text":
            _, key, which, x, y, scale, color = op
            tb = tb_stack() if which == "stack" else tb_caption() if which == "caption" else tb_word(which)
            m = tb.render(x, y, scale)
            if isinstance(color, tuple) and color and color[0] == "split":
                edge = color[1]
                cov = rect_cov(edge, -10, F + 2000, H + 10)
                cv.mask(m * (1 - cov), WHITE)
                cv.mask(m * cov, INK)
            else:
                cv.mask(m, color)
    return cv.a


STEP_PX = 3.5       # sub-frame spacing for motion blur
MAX_SUB = 40


def shutter(t):
    """Fraction of a frame the virtual shutter stays open (1.0 = 360 degrees).
    The reference keeps the carousel fairly crisp and smears the whips."""
    if 5.12 <= t < 7.05:
        return 0.30
    if 7.05 <= t < 7.40:
        return 0.55
    if 9.55 <= t < 11.45:
        return 0.38
    return 0.85


def render_frame(i, blur=True):
    t = i / FPS
    n = 1
    sh = shutter(t)
    if blur:
        n = int(min(MAX_SUB, max(1, math.ceil(motion_px(t) * sh / STEP_PX))))
    if n == 1:
        acc = draw(t)
    else:
        acc = np.zeros((H, W, 3), dtype=np.float32)
        for k in range(n):
            tk = t + ((k + 0.5) / n - 0.5) * sh * DT
            acc += draw(tk)
        acc /= n
    return np.clip(acc + 0.5, 0, 255).astype(np.uint8), n


def _job(i):
    img, n = render_frame(i)
    return i, img.tobytes(), n


def preview(times, outdir):
    os.makedirs(outdir, exist_ok=True)
    for tt in times:
        i = int(round(float(tt) * FPS))
        img, n = render_frame(i)
        Image.fromarray(img).save(os.path.join(outdir, f"t{float(tt):06.3f}.png"))
        print(f"t={float(tt):.3f} frame {i} subframes {n}", flush=True)


def render(out_path, audio_from=None, frames=None):
    from multiprocessing import Pool
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    tmp_video = out_path + ".video.mp4"
    cmd = ["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "15",
           "-pix_fmt", "yuv420p", "-profile:v", "high", "-level", "4.2", "-g", "30",
           "-movflags", "+faststart", tmp_video]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    idx = list(range(NFRAMES)) if frames is None else frames
    total_sub = 0
    with Pool(4) as pool:
        for i, buf, n in pool.imap(_job, idx, chunksize=1):
            proc.stdin.write(buf)
            total_sub += n
            if i % 30 == 0:
                print(f"frame {i}/{NFRAMES} (subframes so far {total_sub})", flush=True)
    proc.stdin.close()
    proc.wait()
    if audio_from:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp_video, "-i", audio_from,
                        "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                        "-movflags", "+faststart", out_path], check=True)
        os.remove(tmp_video)
    else:
        os.replace(tmp_video, out_path)
    print("wrote", out_path, flush=True)


if __name__ == "__main__":
    if len(sys.argv) >= 2 and sys.argv[1] == "preview":
        preview(sys.argv[2:], os.path.join(EXPORT, "preview"))
    elif len(sys.argv) >= 2 and sys.argv[1] == "render":
        out = sys.argv[2] if len(sys.argv) > 2 else os.path.join(EXPORT, "basic_survet_ad.mp4")
        render(out, audio_from=REF_VIDEO or None)
    else:
        print(__doc__)

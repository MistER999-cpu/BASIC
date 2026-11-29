"""Shared helpers for the BASIC ESSENTIALS tracksuit ad renderer.

Everything is drawn on a 1080x1920 float canvas. Images are placed with an
affine "camera" (centre + scale), text and the logo are pre-rendered masks that
are transformed the same way, so every element can move with sub-pixel
precision and be motion-blurred by averaging sub-frames.
"""
from __future__ import annotations

import math
import os
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

W, H = 1080, 1920
HERE = os.path.dirname(os.path.abspath(__file__))
PHOTOS = os.path.join(HERE, "..", "photos")
ASSETS = os.path.join(HERE, "assets")
FONT_DIR = "/usr/share/fonts/opentype/inter/"

WHITE = (255, 255, 255)
INK = (14, 14, 14)


# ---------------------------------------------------------------- easing

def clamp01(x):
    return 0.0 if x < 0 else 1.0 if x > 1 else x


def prog(t, t0, t1):
    if t1 <= t0:
        return 1.0 if t >= t1 else 0.0
    return clamp01((t - t0) / (t1 - t0))


def ease_in_out_cubic(x):
    x = clamp01(x)
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def ease_out_cubic(x):
    x = clamp01(x)
    return 1 - (1 - x) ** 3


def ease_in_cubic(x):
    x = clamp01(x)
    return x ** 3


def ease_out_quart(x):
    x = clamp01(x)
    return 1 - (1 - x) ** 4


def ease_in_out_sine(x):
    x = clamp01(x)
    return -(math.cos(math.pi * x) - 1) / 2


def ease_out_expo(x):
    x = clamp01(x)
    return 1.0 if x >= 1 else 1 - 2 ** (-10 * x)


def ease_in_out_quint(x):
    x = clamp01(x)
    return 16 * x ** 5 if x < 0.5 else 1 - (-2 * x + 2) ** 5 / 2


def table_curve(samples):
    """Monotone piecewise-linear curve through (x, y) samples, x and y in [0,1]."""
    xs = np.array([s[0] for s in samples], dtype=np.float64)
    ys = np.array([s[1] for s in samples], dtype=np.float64)

    def f(x):
        return float(np.interp(clamp01(x), xs, ys))

    return f


def smooth_table(samples, n=400):
    """Table curve resampled and smoothed so its derivative has no kinks."""
    f = table_curve(samples)
    xs = np.linspace(0, 1, n)
    ys = np.array([f(x) for x in xs])
    k = np.hanning(31)
    k /= k.sum()
    pad = np.concatenate([np.full(15, ys[0]), ys, np.full(15, ys[-1])])
    ys = np.convolve(pad, k, mode="valid")
    ys = (ys - ys[0]) / (ys[-1] - ys[0])

    def g(x):
        return float(np.interp(clamp01(x), xs, ys))

    return g


# ---------------------------------------------------------------- images

@lru_cache(maxsize=None)
def photo(name: str) -> Image.Image:
    im = Image.open(os.path.join(PHOTOS, name)).convert("RGB")
    return im


@lru_cache(maxsize=None)
def photo_mip(name: str, factor: float) -> Image.Image:
    """Pre-scaled copy of a photo (LANCZOS) so the affine resample stays near 1:1."""
    im = photo(name)
    if abs(factor - 1) < 1e-6:
        return im
    w = max(1, int(round(im.width * factor)))
    h = max(1, int(round(im.height * factor)))
    out = im.resize((w, h), Image.LANCZOS)
    if factor > 1:
        # gentle unsharp so upscaled heroes do not look soft
        out = out.filter(ImageFilter.UnsharpMask(radius=2.2, percent=55, threshold=2))
    return out


def pick_mip(name: str, scale: float):
    """Return (image, factor) with factor the pre-scale applied."""
    if scale >= 1.25:
        f = 2.0
    elif scale >= 0.8:
        f = 1.0
    elif scale >= 0.4:
        f = 0.5
    elif scale >= 0.2:
        f = 0.25
    else:
        f = 0.125
    return photo_mip(name, f), f


def place(img: Image.Image, cx: float, cy: float, scale: float, ix: float, iy: float,
          size=(W, H)):
    """Render img so that image point (ix, iy) lands on canvas point (cx, cy) at `scale`
    (canvas px per image px). Returns (rgb uint8 array, coverage mask float)."""
    # inverse affine: canvas (x,y) -> image (u,v)
    a = 1.0 / scale
    c = ix - cx * a
    f = iy - cy * a
    data = (a, 0, c, 0, a, f)
    rgb = img.transform(size, Image.AFFINE, data, resample=Image.BICUBIC, fillcolor=(0, 0, 0))
    m = Image.new("L", img.size, 255).transform(size, Image.AFFINE, data, resample=Image.BILINEAR,
                                                  fillcolor=0)
    return np.asarray(rgb, dtype=np.float32), np.asarray(m, dtype=np.float32) / 255.0


# ---------------------------------------------------------------- canvas ops

class Canvas:
    def __init__(self, bg=(255, 255, 255)):
        self.a = np.empty((H, W, 3), dtype=np.float32)
        self.a[:] = bg

    def fill_rect(self, x0, y0, x1, y1, color):
        X0, Y0 = max(0, int(math.floor(x0))), max(0, int(math.floor(y0)))
        X1, Y1 = min(W, int(math.ceil(x1))), min(H, int(math.ceil(y1)))
        if X1 <= X0 or Y1 <= Y0:
            return
        # anti-aliased edges via coverage
        xs = np.arange(X0, X1) + 0.5
        ys = np.arange(Y0, Y1) + 0.5
        cx = np.clip(np.minimum(xs - x0 + 0.5, x1 - xs + 0.5), 0, 1)
        cy = np.clip(np.minimum(ys - y0 + 0.5, y1 - ys + 0.5), 0, 1)
        cov = cy[:, None] * cx[None, :]
        sub = self.a[Y0:Y1, X0:X1]
        sub += (np.array(color, dtype=np.float32) - sub) * cov[..., None]

    def image(self, name, cx, cy, scale, ix=None, iy=None, clip=None, alpha=1.0):
        """Draw photo `name` with its point (ix,iy) (default: centre) at canvas (cx,cy).
        clip=(x0,y0,x1,y1) in canvas px restricts drawing to a rectangle (anti-aliased)."""
        base = photo(name)
        img, f = pick_mip(name, scale)
        if ix is None:
            ix = base.width / 2
        if iy is None:
            iy = base.height / 2
        s = scale / f
        rgb, m = place(img, cx, cy, s, ix * f, iy * f)
        if clip is not None:
            m = m * rect_cov(*clip)
        m = m * alpha
        self.a += (rgb - self.a) * m[..., None]

    def photo(self, name, rect, src, clip=None, alpha=1.0):
        """Draw the `src` rectangle (u0,v0,u1,v1, image px) of photo `name` into the screen
        rectangle `rect` (x0,y0,x1,y1, float px), optionally clipped to `clip`.
        Only the covered region of the canvas is touched."""
        x0, y0, x1, y1 = rect
        u0, v0, u1, v1 = src
        cx0, cy0, cx1, cy1 = max(x0, 0.0), max(y0, 0.0), min(x1, float(W)), min(y1, float(H))
        if clip is not None:
            cx0, cy0 = max(cx0, clip[0]), max(cy0, clip[1])
            cx1, cy1 = min(cx1, clip[2]), min(cy1, clip[3])
        if cx1 - cx0 < 0.01 or cy1 - cy0 < 0.01:
            return
        X0, Y0 = int(math.floor(cx0)), int(math.floor(cy0))
        X1, Y1 = int(math.ceil(cx1)), int(math.ceil(cy1))
        scale = (x1 - x0) / (u1 - u0)
        img, f = pick_mip(name, scale)
        a = f / scale
        # output pixel centre (X0+i+0.5) -> image coordinate
        c = (u0 + (X0 - x0) / scale) * f
        e = (v0 + (Y0 - y0) / scale) * f
        data = (a, 0, c, 0, a, e)
        size = (X1 - X0, Y1 - Y0)
        rgb = np.asarray(img.transform(size, Image.AFFINE, data, resample=Image.BICUBIC),
                         dtype=np.float32)
        xs = np.arange(X0, X1) + 0.5
        ys = np.arange(Y0, Y1) + 0.5
        covx = np.clip(np.minimum(xs - cx0 + 0.5, cx1 - xs + 0.5), 0, 1)
        covy = np.clip(np.minimum(ys - cy0 + 0.5, cy1 - ys + 0.5), 0, 1)
        cov = (covy[:, None] * covx[None, :]) * alpha
        sub = self.a[Y0:Y1, X0:X1]
        sub += (rgb - sub) * cov[..., None]

    def mask(self, mask: np.ndarray, color):
        self.a += (np.array(color, dtype=np.float32) - self.a) * mask[..., None]

    def mask_rgb(self, mask: np.ndarray, color_img: np.ndarray):
        self.a += (color_img - self.a) * mask[..., None]

    def out(self):
        return np.clip(self.a + 0.5, 0, 255).astype(np.uint8)


@lru_cache(maxsize=64)
def _rect_cov_cached(x0, y0, x1, y1):
    xs = np.arange(W) + 0.5
    ys = np.arange(H) + 0.5
    cx = np.clip(np.minimum(xs - x0 + 0.5, x1 - xs + 0.5), 0, 1)
    cy = np.clip(np.minimum(ys - y0 + 0.5, y1 - ys + 0.5), 0, 1)
    return (cy[:, None] * cx[None, :]).astype(np.float32)


def rect_cov(x0, y0, x1, y1):
    q = lambda v: round(v * 4) / 4
    return _rect_cov_cached(q(x0), q(y0), q(x1), q(y1))


# ---------------------------------------------------------------- text

@lru_cache(maxsize=None)
def font(name: str, size: int):
    return ImageFont.truetype(os.path.join(FONT_DIR, name + ".otf"), size)


def cap_to_size(fontname: str, cap_px: float) -> float:
    f = font(fontname, 1000)
    bb = f.getbbox("H")
    return 1000 * cap_px / (bb[3] - bb[1])


class TextBlock:
    """Multi-line text rendered once as a high-res mask.

    Geometry is expressed in canvas px at scale 1: cap height, line pitch,
    tracking (em). `align` is 'left' or 'right' per line.
    The block's anchor is the top-left of the first line's cap height
    (for right-aligned blocks, the top-right).
    """

    SS = 2  # supersample for the master mask

    def __init__(self, lines, cap_px, pitch_px, fontname="InterDisplay-ExtraBold",
                 tracking_em=-0.035, align="left"):
        self.lines = lines
        self.cap = cap_px
        self.pitch = pitch_px
        self.align = align
        size = cap_to_size(fontname, cap_px * self.SS)
        f = font(fontname, int(round(size)))
        self.f = f
        track = tracking_em * size
        hb = f.getbbox("H")
        cap_top = hb[1]
        widths = [self._line_width(f, ln, track) for ln in lines]
        self.widths = [w / self.SS for w in widths]
        maxw = max(widths)
        pad = int(size * 0.35)
        hh = int(pitch_px * self.SS * (len(lines) - 1) + size * 1.25) + 2 * pad
        img = Image.new("L", (int(maxw) + 2 * pad, hh), 0)
        d = ImageDraw.Draw(img)
        for i, ln in enumerate(lines):
            y = pad + i * pitch_px * self.SS - cap_top
            x = pad if align == "left" else pad + maxw - widths[i]
            self._draw_line(d, f, ln, x, y, track)
        self.mask_img = img
        self.pad = pad
        self.maxw = maxw / self.SS
        self.height = (pitch_px * (len(lines) - 1) + cap_px)

    @staticmethod
    def _line_width(f, s, track):
        w = 0.0
        for i, ch in enumerate(s):
            w += f.getlength(ch)
            if i < len(s) - 1:
                w += track
                # kerning: getlength of pair minus singles
                w += f.getlength(s[i:i + 2]) - f.getlength(s[i]) - f.getlength(s[i + 1])
        return w

    @staticmethod
    def _draw_line(d, f, s, x, y, track):
        for i, ch in enumerate(s):
            d.text((x, y), ch, font=f, fill=255)
            x += f.getlength(ch) + track
            if i < len(s) - 1:
                x += f.getlength(s[i:i + 2]) - f.getlength(s[i]) - f.getlength(s[i + 1])

    def render(self, x, y, scale=1.0):
        """Mask (H,W float) with the block anchor (top-left of cap box, or top-right for
        right-aligned) at canvas (x, y)."""
        ss = self.SS
        # anchor in mask px
        if self.align == "left":
            ax = self.pad
        else:
            ax = self.pad + self.maxw * ss
        ay = self.pad
        s = scale / ss
        a = 1.0 / s
        data = (a, 0, ax - x * a, 0, a, ay - y * a)
        m = self.mask_img.transform((W, H), Image.AFFINE, data, resample=Image.BICUBIC, fillcolor=0)
        return np.asarray(m, dtype=np.float32) / 255.0


class LogoMask:
    """Pre-smoothed hi-res logo alpha. `which` = 'basic' (wordmark) or 'full'."""

    def __init__(self, which="full"):
        self.img = Image.open(os.path.join(ASSETS, f"logo_{which}_mask.png")).convert("L")
        # tight bbox
        a = np.asarray(self.img)
        ys, xs = np.where(a > 8)
        self.x0, self.y0, self.x1, self.y1 = xs.min(), ys.min(), xs.max() + 1, ys.max() + 1
        self.w = self.x1 - self.x0
        self.h = self.y1 - self.y0
        self._mips = {}

    def _mip(self, scale):
        # pick a pre-downscaled copy so the transform resample is ~1:1
        f = 1.0
        while scale / f < 0.6 and f > 1 / 16:
            f /= 2
        if f not in self._mips:
            if f == 1.0:
                self._mips[f] = self.img
            else:
                self._mips[f] = self.img.resize((max(1, int(self.img.width * f)),
                                                 max(1, int(self.img.height * f))), Image.LANCZOS)
        return self._mips[f], f

    def render(self, cx, cy, width_px, anchor="center"):
        """Mask with the logo bbox of width `width_px`; anchor 'center' puts its centre at
        (cx,cy); anchor 'left' puts the left-middle at (cx,cy)."""
        scale = width_px / self.w
        img, f = self._mip(scale)
        s = scale / f
        bx = (self.x0 + self.w / 2) * f if anchor == "center" else self.x0 * f
        by = (self.y0 + self.h / 2) * f
        a = 1.0 / s
        data = (a, 0, bx - cx * a, 0, a, by - cy * a)
        m = img.transform((W, H), Image.AFFINE, data, resample=Image.BICUBIC, fillcolor=0)
        return np.asarray(m, dtype=np.float32) / 255.0

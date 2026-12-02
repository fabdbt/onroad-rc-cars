#!/usr/bin/env python3
"""Make the livery layout guides of a car class (spec 1, sections 6.1 to 6.4).

Usage:
    python3 tools/make_livery_template.py <class file> <output dir> [--compress N]

Writes three opaque guide pictures:
    livery-layout.png    atlas guide, the size of the class atlas (2048 x 2560)
    windows-layout.png   window mask guide (2048 x 1024)
    numbers-layout.png   race number atlas guide (2240 x 672)

Every position is computed from the class file with the formulas of SPEC.md 6.2.
Only the layout of the atlas (the five regions of 6.1, the number tiles of 6.3
and the size of the window mask of 6.4) is fixed by the spec and written down here.
The output is deterministic. --compress sets the PNG compression level (0-9,
default 9); it changes the bytes of the files but not their pixels.
Requires Python 3 and Pillow.
"""
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont

# Layout constants fixed by the spec (6.1, 6.3, 6.4).
SIDE_H = 512            # height of one side region
TOP_Y, TOP_H = 1024, 1024
LOWER_Y, LOWER_H = 2048, 512
HALF_W = 1024           # width of the front and the rear region
TILE = 224              # race number tile
TILE_COLS, TILE_ROWS = 10, 3
TILE_MARGIN = 0.02

COL = {
    "text": (28, 32, 42),
    "grid": (216, 219, 224),
    "grid50": (176, 182, 193),
    "axle": (38, 88, 200),
    "wheel": (208, 58, 48),
    "ground": (28, 138, 78),
    "env": (232, 128, 18),
    "shell": (122, 70, 170),
    "center": (190, 40, 160),
    "frame": (60, 64, 74),
    "chip": (255, 255, 255),
}
BG = {
    "left": (244, 245, 247),
    "right": (238, 241, 247),
    "top": (246, 245, 241),
    "front": (244, 243, 247),
    "rear": (243, 246, 244),
}

FONT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts", "Inter.woff2")


def font(size):
    return ImageFont.truetype(FONT_PATH, size)


F_TITLE, F_LABEL, F_SMALL = font(30), font(22), font(18)


def dashed(d, p0, p1, fill, width=2, dash=14, gap=9, dot=False):
    """Dashed (or dash-dot with dot=True) straight line."""
    (x0, y0), (x1, y1) = p0, p1
    length = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
    if length == 0:
        return
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    pos = 0.0
    while pos < length:
        end = min(pos + dash, length)
        d.line([(x0 + ux * pos, y0 + uy * pos), (x0 + ux * end, y0 + uy * end)], fill=fill, width=width)
        pos = end + gap
        if dot and pos < length:
            d.ellipse([x0 + ux * pos - 2, y0 + uy * pos - 2, x0 + ux * pos + 2, y0 + uy * pos + 2], fill=fill)
            pos += gap + 4


def chip(d, xy, text, f, fill=None, color=None, pad=5, anchor="la"):
    """Text on a light box so it stays legible over the grid."""
    fill = fill or COL["chip"]
    color = color or COL["text"]
    x, y = xy
    l, t, r, b = d.textbbox((x, y), text, font=f, anchor=anchor)
    d.rectangle([l - pad, t - pad, r + pad, b + pad], fill=fill)
    d.text((x, y), text, font=f, fill=color, anchor=anchor)
    return (l - pad, t - pad, r + pad, b + pad)


class View:
    """One flat view: maps two model coordinates to local pixels of its region.

    kind 'side'  : horizontal z, vertical height above the ground
    kind 'top'   : horizontal z, vertical x (car's right at the top)
    kind 'front' : horizontal x (car's left on the right), vertical height
    kind 'rear'  : horizontal x (car's left on the left), vertical height
    """

    def __init__(self, kind, c, w, h):
        self.kind, self.w, self.h = kind, w, h
        self.B, self.G = c["livery_box"], c["ground"]
        self.ppm = c["livery_atlas"][0] / self.B["length"]

    # SPEC 6.2, without the clamps (guides may leave the window)
    def s(self, z):
        return (self.B["front"] + z) / self.B["length"]

    def a(self, x):
        return (self.B["width"] / 2 - x) / self.B["width"]

    def hh(self, height):                     # height above the ground
        return 1 - height / self.B["height"]

    def X(self, v):                           # horizontal coordinate -> px
        if self.kind in ("side", "top"):
            return self.w * self.s(v)         # v = z
        if self.kind == "front":
            return HALF_W * self.a(v)         # v = x
        return HALF_W - HALF_W * self.a(v)    # rear, v = x (local to the region; atlas x = 1024 + this)

    def Y(self, v):                           # vertical coordinate -> px
        if self.kind == "top":
            return TOP_H * self.a(v)          # v = x
        return SIDE_H * self.hh(v)            # v = height above the ground

    def hrange(self):
        B = self.B
        if self.kind in ("side", "top"):
            return -B["front"], B["length"] - B["front"]
        return -B["width"] / 2, B["width"] / 2

    def vrange(self):
        B = self.B
        if self.kind == "top":
            return -B["width"] / 2, B["width"] / 2
        return 0.0, B["height"]


def grid(d, v):
    """10 mm grid, heavier every 50 mm. Lines are at multiples of 10 mm of z, x and height."""
    def mm_lines(lo, hi):
        k0, k1 = int(lo * 1000 // 10) - 1, int(hi * 1000 // 10) + 2
        return [k * 10 for k in range(k0, k1) if lo * 1000 - 1e-6 <= k * 10 <= hi * 1000 + 1e-6]

    hlo, hhi = v.hrange()
    vlo, vhi = v.vrange()
    for pass_heavy in (False, True):
        for mm in mm_lines(hlo, hhi):
            if (mm % 50 == 0) != pass_heavy:
                continue
            x = v.X(mm / 1000)
            d.line([(x, 0), (x, v.h)], fill=COL["grid50"] if pass_heavy else COL["grid"], width=2 if pass_heavy else 1)
        for mm in mm_lines(vlo, vhi):
            if (mm % 50 == 0) != pass_heavy:
                continue
            y = v.Y(mm / 1000 if v.kind == "top" else mm / 1000)
            d.line([(0, y), (v.w, y)], fill=COL["grid50"] if pass_heavy else COL["grid"], width=2 if pass_heavy else 1)


def rect(d, x0, y0, x1, y1, col, width=4):
    d.rectangle([min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)], outline=col, width=width)


def wheels(d, v, c):
    r, ww, ht, wb = c["wheel_radius"], c["wheel_width"], c["half_track"], c["wheelbase"]
    G = c["ground"]
    col = COL["wheel"]
    if v.kind == "side":
        for za in (0.0, wb):
            cx, cy = v.X(za), v.Y(-G)
            rp = r * v.ppm
            d.ellipse([cx - rp, cy - rp, cx + rp, cy + rp], outline=col, width=4)
            d.line([(cx - 14, cy), (cx + 14, cy)], fill=col, width=2)
            d.line([(cx, cy - 14), (cx, cy + 14)], fill=col, width=2)
    elif v.kind == "top":
        for za in (0.0, wb):
            for sx in (-1, 1):
                rect(d, v.X(za - r), v.Y(sx * ht + ww / 2), v.X(za + r), v.Y(sx * ht - ww / 2), col)
    else:
        for sx in (-1, 1):
            rect(d, v.X(sx * ht + ww / 2), v.Y(-G + r), v.X(sx * ht - ww / 2), v.Y(-G - r), col)


def axles(d, v, c, labels=True, label_y=130):
    wb = c["wheelbase"]
    for za, text in ((0.0, "FRONT AXLE  z = 0"), (wb, "REAR AXLE  z = %g mm" % round(wb * 1000, 1))):
        x = v.X(za)
        d.line([(x, 0), (x, v.h)], fill=COL["axle"], width=3)
        if labels:
            chip(d, (x + 8, label_y), text, F_LABEL, color=COL["axle"])


def envelope(d, v, c):
    E, G = c["body_envelope"], c["ground"]
    z0, z1 = -E["front"], E["length"] - E["front"]
    col = COL["env"]
    if v.kind in ("side", "front", "rear"):
        top = E["height"]
        bot = E["clearance"]
        if v.kind == "side":
            h0, h1 = v.X(z0), v.X(z1)
        else:
            h0, h1 = v.X(-E["width"] / 2), v.X(E["width"] / 2)
        for p0, p1 in (((h0, v.Y(bot)), (h1, v.Y(bot))), ((h0, v.Y(top)), (h1, v.Y(top))),
                       ((h0, v.Y(bot)), (h0, v.Y(top))), ((h1, v.Y(bot)), (h1, v.Y(top)))):
            dashed(d, p0, p1, col, width=4, dash=18, gap=10)
        # lowest allowed point of the painted shell
        y = v.Y(E["shell_bottom_max"])
        dashed(d, (0, y), (v.w, y), COL["shell"], width=2, dash=4, gap=7)
        chip(d, (v.w * 0.5 + 60, y - 4), "shell bottom must be below this line (%g mm)" % round(E["shell_bottom_max"] * 1000, 1),
             F_SMALL, color=COL["shell"], anchor="lb")
    else:
        x0, x1, y0, y1 = v.X(z0), v.X(z1), v.Y(E["width"] / 2), v.Y(-E["width"] / 2)
        for p0, p1 in (((x0, y0), (x1, y0)), ((x0, y1), (x1, y1)), ((x0, y0), (x0, y1)), ((x1, y0), (x1, y1))):
            dashed(d, p0, p1, col, width=4, dash=18, gap=10)


def ground(d, v, c):
    y = v.Y(0.0)
    d.line([(0, y - 2), (v.w, y - 2)], fill=COL["ground"], width=5)
    chip(d, (v.w - 14, y - 12), "GROUND", F_LABEL, color=COL["ground"], anchor="rb")


def ruler(d, v, x, c):
    """Height scale above the ground, label every 10 mm."""
    B = v.B
    d.line([(x, v.Y(0)), (x, v.Y(B["height"]))], fill=COL["text"], width=2)
    top_mm = int(round(B["height"] * 1000))
    for mm in range(0, top_mm + 1, 10):
        y = v.Y(mm / 1000)
        big = mm % 50 == 0
        d.line([(x, y), (x + (18 if big else 10), y)], fill=COL["text"], width=2)
        if mm and mm % 10 == 0:
            chip(d, (x + 22, y), "%d mm" % mm if mm == 100 else str(mm), F_SMALL, pad=2, anchor="lm")


def center_line(d, v, c, label=True):
    col = COL["center"]
    if v.kind == "top":
        y = v.Y(0.0)
        dashed(d, (0, y), (v.w, y), col, width=3, dash=26, gap=8, dot=True)
        if label:
            chip(d, (v.w - 14, y - 8), "CENTER LINE", F_LABEL, color=col, anchor="rb")
    else:
        x = v.X(0.0)
        dashed(d, (x, 0), (x, v.h), col, width=3, dash=26, gap=8, dot=True)
        if label:
            chip(d, (x + 8, v.h - 70), "CENTER LINE", F_LABEL, color=col)


def region_frame(d, v):
    d.rectangle([0, 0, v.w - 1, v.h - 1], outline=COL["frame"], width=4)


def make_region(kind, bg, w, h, c):
    img = Image.new("RGB", (w, h), bg)
    d = ImageDraw.Draw(img)
    v = View(kind, c, w, h)
    grid(d, v)
    return img, d, v


def livery_atlas(c):
    W, H = c["livery_atlas"]
    if (W, H) != (2048, 2560):
        raise SystemExit("spec 1 has one atlas layout, 2048 x 2560; this class asks for %d x %d" % (W, H))
    atlas = Image.new("RGB", (W, H), (255, 255, 255))
    wb = c["wheelbase"]
    ppm = W / c["livery_box"]["length"]

    # ---- left and right side ------------------------------------------------
    for kind, y0, title in (
        ("left", 0, "LEFT SIDE: nose to the left"),
        ("right", SIDE_H, "RIGHT SIDE: mirrored, nose to the left, mirror your text"),
    ):
        img, d, v = make_region("side", BG[kind], W, SIDE_H, c)
        axles(d, v, c)
        envelope(d, v, c)
        wheels(d, v, c)
        ground(d, v, c)
        ruler(d, v, 0, c)
        chip(d, (14, 10), title, F_TITLE)
        region_frame(d, v)
        if kind == "left":
            # a sample race number tile, drawn at the scale of the atlas
            tx, ty = 70, 56
            d.rectangle([tx, ty, tx + TILE - 1, ty + TILE - 1], fill=(255, 255, 255), outline=COL["axle"], width=3)
            m = round(TILE * TILE_MARGIN)
            dashed(d, (tx + m, ty + m), (tx + TILE - m, ty + m), COL["shell"], 2, 6, 5)
            dashed(d, (tx + TILE - m, ty + m), (tx + TILE - m, ty + TILE - m), COL["shell"], 2, 6, 5)
            dashed(d, (tx + TILE - m, ty + TILE - m), (tx + m, ty + TILE - m), COL["shell"], 2, 6, 5)
            dashed(d, (tx + m, ty + TILE - m), (tx + m, ty + m), COL["shell"], 2, 6, 5)
            d.text((tx + TILE // 2, ty + 70), "224 x 224 px", font=F_LABEL, fill=COL["text"], anchor="mm")
            d.text((tx + TILE // 2, ty + 104), "= one race", font=F_SMALL, fill=COL["text"], anchor="mm")
            d.text((tx + TILE // 2, ty + 126), "number tile", font=F_SMALL, fill=COL["text"], anchor="mm")
            d.text((tx + TILE // 2, ty + 152), "(%.1f mm square)" % (TILE / ppm * 1000), font=F_SMALL,
                   fill=COL["text"], anchor="mm")
        atlas.paste(img, (0, y0))

    # ---- legend (in the left side region, between the wheels) ----------------
    d = ImageDraw.Draw(atlas)
    lx, ly = 660, 60
    items = [
        ("axle line", COL["axle"], "line"), ("wheel (class radius and width)", COL["wheel"], "line"),
        ("ground / height scale", COL["ground"], "line"), ("body envelope limits", COL["env"], "dash"),
        ("lowest allowed shell edge", COL["shell"], "dot"), ("center line", COL["center"], "dash"),
    ]
    d.rectangle([lx - 12, ly - 12, lx + 840, ly + 218], fill=(255, 255, 255), outline=COL["grid50"], width=2)
    for i, (text, colr, style) in enumerate(items):
        cx, cy = lx + (i % 2) * 420, ly + 12 + (i // 2) * 34
        if style == "line":
            d.line([(cx, cy), (cx + 44, cy)], fill=colr, width=4)
        else:
            dashed(d, (cx, cy), (cx + 44, cy), colr, 4, 10, 6)
        d.text((cx + 56, cy), text, font=F_SMALL, fill=COL["text"], anchor="lm")
    d.line([(lx, ly + 118), (lx + 44, ly + 118)], fill=COL["grid"], width=1)
    d.text((lx + 56, ly + 118), "grid 10 mm", font=F_SMALL, fill=COL["text"], anchor="lm")
    d.line([(lx + 420, ly + 118), (lx + 464, ly + 118)], fill=COL["grid50"], width=2)
    d.text((lx + 476, ly + 118), "grid 50 mm", font=F_SMALL, fill=COL["text"], anchor="lm")
    d.text((lx, ly + 152), "%d px per meter, %.3f mm per pixel, same in every view" % (round(ppm), 1000 / ppm),
           font=F_SMALL, fill=COL["text"], anchor="lm")
    d.text((lx, ly + 182), "Keep this picture on a locked bottom layer. Hide it before export.",
           font=F_SMALL, fill=COL["text"], anchor="lm")

    # ---- top ----------------------------------------------------------------
    img, d, v = make_region("top", BG["top"], W, TOP_H, c)
    axles(d, v, c, label_y=v.Y(0.0) + 40)
    envelope(d, v, c)
    wheels(d, v, c)
    center_line(d, v, c)
    chip(d, (640, 10), "TOP: nose to the left, car's right side at the top", F_TITLE)
    chip(d, (640, 54), "RIGHT SIDE OF THE CAR (top edge)", F_SMALL, color=COL["axle"])
    chip(d, (640, TOP_H - 40), "LEFT SIDE OF THE CAR (bottom edge)", F_SMALL, color=COL["axle"])
    chip(d, (14, v.Y(0.0) - 36), "<< NOSE", F_LABEL, color=COL["center"])
    chip(d, (W - 14, v.Y(0.0) + 14), "TAIL >>", F_LABEL, color=COL["center"], anchor="ra")
    # scale bar, 100 mm
    bx, by = 1000, TOP_H - 28
    d.line([(bx, by), (bx + ppm * 0.1, by)], fill=COL["text"], width=4)
    for xx in (bx, bx + ppm * 0.1):
        d.line([(xx, by - 10), (xx, by + 10)], fill=COL["text"], width=4)
    chip(d, (bx + ppm * 0.1 + 20, by), "scale bar 100 mm = %d px" % round(ppm * 0.1), F_LABEL, anchor="lm")
    region_frame(d, v)
    atlas.paste(img, (0, TOP_Y))

    # ---- front and rear -------------------------------------------------------
    for kind, x0, title, left_text, right_text in (
        ("front", 0, "FRONT: car's left side on the right", "CAR'S RIGHT", "CAR'S LEFT"),
        ("rear", HALF_W, "REAR: car's left side on the left", "CAR'S LEFT", "CAR'S RIGHT"),
    ):
        img, d, v = make_region(kind, BG[kind], HALF_W, LOWER_H, c)
        envelope(d, v, c)
        wheels(d, v, c)
        ground(d, v, c)
        center_line(d, v, c)
        ruler(d, v, 300, c)
        chip(d, (14, 10), title, F_TITLE)
        chip(d, (14, 56), left_text, F_SMALL, color=COL["axle"])
        chip(d, (HALF_W - 14, 56), right_text, F_SMALL, color=COL["axle"], anchor="ra")
        region_frame(d, v)
        atlas.paste(img, (x0, LOWER_Y))
    return atlas


def windows_guide(c):
    W, H = 2048, 1024
    img, d, v = make_region("top", BG["top"], W, H, c)
    axles(d, v, c, label_y=v.Y(0.0) + 40)
    envelope(d, v, c)
    wheels(d, v, c)
    center_line(d, v, c)
    chip(d, (640, 10), "WINDOW MASK (top view): nose to the left, car's right side at the top", F_TITLE)
    chip(d, (640, 54), "Same frame as the TOP region of the livery. Projected straight down onto Glass surfaces.",
         F_SMALL)
    # channel note
    nx, ny = 640, H - 230
    d.rectangle([nx - 12, ny - 12, nx + 1000, ny + 174], fill=(255, 255, 255), outline=COL["grid50"], width=2)
    rows = [
        ((255, 0, 0), "RED channel = 255: smoked see-through glass"),
        ((0, 255, 0), "GREEN channel = 255: dark frame around a pane (glass + about 1.6 mm rim)"),
        ((0, 0, 0), "BLACK (red and green 0): looks like paint with livery (roof, pillars)"),
        ((120, 120, 120), "Blue and alpha are not used. Save as 8-bit PNG, 2048 x 1024, RGB or RGBA."),
    ]
    for i, (colr, text) in enumerate(rows):
        yy = ny + 14 + i * 38
        d.rectangle([nx, yy - 12, nx + 28, yy + 12], fill=colr, outline=COL["frame"])
        d.text((nx + 44, yy), text, font=F_SMALL, fill=COL["text"], anchor="lm")
    region_frame(d, v)
    return img


def numbers_guide():
    W, H = TILE * TILE_COLS, TILE * TILE_ROWS
    img = Image.new("RGB", (W, H), (244, 245, 247))
    d = ImageDraw.Draw(img)
    rows = ["LEFT SIDE", "RIGHT SIDE (mirrored)", "TOP"]
    m = TILE * TILE_MARGIN
    for r in range(TILE_ROWS):
        for k in range(TILE_COLS):
            x0, y0 = k * TILE, r * TILE
            # the outer 2 % that is not sampled, shown as a tinted band
            band = (232, 226, 238)
            d.rectangle([x0, y0, x0 + TILE - 1, y0 + TILE - 1], fill=band)
            d.rectangle([x0 + m, y0 + m, x0 + TILE - 1 - m, y0 + TILE - 1 - m], fill=(250, 251, 252))
            # center cross and the largest circle that fits
            cx, cy = x0 + TILE / 2, y0 + TILE / 2
            d.line([(cx - 10, cy), (cx + 10, cy)], fill=COL["grid50"], width=1)
            d.line([(cx, cy - 10), (cx, cy + 10)], fill=COL["grid50"], width=1)
            d.ellipse([x0 + m, y0 + m, x0 + TILE - 1 - m, y0 + TILE - 1 - m], outline=COL["grid"], width=1)
            d.text((cx, y0 + 34), str(k + 1), font=font(40), fill=COL["axle"], anchor="mm")
            if k == 0:
                d.text((cx, y0 + TILE - 36), rows[r].split(" (")[0], font=F_SMALL, fill=COL["text"], anchor="mm")
                if r == 1:
                    d.text((cx, y0 + TILE - 16), "(mirrored)", font=F_SMALL, fill=COL["text"], anchor="mm")
            elif k == 1 and r == 0:
                d.text((cx, y0 + TILE - 36), "outer 2 %", font=F_SMALL, fill=COL["shell"], anchor="mm")
                d.text((cx, y0 + TILE - 16), "not sampled", font=F_SMALL, fill=COL["shell"], anchor="mm")
            elif k == 2 and r == 0:
                d.text((cx, y0 + TILE - 36), "224 x 224 px", font=F_SMALL, fill=COL["text"], anchor="mm")
                d.text((cx, y0 + TILE - 16), "column k = number k", font=F_SMALL, fill=COL["text"], anchor="mm")
    # tile borders
    for k in range(TILE_COLS + 1):
        d.line([(min(k * TILE, W - 1), 0), (min(k * TILE, W - 1), H)], fill=COL["frame"], width=2)
    for r in range(TILE_ROWS + 1):
        d.line([(0, min(r * TILE, H - 1)), (W, min(r * TILE, H - 1))], fill=COL["frame"], width=2)
    d.text((W - 12, H - 12), "Tile = the piece of the livery under it, repainted with another number.",
           font=F_SMALL, fill=COL["text"], anchor="rd")
    return img


def main(argv):
    args = argv[1:]
    compress = 9
    if "--compress" in args:
        i = args.index("--compress")
        compress = int(args[i + 1])
        del args[i:i + 2]
    if len(args) != 2:
        print(__doc__)
        return 2
    with open(args[0], encoding="utf-8") as f:
        c = json.load(f)
    out = args[1]
    os.makedirs(out, exist_ok=True)
    pics = (
        ("livery-layout.png", livery_atlas(c)),
        ("windows-layout.png", windows_guide(c)),
        ("numbers-layout.png", numbers_guide()),
    )
    for name, im in pics:
        path = os.path.join(out, name)
        im.save(path, format="PNG", optimize=False, compress_level=compress)
        print("wrote %s (%d x %d)" % (path, im.width, im.height))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

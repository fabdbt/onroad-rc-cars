"""Generates the decal atlas of the GT coupe (livery, numbers, lights, grille) and the window mask.

Run (Pillow, e.g. in a venv):  python3 make_livery.py <package dir> [output dir] [font file]
  e.g. python3 make_livery.py ..
Reads <package dir>/car.json and the class file <package dir>/../../classes/<class>.json (projection window of the
livery and atlas size). Writes the files under the names from the manifest (liveries/default.png, windows.png,
numbers.png) into the package dir, or into the output dir when one is given (the liveries/ subfolder is created).
The positions of the number tiles that the generator computes are compared with car.json; on a mismatch the script
exits with an error that says what to fix.
Font: Inter (SIL OFL). By default the copy bundled with this repository is used: tools/fonts/Inter.woff2, located
relative to this script (<script dir>/../../../tools/fonts/Inter.woff2).
Coordinates are in meters on the body, as in make_body.py: X right, Y forward, Z up. The canvases below use u (along
the car from the front edge of the livery window, backward) and the height above the ground or the lateral offset,
as the standard projects them (SPEC.md 6.1 and 6.2).

Livery "Royal lattice": a royal blue base that covers the whole car; red patches woven with a darker diamond mesh
whose edges break up into loose triangles, on the bumper corners, the fender tops, the roof, the rear half of the
doors and the rear haunches; a yellow panel on the front half of each door that carries the race number; door lines,
vents, louvres, lights, a wide vertical-slat grille with a red edge, a side exhaust, lettering on the hood and a
windshield banner. A few pinstripes are left transparent and take the paint color chosen in the game.
The design is original; it shows no real brand, team, sponsor or driver.
"""
import sys, os, json, math, random
from PIL import Image, ImageDraw, ImageFont, ImageChops
import PIL.ImageFilter as F

PKG = sys.argv[1]
OUTDIR = sys.argv[2] if len(sys.argv) > 2 else PKG
FONT = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'tools', 'fonts', 'Inter.woff2')
MANIFEST = json.load(open(os.path.join(PKG, 'car.json'), encoding='utf-8'))
CLASS = json.load(open(os.path.join(PKG, '..', '..', 'classes', MANIFEST['class'] + '.json'), encoding='utf-8'))
BOX = CLASS['livery_box']
BOX_FRONT, BOX_LEN, BOX_W, BOX_H = BOX['front'], BOX['length'], BOX['width'], BOX['height']   # projection window [m]
ATLAS_W, ATLAS_H = CLASS['livery_atlas']
LIVERY = MANIFEST['liveries'][0]
def out_path(rel):
    p = os.path.join(OUTDIR, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    return p
K = 4876.0                      # px per meter (a constant of the generator, not derived from the atlas)
SS = 3                          # supersampling for smooth edges
CLEAR = (0, 0, 0, 0)            # transparent: the paint color of the game shows
BLUE = (38, 58, 188, 255)
BLUE_DARK = (16, 26, 96, 255)
BLUE_LIGHT = (56, 82, 210, 255)
RED = (218, 30, 54, 255)
RED_DARK = (138, 12, 64, 255)
YELLOW = (250, 204, 26, 255)
WHITE, BLACK, DARK = (236, 236, 240, 255), (10, 10, 12, 255), (34, 36, 42, 255)
NUMBER = '3'
PLATE = 0.0360                  # side of the square number plate [m] (the 224 px tile is 0.0459 m)

def font(size, weight=b'Black'):
    f = ImageFont.truetype(FONT, int(size * SS))
    try: f.set_variation_by_name(weight)
    except Exception: pass
    return f

class Art:
    """Canvas in meters: x to the right, y up from the bottom edge (side: height above the ground)."""
    def __init__(self, w_m, h_m, mirror=False, base=BLUE):
        self.w, self.h, self.mirror = w_m, h_m, mirror
        self.im = Image.new('RGBA', (round(w_m * K) * SS, round(h_m * K) * SS), base)
        self.d = ImageDraw.Draw(self.im)
    def px(self, p):
        x = self.w - p[0] if self.mirror else p[0]
        return (x * K * SS, (self.h - p[1]) * K * SS)
    def poly(self, pts, col):
        self.d.polygon([self.px(p) for p in pts], fill=col)
    def circle(self, c, r, col):
        x, y = self.px(c); r *= K * SS
        self.d.ellipse((x - r, y - r, x + r, y + r), fill=col)
    def rsquare(self, c, half, radius, col):
        x, y = self.px(c); half *= K * SS; radius *= K * SS
        self.d.rounded_rectangle((x - half, y - half, x + half, y + half), radius=radius, fill=col)
    def text(self, c, s, size_m, col, weight=b'Black', angle=0.0, italic=0.0):
        """Text centered at c, font height size_m; always readable (only the position is mirrored)."""
        f = font(size_m * K, weight)
        l, t, r, b = f.getbbox(s)
        pad = int(size_m * K * SS)
        tmp = Image.new('RGBA', (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
        ImageDraw.Draw(tmp).text((pad - l, pad - t), s, font=f, fill=col)
        if italic:   # slant to the right
            tmp = tmp.transform(tmp.size, Image.AFFINE, (1, italic, -italic * tmp.size[1] / 2, 0, 1, 0), Image.BICUBIC)
        if angle:
            tmp = tmp.rotate(angle, expand=True, resample=Image.BICUBIC)
        x, y = self.px(c)
        self.im.alpha_composite(tmp, (int(x - tmp.size[0] / 2), int(y - tmp.size[1] / 2)))
    def lattice(self, regions, seed, cell=0.0125, line=0.00050, col=CLEAR, fill=BLUE_LIGHT, share=0.22):
        """A net of triangles from a jittered grid, inside the regions (lists of points): lines in col, a share of
        the triangles filled with fill. The random numbers come from the seed, so the picture is reproducible."""
        rnd = random.Random(seed)
        nx, ny = int(self.w / cell) + 2, int(self.h / cell) + 2
        pts = [[((i + rnd.uniform(-0.38, 0.38)) * cell, (j + rnd.uniform(-0.38, 0.38)) * cell) for j in range(ny)] for i in range(nx)]
        lines = Image.new('L', self.im.size, 0); fills = Image.new('L', self.im.size, 0)
        dl, df = ImageDraw.Draw(lines), ImageDraw.Draw(fills)
        for i in range(nx - 1):
            for j in range(ny - 1):
                p00, p10, p01, p11 = pts[i][j], pts[i + 1][j], pts[i][j + 1], pts[i + 1][j + 1]
                tris = [(p00, p10, p11), (p00, p11, p01)] if rnd.random() < 0.5 else [(p00, p10, p01), (p10, p11, p01)]
                for t in tris:
                    q = [self.px(v) for v in t]
                    if rnd.random() < share: df.polygon(q, fill=255)
                    dl.line(q + [q[0]], fill=255, width=max(1, round(line * K * SS)), joint='curve')
        region = Image.new('L', self.im.size, 0)
        for r in regions:
            ImageDraw.Draw(region).polygon([self.px(p) for p in r], fill=255)
        self.im = Image.composite(Image.new('RGBA', self.im.size, fill), self.im, ImageChops.multiply(fills, region))
        self.im = Image.composite(Image.new('RGBA', self.im.size, col), self.im, ImageChops.multiply(lines, region))
        self.d = ImageDraw.Draw(self.im)
    def patch(self, core, halo, seed, mesh=0.0058):
        """Red patch: the core regions filled red with a diamond mesh in a darker red; around them, inside the halo
        regions, loose red triangles that break up the edge."""
        self.lattice(halo, seed, cell=0.0070, line=0.00045, col=RED_DARK, fill=RED, share=0.42)
        region = Image.new('L', self.im.size, 0)
        for r in core:
            ImageDraw.Draw(region).polygon([self.px(p) for p in r], fill=255)
        lines = Image.new('L', self.im.size, 0)
        d = ImageDraw.Draw(lines)
        diag = (self.w + self.h) * 1.2
        k = int(diag / mesh) + 2
        for i in range(-k, k):                       # two families of lines at +-40 degrees
            for sl in (0.84, -0.84):
                x0 = i * mesh
                d.line([self.px((x0 - diag, -sl * diag)), self.px((x0 + diag, sl * diag))], fill=255,
                       width=max(1, round(0.00050 * K * SS)))
        self.im = Image.composite(Image.new('RGBA', self.im.size, RED), self.im, region)
        self.im = Image.composite(Image.new('RGBA', self.im.size, RED_DARK), self.im, ImageChops.multiply(lines, region))
        self.d = ImageDraw.Draw(self.im)
    def done(self, flip=False):
        im = self.im.resize((self.im.size[0] // SS, self.im.size[1] // SS), Image.LANCZOS)
        return im.transpose(Image.FLIP_LEFT_RIGHT) if flip else im

def u_of(y_car):                # position along the car (y in model coordinates, forward positive) -> meters from the left edge
    return BOX_FRONT - y_car

def plate(a, c, angle=0.0):
    """Number plate at c: white rounded square with a black outline and the number NUMBER (black)."""
    a.rsquare(c, PLATE / 2, 0.006, BLACK)
    a.rsquare(c, PLATE / 2 - 0.0013, 0.0050, WHITE)
    a.text(c, NUMBER, 0.0245, BLACK, angle=angle, italic=0.10)

def sticker(a, c, w, h, bg, text, fg, size, weight=b'Bold'):
    """Small rectangular sticker with a short neutral text, centered at c (canvas meters)."""
    x, y = a.px(c)
    k = K * SS
    a.d.rounded_rectangle((x - w / 2 * k, y - h / 2 * k, x + w / 2 * k, y + h / 2 * k), radius=0.0008 * k, fill=bg)
    a.text(c, text, size, fg, weight)

def band(a, pts_lo, pts_hi, col):
    """Area between a lower and an upper edge, each a list of (y_car, height) from front to rear."""
    a.poly([(u_of(y), h) for y, h in pts_lo] + [(u_of(y), h) for y, h in reversed(pts_hi)], col)

def rect(a, y0, y1, h0, h1, col):
    """Rectangle between y0 and y1 (model y, front -> rear) and the heights h0, h1 (side) or offsets (top)."""
    a.poly([(u_of(y0), h0), (u_of(y1), h0), (u_of(y1), h1), (u_of(y0), h1)], col)

def P(pts):
    """Points given as (y_car, height or offset) -> canvas points."""
    return [(u_of(y), h) for y, h in pts]

# --- side, from the front: a red patch on the bumper corner, a vent behind the front wheel, the yellow panel with the
# number on the front half of the door, a large red patch over the rear half of the door and the quarter, a red patch
# behind the rear wheel; a black sill with a pinstripe in the paint color and the side exhaust. Everything stays below
# the shoulder of the body (above it the surface belongs to the top view).
SIDE_NUM = (-0.132, 0.0545)     # (y_car, height) of the center of the side number plate
DOOR = (-0.066, -0.182)         # front and rear edge of the door (model y)
def side(mirror):
    a = Art(BOX_LEN, BOX_H, mirror)
    # bumper corner ahead of the front wheel
    a.patch([P([(0.090, 0.008), (0.034, 0.008), (0.044, 0.026), (0.062, 0.038), (0.090, 0.042)])],
            [P([(0.090, 0.004), (0.026, 0.004), (0.036, 0.034), (0.056, 0.052), (0.090, 0.056)])], seed=5)
    # rear half of the door and the quarter: one large red mass with a broken edge toward the yellow panel
    a.patch([P([(-0.162, 0.016), (-0.226, 0.016), (-0.222, 0.050), (-0.206, 0.073), (-0.170, 0.073), (-0.158, 0.050)])],
            [P([(-0.150, 0.014), (-0.230, 0.014), (-0.232, 0.060), (-0.212, 0.078), (-0.160, 0.078), (-0.146, 0.044)])], seed=7)
    # behind the rear wheel up to the tail
    a.patch([P([(-0.288, 0.050), (-0.330, 0.050), (-0.330, 0.098), (-0.282, 0.092), (-0.276, 0.070)])],
            [P([(-0.270, 0.046), (-0.330, 0.046), (-0.330, 0.105), (-0.268, 0.098), (-0.262, 0.064)])], seed=9)
    # yellow panel on the front half of the door, from the sill to the window line
    a.poly(P([(-0.068, 0.016), (-0.156, 0.016), (-0.156, 0.074), (-0.074, 0.074), (-0.068, 0.066)]), YELLOW)
    # door lines (panel gaps) and the handle
    for y in DOOR:
        rect(a, y + 0.0004, y - 0.0004, 0.014, 0.075, BLUE_DARK)
    rect(a, -0.166, -0.178, 0.0655, 0.0685, (90, 10, 30, 255))
    # vent behind the front wheel: black opening with slanted slats
    a.poly([(u_of(-0.036), 0.042), (u_of(-0.056), 0.042), (u_of(-0.064), 0.066), (u_of(-0.046), 0.066)], BLACK)
    for k in range(4):
        h0 = 0.046 + k * 0.005
        h1 = h0 + 0.0012
        a.poly([(u_of(-0.037 - (h0 - 0.042) * 0.38), h0), (u_of(-0.055 - (h0 - 0.042) * 0.38), h0),
                (u_of(-0.055 - (h1 - 0.042) * 0.38), h1), (u_of(-0.037 - (h1 - 0.042) * 0.38), h1)], DARK)
    # black sill with a pinstripe in the paint color, the side exhaust under the door
    rect(a, -0.030, -0.230, 0.0, 0.0125, BLACK)
    rect(a, -0.030, -0.230, 0.0125, 0.0142, CLEAR)
    a.circle((u_of(-0.190), 0.0072), 0.0042, (60, 62, 68, 255))
    a.circle((u_of(-0.190), 0.0072), 0.0030, (6, 6, 8, 255))
    # number plate on the yellow panel, a small black name tag under it
    plate(a, (u_of(SIDE_NUM[0]), SIDE_NUM[1]))
    a.rsquare((u_of(-0.092), 0.0290), 0.0090, 0.0012, BLACK)
    a.text((u_of(-0.092), 0.0290), 'ONROAD', 0.0034, WHITE, b'Bold')
    # neutral lettering: name on the red mass, class on the front fender
    a.text((u_of(-0.196), 0.0300), 'ONROAD RC', 0.0060, WHITE, italic=0.15)
    a.text((u_of(-0.052), 0.0365), 'GT 1/10', 0.0034, WHITE, b'Bold')
    sticker(a, (u_of(-0.052), 0.0300), 0.0140, 0.0050, WHITE, 'TC10', BLACK, 0.0036)
    sticker(a, (u_of(-0.052), 0.0238), 0.0140, 0.0045, YELLOW, 'ONROAD', BLACK, 0.0028)
    sticker(a, (u_of(-0.300), 0.0420), 0.0140, 0.0050, BLACK, 'SPEC 1', WHITE, 0.0032)
    sticker(a, (u_of(-0.204), 0.0560), 0.0170, 0.0050, WHITE, 'ONROAD', BLUE_DARK, 0.0034)
    return a.done(flip=mirror)

# --- top: red patches on the fender tops behind the headlights, on both sides of the roof and on the rear haunches;
# hood vents and fender louvres; a lettering band on the hood and a banner at the top of the windshield; the number
# plate on the roof
TOP_NUM = -0.168                # y_car of the roof number plate (on the roof, between windshield and rear window)
BANNER = (-0.116, -0.131)       # the top of the windshield that the window mask leaves painted
def top():
    a = Art(BOX_LEN, BOX_W)
    m = BOX_W / 2                # car axis
    for s, seed in ((1, 21), (-1, 22)):
        def T(pts): return [(u_of(y), m + s * x) for y, x in pts]
        # fender top behind the headlight
        a.patch([T([(0.058, 0.074), (0.030, 0.064), (0.012, 0.070), (0.010, 0.106), (0.058, 0.106)])],
                [T([(0.068, 0.066), (0.030, 0.054), (0.000, 0.062), (-0.004, 0.106), (0.068, 0.106)])], seed=seed)
        # side of the roof, behind the windshield banner
        a.patch([T([(-0.132, 0.034), (-0.200, 0.030), (-0.214, 0.050), (-0.132, 0.058)])],
                [T([(-0.128, 0.026), (-0.206, 0.022), (-0.222, 0.056), (-0.128, 0.062)])], seed=seed + 10)
        # rear haunch top
        a.patch([T([(-0.236, 0.074), (-0.330, 0.070), (-0.330, 0.106), (-0.236, 0.106)])],
                [T([(-0.222, 0.064), (-0.330, 0.060), (-0.330, 0.106), (-0.222, 0.106)])], seed=seed + 20)
    # two vents in the hood behind the nose, and louvres on the fender tops over the wheels
    for s in (1, -1):
        a.poly([(u_of(0.044), m + s * 0.012), (u_of(0.018), m + s * 0.010), (u_of(0.018), m + s * 0.034), (u_of(0.040), m + s * 0.040)], BLACK)
        a.poly([(u_of(0.042), m + s * 0.014), (u_of(0.020), m + s * 0.012), (u_of(0.020), m + s * 0.032), (u_of(0.038), m + s * 0.038)], DARK)
        for k in range(6):
            y = 0.010 - k * 0.0062
            a.poly([(u_of(y), m + s * 0.060), (u_of(y - 0.0034), m + s * 0.060), (u_of(y - 0.0034), m + s * 0.082),
                    (u_of(y), m + s * 0.082)], BLACK)
    # lettering band across the hood in front of the windshield, readable from the front
    a.text((u_of(-0.046), m), 'ONROAD', 0.0105, RED, angle=-90, italic=0.12)
    a.text((u_of(-0.032), m), 'GT 1/10', 0.0060, WHITE, b'Bold', angle=-90)
    # windshield banner, readable from the front
    rect(a, BANNER[0], BANNER[1], m - 0.060, m + 0.060, (8, 10, 30, 255))
    a.text((u_of((BANNER[0] + BANNER[1]) / 2), m + 0.016), 'ONROAD', 0.0068, RED, angle=-90, italic=0.15)
    a.text((u_of((BANNER[0] + BANNER[1]) / 2), m - 0.020), 'RC', 0.0068, WHITE, angle=-90, italic=0.15)
    # number on the roof, readable from behind (the top edge of the glyphs toward the nose)
    plate(a, (u_of(TOP_NUM), m), angle=90)
    return a.done()

def front():
    a = Art(BOX_W, BOX_H)
    m = BOX_W / 2
    # red patches on the bumper corners below the headlights
    for s, seed in ((1, 31), (-1, 32)):
        def Q(pts): return [(m + s * x, h) for x, h in pts]
        a.patch([Q([(0.060, 0.010), (0.105, 0.010), (0.105, 0.036), (0.078, 0.034), (0.062, 0.026)])],
                [Q([(0.052, 0.006), (0.105, 0.006), (0.105, 0.042), (0.074, 0.040), (0.054, 0.030)])], seed=seed)
    # very wide grille with vertical slats and a red edge
    a.poly([(m - 0.054, 0.0385), (m + 0.054, 0.0385), (m + 0.046, 0.0090), (m - 0.046, 0.0090)], RED)
    a.poly([(m - 0.0515, 0.0370), (m + 0.0515, 0.0370), (m + 0.0440, 0.0105), (m - 0.0440, 0.0105)], BLACK)
    for i in range(-9, 10):
        x = m + i * 0.0049
        a.poly([(x - 0.0008, 0.0355), (x + 0.0008, 0.0355), (x + 0.0007, 0.0122), (x - 0.0007, 0.0122)], (150, 154, 162, 255))
    rect_h = lambda x0, x1, h0, h1, col: a.poly([(x0, h0), (x1, h0), (x1, h1), (x0, h1)], col)
    rect_h(m - 0.050, m + 0.050, 0.0, 0.0085, BLACK)                     # lower lip above the splitter
    for s in (1, -1):            # large angular headlights high on the fenders: LED eyebrow, three projectors, a fang
        def Hd(pts, col): a.poly([(m + s * x, h) for x, h in pts], col)
        Hd([(0.052, 0.0380), (0.096, 0.0405), (0.103, 0.0525), (0.082, 0.0530), (0.056, 0.0470), (0.052, 0.0420)], BLACK)
        Hd([(0.056, 0.0392), (0.093, 0.0415), (0.099, 0.0512), (0.082, 0.0517), (0.059, 0.0460)], (22, 24, 32, 255))
        Hd([(0.060, 0.0468), (0.082, 0.0514), (0.099, 0.0510), (0.0985, 0.0498), (0.082, 0.0500), (0.061, 0.0456)],
           (236, 242, 252, 255))                                                                   # LED eyebrow
        Hd([(0.056, 0.0392), (0.0585, 0.0392), (0.0600, 0.0455), (0.0575, 0.0455)], (236, 242, 252, 255))   # fang
        for k in range(3):
            a.circle((m + s * (0.069 + k * 0.0085), 0.0438 + k * 0.0006), 0.0021, (60, 64, 76, 255))
            a.circle((m + s * (0.069 + k * 0.0085), 0.0438 + k * 0.0006), 0.0014, (214, 222, 238, 255))
    return a.done()

def rear():
    a = Art(BOX_W, BOX_H)
    m = BOX_W / 2
    for s, seed in ((1, 41), (-1, 42)):
        def Q(pts): return [(m + s * x, h) for x, h in pts]
        a.patch([Q([(0.070, 0.052), (0.105, 0.052), (0.105, 0.100), (0.080, 0.096)])],
                [Q([(0.060, 0.050), (0.105, 0.050), (0.105, 0.105), (0.072, 0.102)])], seed=seed)
    a.poly([(0.0, 0.0), (BOX_W, 0.0), (BOX_W, 0.050), (0.0, 0.050)], BLACK)   # black bottom edge of the tail above the diffuser
    # a full-width light bar with brighter ends
    a.poly([(m - 0.090, 0.0700), (m + 0.090, 0.0700), (m + 0.091, 0.0760), (m - 0.091, 0.0760)], DARK)
    a.poly([(m - 0.088, 0.0715), (m + 0.088, 0.0715), (m + 0.088, 0.0745), (m - 0.088, 0.0745)], (150, 12, 12, 255))
    for s in (1, -1):
        a.poly([(m + s * 0.060, 0.0712), (m + s * 0.088, 0.0712), (m + s * 0.089, 0.0750), (m + s * 0.060, 0.0750)], (235, 26, 20, 255))
        a.circle((m + s * 0.030, 0.0440), 0.0030, (225, 22, 18, 255))   # rain lights
    a.poly([(m - 0.090, 0.0525), (m + 0.090, 0.0525), (m + 0.090, 0.0545), (m - 0.090, 0.0545)], CLEAR)   # paint-colored line
    a.text((m, 0.0625), 'ONROAD RC', 0.0064, WHITE, italic=0.15)
    return a.done()

def windows():
    """Window mask in the top view (same coordinates as the top livery): channel R = glass, G = glass + dark frame
    (SPEC.md 6.4). The loader projects it vertically onto the cabin zone; the outlines have rounded corners (blur and threshold)."""
    a = Art(BOX_LEN, BOX_W, base=(0, 0, 0, 0))
    m = BOX_W / 2
    W = (255, 255, 255, 255)
    roof_pts = [(-0.285, 0.036), (-0.225, 0.050), (-0.160, 0.055), (-0.105, 0.053), (-0.060, 0.047)]   # CAB_ROOF from make_body.py
    def roof(y):
        for (y0, v0), (y1, v1) in zip(roof_pts, roof_pts[1:]):
            if y0 <= y <= y1: return v0 + (v1 - v0) * (y - y0) / (y1 - y0)
        return roof_pts[0][1] if y < roof_pts[0][0] else roof_pts[-1][1]
    def strip(y0, y1, inner, outer, n=24):
        """Strip between y0 and y1 (front -> rear), on the sides from inner(y) to outer(y), on both sides."""
        ys = [y0 + (y1 - y0) * k / n for k in range(n + 1)]
        for sgn in (1, -1):
            a.poly([(u_of(y), m + sgn * inner(y)) for y in ys] + [(u_of(y), m + sgn * outer(y)) for y in reversed(ys)], W)
    # windshield and the long fastback rear window, across the roof between the pillars
    strip(-0.064, BANNER[0], lambda y: 0.0, lambda y: roof(y) - 0.003)   # up to the windshield banner
    strip(-0.198, -0.262, lambda y: 0.0, lambda y: roof(y) - 0.006)
    # side windows: a long door window and a small quarter window, from the pillar outward (the bottom edge comes
    # from the edge of the zone)
    def taper(y):
        return 0.0065 + 0.012 * max(0.0, (y + 0.094) / 0.030) ** 2 + 0.012 * max(0.0, (-0.236 - y) / 0.030) ** 2
    strip(-0.070, -0.176, lambda y: roof(y) + taper(y), lambda y: 0.100)
    strip(-0.186, -0.246, lambda y: roof(y) + taper(y), lambda y: 0.100)
    im = a.im.getchannel('A')
    im = im.filter(F.GaussianBlur(0.0026 * K * SS)).point(lambda v: 255 if v > 127 else 0)   # rounded corners ~3 mm
    r = int(0.0016 * K * SS)
    frame = im.resize((im.size[0] // SS, im.size[1] // SS)).filter(F.MaxFilter(2 * (r // SS) + 1)).resize(im.size)
    out = Image.merge('RGB', (im, frame, Image.new('L', im.size, 0)))
    return out.resize((2048, 1024), Image.LANCZOS)

def bleed(im):
    """Spreads the color of the stickers into the transparent pixels around them (the loader filters the picture;
    without it the edges would turn toward the color stored under alpha 0)."""
    rgb = im.convert('RGB'); alpha = im.getchannel('A')
    spread = Image.composite(rgb, Image.new('RGB', im.size, (128, 128, 128)), alpha)
    for _ in range(4):
        spread = Image.composite(rgb, spread.filter(F.BoxBlur(3)), alpha)
    out = spread.convert('RGBA'); out.putalpha(alpha)
    return out

WINDOWS_OUT = out_path(MANIFEST['windows'])
windows().save(WINDOWS_OUT, optimize=True, compress_level=9)

def atlas():
    at = Image.new('RGBA', (ATLAS_W, ATLAS_H), (0, 0, 0, 0))
    at.paste(side(False), (0, 0))
    at.paste(side(True), (0, 512))
    at.paste(top(), (0, 1024))
    at.paste(front(), (0, 2048))
    at.paste(rear(), (1024, 2048))
    return at

OUT = out_path(LIVERY['file'])
bleed(atlas()).save(OUT, optimize=True, compress_level=9)
print('atlas', OUT)

# Numbers 1-10 for a race (SPEC.md 6.3): cutouts of the number plate, drawn by the same code as the default number,
# that the loader lays over it. Column = number 1-10, rows = left side, right side (mirrored), roof.
TILE = 224
NUM_CX_SIDE, NUM_CX_TOP = round(u_of(SIDE_NUM[0]) * K), round(u_of(TOP_NUM) * K)
NUM_CY_SIDE, NUM_CY_TOP = round((BOX_H - SIDE_NUM[1]) * K), round(BOX_W / 2 * K)
def tile_box(cx, cy): return (cx - TILE // 2, cy - TILE // 2, cx + TILE // 2, cy + TILE // 2)
NUMBERS = LIVERY['numbers']
for name, calc, want in (('side', tile_box(NUM_CX_SIDE, NUM_CY_SIDE)[:2], NUMBERS['side']),
                         ('top', tile_box(NUM_CX_TOP, NUM_CY_TOP)[:2], NUMBERS['top'])):
    if list(calc) != list(want):
        sys.exit(f'ERROR: the position of the number tile "{name}" computed by the generator is {list(calc)}, car.json has {list(want)}. '
                 f'Change "numbers.{name}" in {os.path.join(PKG, "car.json")} to {list(calc)}.')
# mask of the cutout: the plate 1.5 px larger on every side
plate_mask = Image.new('L', (TILE * SS, TILE * SS), 0)
half = (PLATE / 2 * K + 1.5) * SS
ImageDraw.Draw(plate_mask).rounded_rectangle((TILE * SS / 2 - half, TILE * SS / 2 - half, TILE * SS / 2 + half, TILE * SS / 2 + half),
                                             radius=0.006 * K * SS, fill=255)
plate_mask = plate_mask.resize((TILE, TILE), Image.LANCZOS)
nums = Image.new('RGBA', (TILE * 10, TILE * 3), (0, 0, 0, 0))
for n in range(1, 11):
    NUMBER = str(n)
    for row, (im, cx, cy) in enumerate(((side(False), NUM_CX_SIDE, NUM_CY_SIDE), (side(True), NUM_CX_SIDE, NUM_CY_SIDE), (top(), NUM_CX_TOP, NUM_CY_TOP))):
        tile = im.crop(tile_box(cx, cy))
        tile.putalpha(ImageChops.multiply(tile.getchannel('A'), plate_mask))
        nums.paste(tile, ((n - 1) * TILE, row * TILE))
NUMS_OUT = out_path(NUMBERS['atlas'])
bleed(nums).save(NUMS_OUT, optimize=True, compress_level=9)
print('numbers', NUMS_OUT)

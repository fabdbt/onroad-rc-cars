"""Generates the decal atlas of the GT notchback (livery, numbers, lights, grille) and the window mask.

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

Livery "Fluo chevron": a deep royal blue base that darkens toward the sills; a fluorescent yellow chevron that runs
from the front bumper up the fender to the foot of the windshield and on over the hood to the nose; a white band
under it; on the doors a white band that rises toward the rear over a fluorescent yellow wedge above the black sill,
and runs on over the rear wheel to the tail; a thin yellow line along the bottom of the side windows and the roof
rails; a large yellow race number with a black outline straight on the doors and the roof; a black hood panel with
vents; a wide single grille with a yellow frame, angular headlights, a yellow front lip, a light bar at the rear,
small neutral stickers and a windshield banner.
The design is original; it shows no real brand, team, sponsor or driver.
"""
import sys, os, json
from PIL import Image, ImageDraw, ImageFont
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
BLUE = (34, 40, 126, 255)       # deep royal blue base
BLUE_DEEP = (12, 16, 60, 255)    # the base near the sills and the panel gaps
YELLOW = (198, 240, 22, 255)    # fluorescent yellow
YELLOW_DARK = (150, 168, 10, 255)
WHITE, BLACK, DARK = (240, 240, 246, 255), (10, 10, 12, 255), (34, 36, 42, 255)
NUMBER = '46'
NUM_SIZE = 0.0310               # font height of the race number [m]
NUM_BOX = (0.0440, 0.0320)      # the area around the number that a number tile replaces [m] (the tile is 0.0459 m)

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
    def rrect(self, c, half_w, half_h, radius, col):
        x, y = self.px(c); half_w *= K * SS; half_h *= K * SS; radius *= K * SS
        self.d.rounded_rectangle((x - half_w, y - half_h, x + half_w, y + half_h), radius=radius, fill=col)
    def vgradient(self, h0, h1, col0, col1):
        """Vertical gradient over the whole width: col0 at the height h0 and below, col1 at h1 and above."""
        for row in range(self.im.size[1]):
            h = self.h - (row + 0.5) / (K * SS)
            t = min(1.0, max(0.0, (h - h0) / (h1 - h0)))
            self.d.line([(0, row), (self.im.size[0], row)], fill=tuple(round(a + (b - a) * t) for a, b in zip(col0, col1)))
    def text(self, c, s, size_m, col, weight=b'Black', angle=0.0, italic=0.0, stroke=0.0, stroke_col=BLACK):
        """Text centered at c, font height size_m; always readable (only the position is mirrored)."""
        f = font(size_m * K, weight)
        sw = round(stroke * K * SS)
        l, t, r, b = f.getbbox(s, stroke_width=sw)
        pad = int(size_m * K * SS)
        tmp = Image.new('RGBA', (r - l + 2 * pad, b - t + 2 * pad), (0, 0, 0, 0))
        ImageDraw.Draw(tmp).text((pad - l, pad - t), s, font=f, fill=col, stroke_width=sw, stroke_fill=stroke_col)
        if italic:   # slant to the right
            tmp = tmp.transform(tmp.size, Image.AFFINE, (1, italic, -italic * tmp.size[1] / 2, 0, 1, 0), Image.BICUBIC)
        if angle:
            tmp = tmp.rotate(angle, expand=True, resample=Image.BICUBIC)
        x, y = self.px(c)
        self.im.alpha_composite(tmp, (int(x - tmp.size[0] / 2), int(y - tmp.size[1] / 2)))
    def done(self, flip=False):
        im = self.im.resize((self.im.size[0] // SS, self.im.size[1] // SS), Image.LANCZOS)
        return im.transpose(Image.FLIP_LEFT_RIGHT) if flip else im

def u_of(y_car):                # position along the car (y in model coordinates, forward positive) -> meters from the left edge
    return BOX_FRONT - y_car

def number(a, c, angle=0.0):
    """Race number NUMBER at c: fluorescent yellow with a black outline and a dark drop shadow, straight on the paint."""
    off = 0.0009
    sx, sy = (off, -off) if not angle else (-off, -off)
    a.text((c[0] + sx, c[1] + sy), NUMBER, NUM_SIZE, BLUE_DEEP, angle=angle, italic=0.14, stroke=0.0008, stroke_col=BLUE_DEEP)
    a.text(c, NUMBER, NUM_SIZE, YELLOW, angle=angle, italic=0.14, stroke=0.0007, stroke_col=BLACK)

def sticker(a, c, w, h, bg, text, fg, size, weight=b'Bold'):
    """Small rectangular sticker with a short neutral text, centered at c (canvas meters)."""
    a.rrect(c, w / 2, h / 2, 0.0008, bg)
    a.text(c, text, size, fg, weight)

def rect(a, y0, y1, h0, h1, col):
    """Rectangle between y0 and y1 (model y, front -> rear) and the heights h0, h1 (side) or offsets (top)."""
    a.poly([(u_of(y0), h0), (u_of(y1), h0), (u_of(y1), h1), (u_of(y0), h1)], col)

def P(pts):
    """Points given as (y_car, height or offset) -> canvas points."""
    return [(u_of(y), h) for y, h in pts]

def lerp_line(p0, p1, y):
    """Height of the straight line through p0 and p1 (each (y_car, h)) at y."""
    return p0[1] + (p1[1] - p0[1]) * (y - p0[0]) / (p1[0] - p0[0])

# beltline: the bottom of the side windows (H_SHOULDER of make_body.py, where the side view meets the top view)
BELT = [(-0.046, 0.0815), (-0.060, 0.0800), (-0.130, 0.0800), (-0.210, 0.0870), (-0.250, 0.0935)]

# --- side, from the front: a yellow front lip; the chevron (yellow stripe over a white band) from the bumper up the
# fender to the foot of the windshield; a vent behind the front wheel; on the doors the number over a white band that
# rises toward the rear above a yellow wedge; the white band runs on over the rear wheel to the tail; a thin yellow
# line under the side windows; a black sill with the side exhaust
SIDE_NUM = (-0.122, 0.0560)     # (y_car, height) of the center of the side number
DOOR = (-0.062, -0.180)         # front and rear edge of the door (model y)
CHEV = ((0.088, 0.017), (-0.048, 0.0790))   # lower edge of the yellow chevron stripe, front and rear end
BAND_LO = ((-0.026, 0.0235), (-0.205, 0.0440))   # lower edge of the white door band, front and rear
def side(mirror):
    a = Art(BOX_LEN, BOX_H, mirror)
    a.vgradient(0.012, 0.070, BLUE_DEEP, BLUE)
    # the chevron: a white band under a yellow stripe, from the bumper to the foot of the windshield
    (y0, h0), (y1, h1) = CHEV
    a.poly(P([(y0, h0 - 0.0085), (y1 + 0.004, h1 - 0.0110), (y1, h1 - 0.0055), (y0, h0 - 0.0015)]), WHITE)
    a.poly(P([(y0, h0), (y1, h1), (y1 - 0.004, h1 + 0.0030), (y0, h0 + 0.0060)]), YELLOW)
    # yellow front lip above the splitter
    a.poly(P([(0.090, 0.0095), (0.034, 0.0095), (0.040, 0.0150), (0.090, 0.0165)]), YELLOW)
    # white door band: rises toward the rear, then runs over the rear wheel arch up to the tail
    lo0, lo1 = BAND_LO
    a.poly(P([lo0, lo1, (-0.218, 0.0590), (-0.250, 0.0730), (-0.300, 0.0745), (-0.335, 0.0760),
              (-0.335, 0.0840), (-0.296, 0.0815), (-0.250, 0.0800), (-0.214, 0.0690), (-0.200, 0.0545),
              (lo0[0], lo0[1] + 0.0085)]), WHITE)
    # yellow wedge between the sill and the white band, its rear end cut at a slant before the rear wheel
    ga = 0.0016                  # blue gap between the wedge and the white band
    a.poly(P([(-0.034, 0.0120), (-0.214, 0.0120), (-0.214, 0.0300), (-0.203, lerp_line(lo0, lo1, -0.203) - ga),
              (-0.034, lerp_line(lo0, lo1, -0.034) - ga)]), YELLOW)
    # thin yellow line along the bottom of the side windows, from the foot of the windshield to the rear pillar
    a.poly(P(BELT) + P([(y, h - 0.0028) for y, h in reversed(BELT)]), YELLOW)
    # door lines (panel gaps) and the handle
    for y in DOOR:
        rect(a, y + 0.0004, y - 0.0004, 0.0125, 0.079, BLUE_DEEP)
    rect(a, -0.163, -0.175, 0.0680, 0.0705, BLUE_DEEP)
    # vent behind the front wheel: black opening with slanted slats
    a.poly([(u_of(-0.036), 0.040), (u_of(-0.056), 0.040), (u_of(-0.064), 0.064), (u_of(-0.046), 0.064)], BLACK)
    for k in range(4):
        h0 = 0.044 + k * 0.005
        h1 = h0 + 0.0012
        a.poly([(u_of(-0.037 - (h0 - 0.040) * 0.38), h0), (u_of(-0.055 - (h0 - 0.040) * 0.38), h0),
                (u_of(-0.055 - (h1 - 0.040) * 0.38), h1), (u_of(-0.037 - (h1 - 0.040) * 0.38), h1)], DARK)
    # black sill, the side exhaust under the door
    rect(a, -0.030, -0.222, 0.0, 0.0120, BLACK)
    a.circle((u_of(-0.192), 0.0068), 0.0040, (60, 62, 68, 255))
    a.circle((u_of(-0.192), 0.0068), 0.0028, (6, 6, 8, 255))
    # the race number on the door, on the white band
    number(a, (u_of(SIDE_NUM[0]), SIDE_NUM[1]))
    # neutral lettering: name on the rear door above the band, class on the front fender, small stickers
    a.text((u_of(-0.190), 0.0640), 'ONROAD', 0.0090, WHITE, italic=0.15)
    a.text((u_of(-0.190), 0.0520), 'RC SIMULATOR', 0.0036, YELLOW, b'Bold', italic=0.15)
    a.text((u_of(-0.050), 0.0300), 'GT 1/10', 0.0036, BLUE_DEEP, b'Bold')
    sticker(a, (u_of(0.006), 0.0745), 0.0140, 0.0050, WHITE, 'TC10', BLACK, 0.0036)
    sticker(a, (u_of(-0.084), 0.0380), 0.0140, 0.0045, BLACK, 'ONROAD', YELLOW, 0.0028)
    sticker(a, (u_of(-0.304), 0.0450), 0.0140, 0.0050, BLACK, 'SPEC 1', WHITE, 0.0032)
    return a.done(flip=mirror)

# --- top: the chevron arms run from the foot of the windshield forward over the hood to the nose; a black hood panel
# with two vents between them; yellow bumper corners; the number on the roof; yellow roof rails; a banner at the top
# of the windshield; a yellow lip on the trunk
TOP_NUM = -0.140                # y_car of the roof number (on the roof, between windshield and rear window)
BANNER = (-0.094, -0.108)       # the top of the windshield that the window mask leaves painted
ROOF_PTS = [(-0.252, 0.040), (-0.205, 0.053), (-0.150, 0.057), (-0.100, 0.055), (-0.054, 0.049)]   # CAB_ROOF from make_body.py
def roof(y):
    for (y0, v0), (y1, v1) in zip(ROOF_PTS, ROOF_PTS[1:]):
        if y0 <= y <= y1: return v0 + (v1 - v0) * (y - y0) / (y1 - y0)
    return ROOF_PTS[0][1] if y < ROOF_PTS[0][0] else ROOF_PTS[-1][1]
def top():
    a = Art(BOX_LEN, BOX_W)
    m = BOX_W / 2                # car axis
    for s in (1, -1):
        def T(pts): return [(u_of(y), m + s * x) for y, x in pts]
        # chevron arm: from the foot of the windshield at the fender forward to the nose, a white band outside it
        a.poly(T([(-0.050, 0.079), (0.075, 0.019), (0.077, 0.024), (-0.047, 0.085)]), WHITE)
        a.poly(T([(-0.050, 0.070), (0.072, 0.010), (0.075, 0.019), (-0.050, 0.079)]), YELLOW)
        # yellow corners of the bumper ahead of the front wheels
        a.poly(T([(0.092, 0.050), (0.056, 0.070), (0.050, 0.106), (0.092, 0.106)]), YELLOW)
        # yellow roof rail along the top edge of the side windows
        ys = [-0.070 - k * 0.004 for k in range(41)]
        a.poly(T([(y, roof(y) + 0.0006) for y in ys] + [(y, roof(y) + 0.0032) for y in reversed(ys)]), YELLOW)
        # louvres on the front fender tops over the wheels
        for k in range(6):
            y = 0.012 - k * 0.0062
            a.poly(T([(y, 0.084), (y - 0.0034, 0.084), (y - 0.0034, 0.098), (y, 0.098)]), BLACK)
    # black hood panel between the chevron arms, with two vents
    a.poly([(u_of(0.040), m - 0.024), (u_of(0.040), m + 0.024), (u_of(-0.044), m + 0.050), (u_of(-0.044), m - 0.050)], BLACK)
    for s in (1, -1):
        a.poly([(u_of(0.030), m + s * 0.006), (u_of(0.030), m + s * 0.019), (u_of(0.004), m + s * 0.026), (u_of(0.004), m + s * 0.008)], DARK)
        for k in range(5):
            y = 0.027 - k * 0.005
            a.poly([(u_of(y), m + s * 0.007), (u_of(y), m + s * 0.022), (u_of(y - 0.0012), m + s * 0.022), (u_of(y - 0.0012), m + s * 0.007)], (64, 66, 74, 255))
    # lettering on the hood panel, readable from the front
    a.text((u_of(-0.026), m), 'ONROAD', 0.0100, YELLOW, angle=-90, italic=0.12)
    a.text((u_of(-0.038), m), 'GT 1/10', 0.0050, WHITE, b'Bold', angle=-90)
    # windshield banner, readable from the front
    rect(a, BANNER[0], BANNER[1], m - 0.060, m + 0.060, (8, 10, 30, 255))
    a.text((u_of((BANNER[0] + BANNER[1]) / 2), m + 0.014), 'ONROAD', 0.0066, YELLOW, angle=-90, italic=0.15)
    a.text((u_of((BANNER[0] + BANNER[1]) / 2), m - 0.020), 'RC', 0.0066, WHITE, angle=-90, italic=0.15)
    # number on the roof, readable from behind (the top edge of the glyphs toward the nose)
    number(a, (u_of(TOP_NUM), m), angle=90)
    # trunk: a yellow lip at the rear edge, small lettering
    rect(a, -0.309, -0.316, m - 0.090, m + 0.090, YELLOW)
    a.text((u_of(-0.285), m), 'ONROAD RC', 0.0060, WHITE, angle=90, italic=0.15)
    return a.done()

def front():
    a = Art(BOX_W, BOX_H)
    m = BOX_W / 2
    a.vgradient(0.010, 0.050, BLUE_DEEP, BLUE)
    rect_h = lambda x0, x1, h0, h1, col: a.poly([(x0, h0), (x1, h0), (x1, h1), (x0, h1)], col)
    for s in (1, -1):            # white swoosh rising toward the corners, the chevron's start
        a.poly([(m + s * 0.050, 0.0120), (m + s * 0.105, 0.0240), (m + s * 0.105, 0.0310), (m + s * 0.056, 0.0170)], WHITE)
        a.poly([(m + s * 0.060, 0.0185), (m + s * 0.105, 0.0330), (m + s * 0.105, 0.0390), (m + s * 0.066, 0.0230)], YELLOW)
    # one wide hexagonal grille with a yellow frame and horizontal bars
    g_out = [(m - 0.050, 0.0400), (m + 0.050, 0.0400), (m + 0.056, 0.0280), (m + 0.044, 0.0120), (m - 0.044, 0.0120), (m - 0.056, 0.0280)]
    g_in = [(m - 0.0475, 0.0380), (m + 0.0475, 0.0380), (m + 0.0530, 0.0280), (m + 0.0425, 0.0140), (m - 0.0425, 0.0140), (m - 0.0530, 0.0280)]
    a.poly(g_out, YELLOW)
    a.poly(g_in, BLACK)
    for k in range(7):
        h = 0.0160 + k * 0.0031
        a.poly([(m - 0.052, h), (m + 0.052, h), (m + 0.052, h + 0.0010), (m - 0.052, h + 0.0010)], (52, 54, 62, 255))
    a.poly(g_out[:2] + [(m + 0.0475, 0.0380), (m - 0.0475, 0.0380)], YELLOW)   # top edge of the frame drawn over the bars
    a.poly([(m - 0.060, 0.0120), (m - 0.0425, 0.0140), (m - 0.0530, 0.0280), (m - 0.0565, 0.0280), (m - 0.0445, 0.0120)], YELLOW)
    a.poly([(m + 0.060, 0.0120), (m + 0.0425, 0.0140), (m + 0.0530, 0.0280), (m + 0.0565, 0.0280), (m + 0.0445, 0.0120)], YELLOW)
    rect_h(m - 0.105, m + 0.105, 0.0, 0.0090, BLACK)                         # bottom edge above the splitter
    rect_h(m - 0.105, m + 0.105, 0.0090, 0.0118, YELLOW)                     # yellow front lip
    for s in (1, -1):            # angular headlights high on the fenders: LED eyebrow, two projectors
        def Hd(pts, col): a.poly([(m + s * x, h) for x, h in pts], col)
        Hd([(0.058, 0.0400), (0.098, 0.0420), (0.104, 0.0520), (0.084, 0.0528), (0.060, 0.0470)], BLACK)
        Hd([(0.062, 0.0410), (0.095, 0.0428), (0.100, 0.0508), (0.084, 0.0515), (0.064, 0.0462)], (22, 24, 32, 255))
        Hd([(0.064, 0.0466), (0.084, 0.0512), (0.100, 0.0507), (0.0995, 0.0495), (0.084, 0.0499), (0.065, 0.0455)],
           (236, 242, 252, 255))                                                                   # LED eyebrow
        for k in range(2):
            a.circle((m + s * (0.074 + k * 0.012), 0.0444 + k * 0.0006), 0.0026, (60, 64, 76, 255))
            a.circle((m + s * (0.074 + k * 0.012), 0.0444 + k * 0.0006), 0.0018, (214, 222, 238, 255))
    return a.done()

def rear():
    a = Art(BOX_W, BOX_H)
    m = BOX_W / 2
    a.vgradient(0.050, 0.090, BLUE_DEEP, BLUE)
    a.poly([(0.0, 0.0), (BOX_W, 0.0), (BOX_W, 0.050), (0.0, 0.050)], BLACK)   # black bottom edge of the tail above the diffuser
    for s in (1, -1):            # white corners: the end of the door band
        a.poly([(m + s * 0.080, 0.0760), (m + s * 0.105, 0.0760), (m + s * 0.105, 0.0840), (m + s * 0.084, 0.0830)], WHITE)
    a.poly([(m - 0.092, 0.0880), (m + 0.092, 0.0880), (m + 0.092, 0.0910), (m - 0.092, 0.0910)], YELLOW)   # yellow lip under the trunk edge
    # a full-width light bar with brighter ends
    a.poly([(m - 0.090, 0.0680), (m + 0.090, 0.0680), (m + 0.091, 0.0740), (m - 0.091, 0.0740)], DARK)
    a.poly([(m - 0.088, 0.0695), (m + 0.088, 0.0695), (m + 0.088, 0.0725), (m - 0.088, 0.0725)], (150, 12, 12, 255))
    for s in (1, -1):
        a.poly([(m + s * 0.060, 0.0692), (m + s * 0.088, 0.0692), (m + s * 0.089, 0.0730), (m + s * 0.060, 0.0730)], (235, 26, 20, 255))
        a.circle((m + s * 0.030, 0.0440), 0.0030, (225, 22, 18, 255))   # rain lights
    a.text((m, 0.0600), 'ONROAD RC', 0.0064, WHITE, italic=0.15)
    return a.done()

def windows():
    """Window mask in the top view (same coordinates as the top livery): channel R = glass, G = glass + dark frame
    (SPEC.md 6.4). The loader projects it vertically onto the cabin zone; the outlines have rounded corners (blur and threshold)."""
    a = Art(BOX_LEN, BOX_W, base=(0, 0, 0, 0))
    m = BOX_W / 2
    W = (255, 255, 255, 255)
    def strip(y0, y1, inner, outer, n=24):
        """Strip between y0 and y1 (front -> rear), on the sides from inner(y) to outer(y), on both sides."""
        ys = [y0 + (y1 - y0) * k / n for k in range(n + 1)]
        for sgn in (1, -1):
            a.poly([(u_of(y), m + sgn * inner(y)) for y in ys] + [(u_of(y), m + sgn * outer(y)) for y in reversed(ys)], W)
    # windshield and the steep rear window, across the roof between the pillars
    strip(-0.060, BANNER[0], lambda y: 0.0, lambda y: roof(y) - 0.003)   # up to the windshield banner
    strip(-0.180, -0.240, lambda y: 0.0, lambda y: roof(y) - 0.006)
    # side windows: a long door window and a small quarter window, from the pillar outward (the bottom edge comes
    # from the edge of the zone)
    def taper(y):
        return 0.0065 + 0.012 * max(0.0, (y + 0.084) / 0.024) ** 2 + 0.012 * max(0.0, (-0.222 - y) / 0.022) ** 2
    strip(-0.064, -0.170, lambda y: roof(y) + taper(y), lambda y: 0.100)
    strip(-0.178, -0.240, lambda y: roof(y) + taper(y), lambda y: 0.100)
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

# Numbers 1-10 for a race (SPEC.md 6.3): the area around the default number, drawn by the same code with another
# number, that the loader lays over it. Column = number 1-10, rows = left side, right side (mirrored), roof.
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
def num_mask(w, h):
    """Mask of the cutout: a rounded rectangle w x h [m] around the number, with soft edges."""
    mk = Image.new('L', (TILE * SS, TILE * SS), 0)
    hw, hh = w / 2 * K * SS, h / 2 * K * SS
    ImageDraw.Draw(mk).rounded_rectangle((TILE * SS / 2 - hw, TILE * SS / 2 - hh, TILE * SS / 2 + hw, TILE * SS / 2 + hh),
                                         radius=0.004 * K * SS, fill=255)
    return mk.resize((TILE, TILE), Image.LANCZOS)
masks = (num_mask(*NUM_BOX), num_mask(*NUM_BOX), num_mask(NUM_BOX[1], NUM_BOX[0]))   # the roof number is turned by 90 degrees
nums = Image.new('RGBA', (TILE * 10, TILE * 3), (0, 0, 0, 0))
for n in range(1, 11):
    NUMBER = str(n)
    for row, (im, cx, cy) in enumerate(((side(False), NUM_CX_SIDE, NUM_CY_SIDE), (side(True), NUM_CX_SIDE, NUM_CY_SIDE), (top(), NUM_CX_TOP, NUM_CY_TOP))):
        tile = im.crop(tile_box(cx, cy))
        tile.putalpha(masks[row])
        nums.paste(tile, ((n - 1) * TILE, row * TILE))
NUMS_OUT = out_path(NUMBERS['atlas'])
# no bleed here: each tile keeps the full colors of the livery under its transparent border, so that filtering and
# mipmaps blend the edge of the cutout only with the same colors (the cutout has no plate that would hide a seam)
nums.save(NUMS_OUT, optimize=True, compress_level=9)
print('numbers', NUMS_OUT)

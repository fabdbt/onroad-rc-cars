"""Generates the body and the wheel (glTF) of the 1/10 touring car hatchback test package.

Run:  Blender -b -P make_body.py -- <package dir> [preview.png | -] [mesh parameter] [output dir]
  e.g. Blender -b -P make_body.py -- $PWD/.. - 14
The wheelbase, half track (preview), wheel radius and width, and ground height are read from the class file
<package dir>/../../classes/<class>.json (the class id comes from car.json). The files are written under the names
from the manifest (models.body, models.wheel: body.glb, wheel.glb) into the package dir, or into the output dir
when one is given.
Coordinates in Blender: X right, Y forward, Z up (the glTF export converts them to the axes of the standard,
see SPEC.md section 2).
Origin = center of the front axle at wheel-center height.
The materials Paint, Glass, Black, Tire, Rim, and Nut are roles that the loader replaces with its own materials
(SPEC.md 5.2); the livery, the lights, and the grille are decals from the atlas (make_livery.py, SPEC.md 6.1 and 6.2)
that the loader projects from the side, top, front, and rear. The spoiler has a second Paint material that Blender
names Paint.001 (the role is taken from the prefix). The chassis materials (Carbon, Alu, Anod, ...) stay as exported
in the glTF. Node names follow SPEC.md 5.3; the window mask is described in SPEC.md 6.4.
Preview: <preview>_side/_front/_rear/_top.png (side and top are orthographic, 1 px of the side view = 0.377 mm).

Objects of the body file:
  Shell      painted shell (materials Paint and Glass), identity transform
  Spoiler    small roof spoiler (material Paint.001), identity transform
  Mirrors    empty node with an offset, the parent of MirrorL and MirrorR (material Black); the mirrors keep their
             own object locations, so the glTF has translations on an unpainted mesh and on its parent (SPEC.md 5.4)
  Chassis    hardware under the shell (hidden on ghost cars, SPEC.md 5.3)

The mesh parameter is an integer n (default 14) that sets the number of lengthwise stations of the loft
(46 + n mod 7) and nudges the half width by n x 10 um. A different value gives a slightly different tessellation
of the same shape. The default reproduces the published model.

Shape: a hot hatch with a short, high, round nose, a fairly upright windshield, a long almost flat roof that runs
far back, a sloped tailgate with a rear window, a small roof spoiler in body color, door mirrors, and no rear wing.

The livery that goes with this body (make_livery.py) is an original design; it shows no real brand.
"""
import bpy, bmesh, math, sys, bisect
from mathutils import Vector
from mathutils.bvhtree import BVHTree

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
import os, json
if not argv:
    sys.exit('ERROR: missing package dir (Blender -b -P make_body.py -- <package dir> [preview.png | -] [mesh parameter] [output dir])')
PKG = argv[0]
PREVIEW = argv[1] if len(argv) > 1 and argv[1] != '-' else None
OUT = argv[3] if len(argv) > 3 else PKG
os.makedirs(OUT, exist_ok=True)
MANIFEST = json.load(open(os.path.join(PKG, 'car.json'), encoding='utf-8'))
CLASS = json.load(open(os.path.join(PKG, '..', '..', 'classes', MANIFEST['class'] + '.json'), encoding='utf-8'))
BODY_FILE = MANIFEST['models']['body']
WHEEL_FILE = MANIFEST['models']['wheel']

WHEELBASE = CLASS['wheelbase']
HALF_TRACK = CLASS['half_track']
GROUND = CLASS['ground']          # z of the ground (the wheel center is at 0)
# argv[2]: mesh parameter n (integer, default 14): the number of lengthwise stations of the loft is 46 + n mod 7
# and the half width is nudged by n x 10 um; a different value gives a slightly different tessellation of the
# same shape
MESH_PARAM = int(argv[2]) if len(argv) > 2 else 14
HALF_W = 0.0970 + 1e-5 * MESH_PARAM   # half width across the fenders
NOSE, TAIL = 0.074, -0.305

for o in list(bpy.data.objects):
    bpy.data.objects.remove(o)

def mat(name, rgb, metal=0.0, rough=0.4, alpha=1.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes.get('Principled BSDF')
    b.inputs['Base Color'].default_value = (*rgb, 1)
    b.inputs['Metallic'].default_value = metal
    b.inputs['Roughness'].default_value = rough
    b.inputs['Alpha'].default_value = alpha
    m.diffuse_color = (*rgb, 1)     # color for the preview (Workbench)
    return m

M = {n: mat(n, *a) for n, a in {
    'Paint': ((0.85, 0.06, 0.05), 0.0, 0.25),
    'Glass': ((0.02, 0.02, 0.03), 0.0, 0.05), 'Black': ((0.02, 0.02, 0.02), 0.0, 0.6),
    'Tire': ((0.03, 0.03, 0.03), 0.0, 0.85), 'Rim': ((0.9, 0.9, 0.88), 0.6, 0.3),
    'Nut': ((0.9, 0.35, 0.05), 1.0, 0.35),
    # chassis under the body (visible through the wheel arches, the windows, and from behind)
    'Carbon': ((0.008, 0.008, 0.009), 0.0, 0.7), 'Alu': ((0.75, 0.76, 0.78), 1.0, 0.35),
    'Anod': ((0.9, 0.35, 0.05), 1.0, 0.35), 'Spring': ((0.12, 0.12, 0.14), 0.3, 0.45),
    'Battery': ((0.05, 0.05, 0.06), 0.0, 0.45), 'BatLabel': ((0.2, 0.2, 0.22), 0.0, 0.5),
    'MotorCan': ((0.09, 0.09, 0.1), 0.8, 0.4), 'Gear': ((0.8, 0.8, 0.75), 0.0, 0.6),
    'Foam': ((0.012, 0.012, 0.012), 0.0, 1.0)}.items()}
# a second paint material for the spoiler: Blender gives the name Paint.001, the loader reads the role from the prefix
M['Paint.001'] = mat('Paint', (0.85, 0.06, 0.05), 0.0, 0.25)
assert M['Paint.001'].name == 'Paint.001'

def smoothstep(a, b, x):
    t = min(1.0, max(0.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)

def curve(pts):
    """Smooth curve without overshoot (monotone cubic) through the points (y, value) -> function of y."""
    pts = sorted(pts)
    ys, vs = [p[0] for p in pts], [p[1] for p in pts]
    d = [(vs[i + 1] - vs[i]) / (ys[i + 1] - ys[i]) for i in range(len(pts) - 1)]
    m = [d[0]] + [0.0] * (len(pts) - 2) + [d[-1]]
    for i in range(1, len(pts) - 1):
        if d[i - 1] * d[i] > 0:
            h0, h1 = ys[i] - ys[i - 1], ys[i + 1] - ys[i]
            w1, w2 = 2 * h1 + h0, h1 + 2 * h0
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    def f(y):
        if y <= ys[0]: return vs[0]
        if y >= ys[-1]: return vs[-1]
        i = bisect.bisect_right(ys, y) - 1
        h = ys[i + 1] - ys[i]; t = (y - ys[i]) / h
        return ((2 * t ** 3 - 3 * t ** 2 + 1) * vs[i] + (t ** 3 - 2 * t ** 2 + t) * h * m[i]
                + (-2 * t ** 3 + 3 * t ** 2) * vs[i + 1] + (t ** 3 - t ** 2) * h * m[i + 1])
    return f

# --- side and center along the length (y): heights above the ground [m] ---
H_BOTTOM = curve([(TAIL, 0.019), (-0.296, 0.0125), (-0.284, 0.0102), (0.050, 0.0102), (0.064, 0.0125), (NOSE, 0.0165)])
H_CREASE = curve([(TAIL, 0.052), (-0.285, 0.052), (-0.232, 0.053), (-0.100, 0.048), (0.0, 0.041),
                  (0.040, 0.036), (NOSE, 0.031)])                          # character line = widest place
H_SHOULDER = curve([(TAIL, 0.075), (-0.290, 0.077), (-0.255, 0.079), (-0.200, 0.075), (-0.100, 0.072), (0.0, 0.072),
                    (0.030, 0.070), (0.055, 0.062), (NOSE, 0.048)])        # fender edge / beltline, almost level
# hood, a fairly upright windshield (about 48 degrees), a long almost flat roof, a tailgate sloped by 41-45 degrees
H_CENTER = curve([(TAIL, 0.077), (-0.296, 0.079), (-0.276, 0.0845), (-0.255, 0.1030), (-0.234, 0.1240),
                  (-0.215, 0.1285), (-0.190, 0.1295), (-0.120, 0.1300), (-0.075, 0.1290), (-0.058, 0.1280),
                  (-0.044, 0.1235), (-0.030, 0.1090), (-0.010, 0.0875), (0.006, 0.0680), (0.025, 0.0655),
                  (0.040, 0.0640), (0.050, 0.0625), (0.066, 0.0575), (NOSE, 0.051)])
# window bottom and roof edge (half widths); the roof edge goes into make_livery.py (window mask) as well
CAB_BASE = curve([(-0.285, 0.058), (-0.250, 0.070), (-0.200, 0.075), (-0.100, 0.075), (-0.040, 0.074), (0.004, 0.068)])
ROOF_PTS = [(-0.285, 0.030), (-0.240, 0.044), (-0.200, 0.052), (-0.100, 0.054), (-0.050, 0.050), (0.004, 0.044)]
CAB_ROOF = curve(ROOF_PTS)

def canopy(y):           # 0 hood/tail, 1 cabin
    return smoothstep(0.008, -0.030, y) * (1 - smoothstep(-0.232, -0.286, y))

def bump(y, c, half=0.07):
    u = (y - c) / half
    return max(0.0, 1 - u * u) ** 2

WAIST = 0.005            # how much narrower the body is between the axles than across the fenders

def door(y):             # 1 on the doors between the arches (pressed-in side), 0 at the fenders
    return smoothstep(-0.035, -0.080, y) * (1 - smoothstep(-0.165, -0.210, y))

def plan_w(y):           # plan view at the character line: round nose, soft fenders, rounded tail
    w = HALF_W - WAIST + WAIST * max(bump(y, 0.0, 0.075), bump(y, -WHEELBASE, 0.075))
    if y > 0.026:
        t = min(1.0, (y - 0.026) / (NOSE - 0.026)); w *= (1 - (0.97 * t) ** 2.3) ** (1 / 2.3)     # ends in a flat nose face, not in a point
    if y < -0.280:
        t = min(1.0, (-0.280 - y) / (-0.280 - TAIL)); w *= (1 - (0.97 * t) ** 3) ** (1 / 3)     # ends in a flat tail face
    return w

def scoop(y):            # recess of the rocker panel below the character line between the arches
    return 0.006 * smoothstep(-0.030, -0.075, y) * (1 - smoothstep(-0.175, -0.212, y))

def profile(y):
    """Half of the cross-section profile (x>=0), 10 points from the bottom edge of the side to the roof center."""
    w = plan_w(y)
    s = min(1.0, w / (HALF_W - WAIST))       # toward the ends the offsets shrink to zero
    hb, hc, hs, hm = H_BOTTOM(y), H_CREASE(y), H_SHOULDER(y), H_CENTER(y)
    g = canopy(y)
    side = [
        (max(0.0, w - (scoop(y) + 0.005) * s), hb),         # 0 bottom edge (rocker panel)
        (max(0.0, w - (scoop(y) + 0.001) * s), hb + 0.4 * (hc - hb)),   # 1 rocker panel
        (w, hc),                                             # 2 character line
        (max(0.0, w - (0.0025 + 0.0040 * door(y)) * s), hs - 0.010),   # 3 upper side: on the doors pressed in below the beltline edge
        (max(0.0, w - 0.0075 * s), hs),                      # 4 fender edge / beltline
    ]
    # hood and tail: shoulder (5), slope to the center (6, 7, 8), center (9)
    hood = [(0.80 * w, hs + 0.0015 * s), (0.62 * w, hs + 0.30 * (hm - hs)), (0.44 * w, hs + 0.80 * (hm - hs)),
            (0.25 * w, hm + 0.0008 * s), (0.0, hm)]
    # cabin: bottom of the window (5), bulged side window (6), top edge of the window (7), roof rail (8), center (9)
    cb, cr = CAB_BASE(y), CAB_ROOF(y)
    cab = [(cb, hs + 0.002), (cb - 0.40 * (cb - cr) + 0.003, hs + 0.55 * (hm - hs)), (cr + 0.0045, hm - 0.0080),
           (cr, hm - 0.0050), (0.0, hm)]
    inner = [(a[0] + g * (b[0] - a[0]), a[1] + g * (b[1] - a[1])) for a, b in zip(hood, cab)]
    return [(x, GROUND + h) for x, h in side + inner]

def stations():
    ys = [NOSE - (NOSE - 0.026) * (1 - math.cos(math.pi / 2 * k / 9)) for k in range(9)]   # dense at the nose
    n = 46 + MESH_PARAM % 7                                # step ~6.5 mm
    ys += [0.026 - (0.026 + 0.280) * k / n for k in range(n)]
    ys += [-0.280 + (-0.280 - TAIL) * -math.sin(math.pi / 2 * k / 8) for k in range(1, 9)]   # dense at the tail
    return sorted(set(round(y, 6) for y in ys), reverse=True)

STATIONS = stations()
SHELL_MATERIALS = ['Paint', 'Glass']

def face_material(col, y):
    """Material of the strip col (0 = rocker panel ... 8 = roof center) between the stations centered at y."""
    # the cabin (strips 5-8) is a single zone: where there is glass and where there is paint (roof, pillars) is
    # decided by the window mask from make_livery.py (SPEC.md 6.4); the lower edge of a side window is the edge
    # of this zone, so it follows the lower edge of strip 5
    if col >= 5 and 0.002 > y > -0.288: return 'Glass'
    return 'Paint'                                                              # lights and grille = decals from the atlas

def build_body():
    bm = bmesh.new()
    rows = []
    for y in STATIONS:
        prof = profile(y)
        half = [bm.verts.new((x, y, z)) for x, z in prof]
        mirr = [bm.verts.new((-x, y, z)) for x, z in reversed(prof[:-1])]
        rows.append(half + mirr)          # 19 points from the right across the center to the left
    n = len(rows[0])
    for i in range(len(rows) - 1):
        yc = (STATIONS[i] + STATIONS[i + 1]) / 2
        for j in range(n - 1):
            col = j if j < 9 else n - 2 - j   # symmetric strip index 0..8
            f = bm.faces.new((rows[i][j], rows[i][j + 1], rows[i + 1][j + 1], rows[i + 1][j]))
            f.material_index = SHELL_MATERIALS.index(face_material(col, yc))
    # flat faces close the loft at the nose and at the tail (a pinch to a point made degenerate faces and shading artifacts)
    cap_nose = bm.faces.new(rows[0][::-1]); cap_tail = bm.faces.new(rows[-1])
    for f in (cap_nose, cap_tail):
        f.material_index = SHELL_MATERIALS.index('Paint')
    # sharp lines (crease for subdivision): character line, fender edge, bottom of the windows, roof edge
    crease = bm.edges.layers.float.get('crease_edge') or bm.edges.layers.float.new('crease_edge')
    for i in range(len(rows) - 1):
        yc = (STATIONS[i] + STATIONS[i + 1]) / 2
        for j, c in ((2, 0.75 * smoothstep(0.03, -0.04, yc) * (1 - smoothstep(-0.22, -0.26, yc))),
                     (4, 0.45), (5, 0.6 * canopy(yc)), (7, 0.5 * canopy(yc))):
            for jj in (j, n - 1 - j):
                e = bm.edges.get((rows[i][jj], rows[i + 1][jj]))
                if e and c > 0.01: e[crease] = c
    for cap in (rows[0], rows[-1]):                                  # keep the end faces flat
        for k in range(len(cap) - 1):
            e = bm.edges.get((cap[k], cap[k + 1]))
            if e: e[crease] = 0.3
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    # normals: all faces have the same vertex order (row i -> i+1, column j -> j+1), so it is enough to flip the
    # whole shell at once, judged by the roof. Estimating "outward from the axis" per face failed in the valley of
    # the hood (the slope to the fender points toward the center) and solidify then pushed the shell outward.
    roof = max(bm.faces, key=lambda f: f.calc_center_median().z)
    if roof.normal.z < 0:
        bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
    bm.normal_update()
    me = bpy.data.meshes.new('Shell')
    bm.to_mesh(me)
    for name in SHELL_MATERIALS:
        me.materials.append(M[name])
    ob = bpy.data.objects.new('Shell', me)
    bpy.context.collection.objects.link(ob)
    for p in me.polygons:
        p.use_smooth = True
    sub = ob.modifiers.new('sub', 'SUBSURF'); sub.levels = 2; sub.render_levels = 2
    # thickness of the polycarbonate shell before the cutouts: a boolean on a closed solid is reliable
    so = ob.modifiers.new('shell', 'SOLIDIFY'); so.thickness = 0.0008; so.offset = -1; so.use_rim = True
    for k, ya in enumerate((0.0, -WHEELBASE)):                    # wheel arches
        bpy.ops.mesh.primitive_cylinder_add(radius=0.0357, depth=0.07, vertices=48,
                                            location=(0, ya, 0.0), rotation=(0, math.pi / 2, 0))
        cyl = bpy.context.active_object; cyl.name = f'arch{k}'
        for side in (1, -1):
            c = cyl.copy(); c.data = cyl.data.copy(); c.location.x = side * 0.097   # from x = 0.062 outward (the hood inside stays)
            bpy.context.collection.objects.link(c); c.hide_render = True; c.hide_viewport = True
            bo = ob.modifiers.new(f'arch{k}{side}', 'BOOLEAN'); bo.operation = 'DIFFERENCE'; bo.object = c
            bo.solver = 'FLOAT'     # the EXACT solver made a false seam across the hood in the reference body
        bpy.data.objects.remove(cyl)
    return ob

SHELL = build_body()
bpy.context.view_layer.update()
SHELL_TREE = BVHTree.FromObject(SHELL, bpy.context.evaluated_depsgraph_get())

def shell_top(x, y):
    """Height (z) of the outer surface of the finished shell at (x, y) seen from above, or None."""
    hit = SHELL_TREE.ray_cast(Vector((x, y, 0.3)), Vector((0, 0, -1)))
    return hit[0].z if hit[0] is not None else None

def shell_inner(x, y):
    """Height (z) of the inner surface of the finished shell at (x, y): the second hit of a ray from above."""
    top = shell_top(x, y)
    if top is None: return None
    hit = SHELL_TREE.ray_cast(Vector((x, y, top - 0.0002)), Vector((0, 0, -1)))
    return hit[0].z if hit[0] is not None else None

def plate(name, outline, z0, z1, material, axis='z'):
    """Plate from an outline (list of 2D points) extruded between z0 and z1 along the axis ('z': outline x,y; 'x': outline y,z; 'y': outline x,z)."""
    bm = bmesh.new()
    def v(p, d):   # 'y': outline x,z
        return (p[0], p[1], d) if axis == 'z' else (d, p[0], p[1]) if axis == 'x' else (p[0], d, p[1])
    lo = [bm.verts.new(v(p, z0)) for p in outline]
    hi = [bm.verts.new(v(p, z1)) for p in outline]
    bm.faces.new(lo[::-1]); bm.faces.new(hi)
    for i in range(len(outline)):
        k = (i + 1) % len(outline)
        bm.faces.new((lo[i], lo[k], hi[k], hi[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name); bm.to_mesh(me); me.materials.append(M[material])
    o = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(o)
    return o

def finish(bm, name, material, smooth=False):
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(M[material])
    o = bpy.data.objects.new(name, me); bpy.context.collection.objects.link(o)
    for p in me.polygons: p.use_smooth = smooth
    return o

def box(name, center, size, material):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((center[0] + v.co.x * size[0], center[1] + v.co.y * size[1], center[2] + v.co.z * size[2]))
    return finish(bm, name, material)

def cyl(name, p0, p1, r, material, n=20, r1=None):
    """Cylinder (or truncated cone) between the points p0 and p1."""
    p0, p1 = Vector(p0), Vector(p1)
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=n, radius1=r, radius2=r if r1 is None else r1, depth=(p1 - p0).length)
    rot = (p1 - p0).to_track_quat('Z', 'Y').to_matrix().to_4x4()
    for v in bm.verts:
        v.co = (p0 + p1) / 2 + rot @ v.co
    return finish(bm, name, material, smooth=True)

POSTS = ((0.034, 0.028), (0.026, -0.288))       # body posts (x, y): under the hood and under the tail deck

def build_chassis():
    """Simplified touring car chassis: carbon deck, foam bumper, shock towers, shocks, arms, driveshafts, battery
    along the left side, motor with a pinion at the right rear, speed controller, servo, and body posts with
    clips. Visual only - the physics knows nothing about it. The posts end just below the inner surface of the
    shell and the towers stay below it (both are measured on the finished shell)."""
    P = []
    zc = GROUND + 0.0062                      # bottom of the deck above the carpet
    out = [(0.030, 0.040), (0.044, 0.012), (0.044, -0.270), (0.032, -0.296)]
    P.append(plate('Deck', out + [(-x, y) for x, y in reversed(out)], zc, zc + 0.0022, 'Carbon'))
    P.append(plate('TopDeck', [(0.007, -0.012), (0.007, -0.250), (-0.007, -0.250), (-0.007, -0.012)],
                   zc + 0.030, zc + 0.032, 'Carbon'))
    ys = [0.030 + (NOSE - 0.012 - 0.030) * k / 12 for k in range(13)]          # the foam bumper follows the nose
    right = [(plan_w(y) * 0.86, y) for y in ys]
    P.append(plate('Bumper', [(0.0, 0.030)] + right + [(-x, y) for x, y in reversed(right)], zc + 0.002, zc + 0.020, 'Foam'))
    tower_top = {}
    for k, ya in enumerate((0.0, -WHEELBASE)):
        fr = 1 if k == 0 else -1
        yt = ya + fr * 0.014                                                    # shock tower in front of / behind the axle
        # the tower must stay under the shell: the top is 3 mm below the lowest inner surface across its width
        limit = min(shell_inner(x / 1000.0, yt) for x in range(-50, 51, 5)) - 0.003
        th = min(0.026 if k == 0 else 0.036, limit)
        tower_top[k] = th
        tower = [(-0.046, th), (0.046, th), (0.050, th - 0.010), (0.026, -0.006), (-0.026, -0.006), (-0.050, th - 0.010)]
        P.append(plate(f'Tower{k}', tower, yt - 0.0015, yt + 0.0015, 'Carbon', axis='y'))
        P.append(box(f'Bulk{k}', (0, ya, zc + 0.012), (0.050, 0.030, 0.020), 'Black'))
        for sx in (1, -1):
            P.append(box(f'Arm{k}{sx}', (sx * 0.048, ya, -0.014), (0.050, 0.030, 0.005), 'Black'))
            P.append(cyl(f'Shaft{k}{sx}', (sx * 0.022, ya, 0), (sx * 0.070, ya, 0), 0.0022, 'Alu', 10))
            lo, hi = Vector((sx * 0.060, yt - fr * 0.004, -0.012)), Vector((sx * 0.041, yt - fr * 0.004, th - 0.005))
            P.append(cyl(f'Shock{k}{sx}', lo, hi, 0.0048, 'MotorCan', 14))
            P.append(cyl(f'Spring{k}{sx}', lo + (hi - lo) * 0.12, lo + (hi - lo) * 0.72, 0.0068, 'Spring', 14))
    print('CHASSIS tower tops above the ground: front %.4f rear %.4f' % (tower_top[0] - GROUND, tower_top[1] - GROUND))
    # electronics: battery on the left, motor at the right rear, the speed controller and the servo in front of it
    P.append(box('Battery', (-0.0245, -0.128, zc + 0.0022 + 0.0115), (0.047, 0.138, 0.023), 'Battery'))
    P.append(box('BatLabel', (-0.0245, -0.128, zc + 0.0022 + 0.0232), (0.036, 0.090, 0.0006), 'BatLabel'))
    P.append(cyl('Motor', (0.008, -0.196, zc + 0.022), (0.060, -0.196, zc + 0.022), 0.018, 'MotorCan', 28))
    P.append(cyl('MotorEnd', (0.060, -0.196, zc + 0.022), (0.064, -0.196, zc + 0.022), 0.0165, 'Alu', 28))
    P.append(cyl('Spur', (0.002, -0.222, zc + 0.026), (0.005, -0.222, zc + 0.026), 0.023, 'Gear', 36))
    P.append(box('Esc', (0.026, -0.128, zc + 0.012), (0.034, 0.036, 0.019), 'Black'))
    P.append(box('EscFan', (0.026, -0.128, zc + 0.024), (0.026, 0.026, 0.006), 'Alu'))
    P.append(box('Servo', (0.022, -0.052, zc + 0.014), (0.021, 0.041, 0.024), 'Black'))
    P.append(box('Receiver', (0.026, -0.090, zc + 0.008), (0.026, 0.024, 0.012), 'Anod'))
    for x, y in POSTS:                                                          # body posts with clips
        for sx in (1, -1):
            inner = shell_inner(x, y)
            top = inner - 0.0012                                                # ends just below the inner surface
            print('POST (%.3f, %.3f): shell outer %.4f inner %.4f, post top %.4f (above the ground %.4f)'
                  % (x, y, shell_top(x, y), inner, top, top - GROUND))
            P.append(cyl(f'Post{y:.2f}{sx}', (sx * x, y, zc), (sx * x, y, top), 0.0028, 'Black', 12))
            P.append(cyl(f'Clip{y:.2f}{sx}', (sx * x - 0.008, y, top - 0.0028), (sx * x + 0.008, y, top - 0.0028),
                         0.0007, 'Alu', 6))
    bpy.ops.object.select_all(action='DESELECT')
    for o in P: o.select_set(True)
    bpy.context.view_layer.objects.active = P[0]
    bpy.ops.object.join()
    ch = bpy.context.active_object; ch.name = 'Chassis'; ch.data.name = 'Chassis'
    return ch

def build_spoiler():
    """Small lip at the end of the roof: a wedge in body color (the second Paint material) with identity transform."""
    y0, y1 = -0.2200, -0.2400
    half = 0.0410
    # bottom: 1 mm below the lowest roof surface under the footprint, so that the spoiler sits on the roof
    low = min(shell_top(x / 1000.0, y / 1000.0) for x in (-41, 0, 41) for y in (-220, -226) if shell_top(x / 1000.0, y / 1000.0) is not None)
    zb = low - 0.0030
    zt = GROUND + 0.1338
    # the leading edge is a ramp that rises out of the roof, so the spoiler has no forward-facing face (such a face above the
    # livery window height takes the top row of the front region of the atlas, SPEC.md 6.2); the ramp belongs to the top view
    prof = [(y0, zb), (y0, low - 0.0005), (-0.2370, zt), (y1, zt - 0.0010), (y1, zt - 0.0040), (-0.2300, zb + 0.0005)]
    print('SPOILER bottom %.4f top %.4f above the ground' % (zb - GROUND, zt - GROUND))
    return plate('Spoiler', prof, -half, half, 'Paint.001', axis='x')

MIRROR_PARENT = (0.0, -0.018, GROUND + 0.080)      # offset of the empty node that carries both mirrors
MIRROR_LOCAL = (0.0875, 0.0, 0.0)                  # position of a mirror relative to that node (x mirrored)

def build_mirrors():
    """Two door mirrors (role Black) as children of an empty node. Neither the mirrors nor the node have their transform
    applied, so the glTF has translations on them (allowed for unpainted meshes, SPEC.md 5.4)."""
    empty = bpy.data.objects.new('Mirrors', None)
    empty.empty_display_type = 'PLAIN_AXES'; empty.empty_display_size = 0.01
    empty.location = MIRROR_PARENT
    bpy.context.collection.objects.link(empty)
    objs = [empty]
    for sx, name in ((1, 'MirrorR'), (-1, 'MirrorL')):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=6, radius=1.0)
        for v in bm.verts:
            v.co = Vector((v.co.x * 0.0055, v.co.y * 0.0105, v.co.z * 0.0052))
        stalk = bmesh.ops.create_cube(bm, size=1.0)['verts']
        for v in stalk:
            v.co = Vector((-0.0025 + v.co.x * 0.0035, v.co.y * 0.007, -0.0045 + v.co.z * 0.0090))
        for v in bm.verts:
            v.co.x *= sx
        if sx < 0:                                                # mirrored coordinates: turn the faces around again
            bmesh.ops.reverse_faces(bm, faces=list(bm.faces))
        bmesh.ops.triangulate(bm, faces=bm.faces[:])             # fixed triangles, so that the export order does not depend on tessellation
        o = finish(bm, name, 'Black', smooth=True)
        o.parent = empty                                          # no inverse matrix: the location is relative to the node
        o.location = (sx * MIRROR_LOCAL[0], MIRROR_LOCAL[1], MIRROR_LOCAL[2])
        objs.append(o)
    return objs

def build_wheel():
    """Touring car wheel: a tire with a round profile on a white deep-dish solid disc with a raised lip, a bead, and a large nut."""
    R, RIM, W = CLASS['wheel_radius'], 0.0252, CLASS['wheel_width']
    def spin(name, pts, material):
        bm = bmesh.new()
        vs = [bm.verts.new((x, 0, r)) for x, r in pts]
        es = [bm.edges.new((vs[i], vs[i + 1])) for i in range(len(vs) - 1)]
        bmesh.ops.spin(bm, geom=vs + es, cent=(0, 0, 0), axis=(1, 0, 0), angle=2 * math.pi, steps=48, use_duplicate=False)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        return finish(bm, name, material, smooth=True)
    prof = []
    for k in range(21):    # superellipse: rounder tread than the reference, sidewall down to the rim
        a = math.pi * k / 20
        c = math.cos(a)
        prof.append((-W / 2 * math.copysign(abs(c) ** 0.55, c), RIM - 0.0006 + (R - RIM + 0.0006) * math.sin(a) ** 0.6))
    parts = [spin('Tire', prof, 'Tire')]
    # disc: the outer side of the wheel = -X (outward for left wheels). Deep dish: a raised lip at the outer edge,
    # a steep wall down to a flat disc far inside the barrel, a small bead on the disc, a stepped hub
    disk = [(0.0120, RIM), (-0.0120, RIM), (-0.0127, RIM + 0.0010), (-0.0115, RIM + 0.0013), (-0.0108, RIM - 0.0006),
            (-0.0098, 0.0222), (-0.0035, 0.0188), (-0.0030, 0.0150), (-0.0040, 0.0148), (-0.0040, 0.0132),
            (-0.0030, 0.0130), (-0.0030, 0.0090), (-0.0052, 0.0088), (-0.0052, 0.0)]
    parts.append(spin('Rim', disk, 'Rim'))
    bpy.ops.mesh.primitive_cylinder_add(radius=0.0052, depth=0.0050, vertices=6, location=(-0.0052 - 0.0025, 0, 0), rotation=(0, math.pi / 2, 0))
    nut = bpy.context.active_object; nut.name = 'Nut'; nut.data.materials.append(M['Nut']); parts.append(nut)
    return parts

def export(objs, name):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs: o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.export_scene.gltf(filepath=f'{OUT}/{name}', export_format='GLB', use_selection=True,
                              export_apply=True, export_yup=True)

spoiler = build_spoiler()
chassis = build_chassis()
mirrors = build_mirrors()
export([SHELL, spoiler, chassis] + mirrors, BODY_FILE)
wheel = build_wheel()
export(wheel, WHEEL_FILE)

if PREVIEW:   # preview to check the shape: <preview>_side/_front/_rear/_top.png
    for o in wheel: o.hide_render = True
    for ya in (0.0, -WHEELBASE):
        for side in (1, -1):
            for o in wheel:
                c = o.copy(); c.data = o.data; bpy.context.collection.objects.link(c)
                c.hide_render = False; c.location = Vector((side * HALF_TRACK + o.location.x * (-side), ya + o.location.y, o.location.z))
                if side < 0: c.rotation_euler.z += math.pi
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    bpy.context.scene.camera = cam
    bpy.ops.object.light_add(type='SUN', rotation=(0.6, 0.2, 0.8)); bpy.context.active_object.data.energy = 4
    bpy.ops.mesh.primitive_plane_add(size=3, location=(0, 0, GROUND))
    sc = bpy.context.scene
    sc.render.engine = 'BLENDER_WORKBENCH'
    sc.display.shading.light = 'STUDIO'; sc.display.shading.color_type = 'MATERIAL'
    sc.display.shading.show_shadows = True; sc.display.shading.show_cavity = True
    base = PREVIEW[:-4] if PREVIEW.endswith('.png') else PREVIEW
    views = {   # side view from the left, orthographic (0.377 mm/px, front axle at x = 293 px, bottom edge of the side at y = 492 px)
        'side': dict(loc=(-1.0, -0.1157, GROUND + 0.0824), ortho=0.4524, rot=(math.pi / 2, 0, -math.pi / 2), res=(1200, 600)),
        'front': dict(loc=(-0.42, 0.36, 0.16), look=(0, -0.12, -0.005), res=(1200, 700)),
        'rear': dict(loc=(0.40, -0.60, 0.20), look=(0, -0.12, 0.0), res=(1200, 700)),
        'top': dict(loc=(0, -0.12, 1.0), ortho=0.50, rot=(0, 0, 0), res=(700, 1000)),
    }
    for name, v in views.items():
        cam.location = v['loc']
        if 'ortho' in v:
            cam.data.type = 'ORTHO'; cam.data.ortho_scale = v['ortho']; cam.rotation_euler = v['rot']
        else:
            cam.data.type = 'PERSP'; cam.data.lens = 55
            cam.rotation_euler = (Vector(v['look']) - cam.location).to_track_quat('-Z', 'Y').to_euler()
        sc.render.resolution_x, sc.render.resolution_y = v['res']
        sc.render.filepath = f'{base}_{name}.png'
        bpy.ops.render.render(write_still=True)

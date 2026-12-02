## A car built from a package (see car_pack.gd): the body and four wheels from glTF, the role materials and the
## paint shader with the livery projection of SPEC section 6. The frame of the node is the center of the front axle
## at wheel-center height, -Z forward (SPEC section 2). The host game moves the node and the four wheel pivots
## (`wheels`) and adds whatever else it needs (ghost material, shadow, palettes).
class_name CarModel
extends Node3D

## Paint of the lexan body with the livery: the sticker atlas (SPEC 6.1) is projected in model coordinates by the
## face normal: from the top, front, rear, otherwise from the side (the right side has its own row with readable text).
## Transparent places of the atlas show the paint color. Seen from the inside (through the windows) the shell is
## dark, like the base coat. The window of the projection, the ground, the number tile positions and the center of
## the shell are uniforms taken from the package and its class (see _set_pack).
## The cabin zone (material Glass) uses the same shader with the window mask (windows.png, seen from above,
## projected vertically): where the mask is white there is smoked see-through glass, elsewhere paint with the
## livery (roof, pillars), so the windows have round corners.
const PAINT_SHADER := """
shader_type spatial;
render_mode cull_disabled/*MODE*/;
uniform vec3 paint : source_color = vec3(0.82, 0.05, 0.04);
uniform sampler2D livery : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform sampler2D windows : filter_linear_mipmap, repeat_disable;
uniform sampler2D numtex : source_color, filter_linear_mipmap_anisotropic, repeat_disable;
uniform int race_num = -1;     // race number 1-10 over the number printed in the livery (sides, roof); -1 = livery as painted
uniform float box_front = 0.09;    // projection window of the livery (livery_box of the class): start ahead of the front axle [m]
uniform float box_width = 0.21;    // width of the window (symmetric about the car axis)
// length, width and height of the window as reciprocals: the compiler turns a division by a constant into a multiplication,
// a division by a uniform it does not (difference in the last bit, up to 4/255 on hundreds of pixels); multiplying by the
// reciprocal gives the same picture as the constants
uniform float inv_length = 2.38095238;   // 1 / length of the window (0.42 m)
uniform float inv_width = 4.76190476;    // 1 / width of the window (0.21 m)
uniform float inv_height = 9.52380952;   // 1 / height of the window above the ground (0.105 m)
uniform float ground = -0.033;     // height of the ground in model coordinates
uniform vec2 num_top = vec2(956.0, 400.0);    // top-left corner of the number tile in the atlas row: roof
uniform vec2 num_side = vec2(1205.0, 176.0);  // ... side
uniform vec3 shell_center = vec3(0.0, -0.005, 0.13);  // point the normals of the inside of the shell point to
varying vec3 mp;
varying vec3 mn;
void vertex() {
	mp = VERTEX;
	mn = NORMAL;
}
void fragment() {
	vec3 n = normalize(mn);
	float s = clamp((box_front + mp.z) * inv_length, 0.001, 0.999);      // from the nose backwards
	float h = clamp(1.0 - (mp.y - ground) * inv_height, 0.002, 0.998);   // height above the ground, picture top to bottom
	vec2 uv;
	vec2 apx = vec2(0.0);          // position in the atlas in px within the row (side / roof) for race numbers
	vec2 org = vec2(0.0);          // start of the number tile in the same frame (num_side, num_top from car.json)
	float nrow = 0.0;              // row in numbers.png: 0 left side, 1 right side, 2 roof
	float nin = 1.0;               // 0 = this surface carries no number (nose, tail)
	if (n.y > 0.55) {
		float vy = clamp((0.5 * box_width - mp.x) * inv_width, 0.001, 0.999);
		uv = vec2(s, (1024.0 + 1024.0 * vy) / 2560.0);
		apx = vec2(s * 2048.0, 1024.0 * vy);
		org = num_top;
		nrow = 2.0;
	} else if (n.z < -0.5) {
		nin = 0.0;
		uv = vec2(0.5 * clamp((0.5 * box_width - mp.x) * inv_width, 0.002, 0.998), (2048.0 + 512.0 * h) / 2560.0);
	} else if (n.z > 0.5) {
		nin = 0.0;
		uv = vec2(0.5 + 0.5 * clamp((mp.x + 0.5 * box_width) * inv_width, 0.002, 0.998), (2048.0 + 512.0 * h) / 2560.0);
	} else {
		uv = vec2(s, ((mp.x > 0.0 ? 512.0 : 0.0) + 512.0 * h) / 2560.0);
		apx = vec2(s * 2048.0, 512.0 * h);
		org = num_side;
		nrow = mp.x > 0.0 ? 1.0 : 0.0;
	}
	vec4 d = texture(livery, uv);
	if (race_num >= 0) {           // race number: the number tile over the default one (the tile is opaque)
		vec2 l = (apx - org) / 224.0;
		float inb = nin * step(0.0, l.x) * step(l.x, 1.0) * step(0.0, l.y) * step(l.y, 1.0);
		vec4 nt = texture(numtex, vec2((float(race_num) + clamp(l.x, 0.02, 0.98)) / 10.0, (nrow + clamp(l.y, 0.02, 0.98)) / 3.0));
		nt.a *= inb;
		d = vec4(mix(d.rgb, nt.rgb, nt.a), max(d.a, nt.a));
	}
	// inside of the shell (normal points to the car axis): dark base coat without stickers
	bool inside = dot(n, vec3(mp.x - shell_center.x, mp.y - shell_center.y, (mp.z - shell_center.z) * 0.3)) < 0.0;
	ALBEDO = inside ? paint * 0.2 : mix(paint, d.rgb, d.a);
	ROUGHNESS = 0.22;
	CLEARCOAT = 1.0;
	CLEARCOAT_ROUGHNESS = 0.05;
	/*GLASS*/
}
"""

## The package this car is built from.
var pack: CarPack
## The four wheel pivots: 0 front left, 1 front right, 2 rear left, 3 rear right. Odd = right side (the wheel model
## is turned by 180 degrees about Y so the disc faces outwards, SPEC 5.6). They are children of this node; the host
## sets their transforms (physics) or calls place_wheels_at_rest().
var wheels: Array[Node3D] = []
## The instanced body scene.
var body: Node3D
var paint_color := Color(0.82, 0.05, 0.04)
var _paint: ShaderMaterial
var _glass: ShaderMaterial
var _number := -1
var _livery_index := 0

## `pack_or_id`: a package id (loaded with CarPack.get_pack, which aborts on a broken package) or a CarPack, for
## example one from CarPack.try_load().
func _init(pack_or_id: Variant = CarPack.DEFAULT_ID) -> void:
	if pack_or_id is CarPack:
		pack = pack_or_id
	else:
		pack = CarPack.get_pack(str(pack_or_id))
	var mats := _materials()
	body = pack.body_scene().instantiate()
	add_child(body)
	_apply_materials(body, mats)
	var wheel_scene: PackedScene = pack.wheel_scene()
	for i in 4:
		var w := Node3D.new()
		w.name = "Wheel%d" % i
		add_child(w)  # the transform is set globally from physics
		var inst: Node3D = wheel_scene.instantiate()
		if i % 2 == 1:
			inst.rotation.y = PI   # right wheels: disc outwards (+x)
		w.add_child(inst)
		_apply_materials(inst, mats)
		wheels.append(w)

func _materials() -> Dictionary:
	var sh := Shader.new()
	sh.code = PAINT_SHADER
	var paint := ShaderMaterial.new()
	paint.shader = sh
	paint.set_shader_parameter("paint", paint_color)
	paint.set_shader_parameter("livery", pack.livery_texture())
	paint.set_shader_parameter("numtex", pack.numbers_texture())
	_set_pack(paint)
	var gsh := Shader.new()                  # cabin zone: paint + windows by the mask
	gsh.code = PAINT_SHADER.replace("/*MODE*/", ", depth_prepass_alpha").replace("/*GLASS*/", """
	vec2 wm = texture(windows, vec2(s, clamp((0.5 * box_width - mp.x) * inv_width, 0.001, 0.999))).rg;
	float g = wm.r;
	ALBEDO = mix(ALBEDO, vec3(0.004), wm.g);          // dark frame around the glass
	ALBEDO = mix(ALBEDO, vec3(0.002, 0.0024, 0.003), g);
	ROUGHNESS = mix(0.22, 0.12, g);
	SPECULAR = mix(0.5, 0.35, g);
	CLEARCOAT = 1.0 - g;
	ALPHA = mix(1.0, 0.84, g);""")
	_glass = ShaderMaterial.new()
	_glass.shader = gsh
	_glass.set_shader_parameter("paint", paint_color)
	_glass.set_shader_parameter("livery", pack.livery_texture())
	_glass.set_shader_parameter("numtex", pack.numbers_texture())
	_glass.set_shader_parameter("windows", pack.windows_texture())
	_set_pack(_glass)
	var paint2 := StandardMaterial3D.new()   # wing mounts: white plastic
	paint2.albedo_color = Color(0.95, 0.95, 0.97)
	paint2.roughness = 0.35
	var black := StandardMaterial3D.new()
	black.albedo_color = Color(0.03, 0.03, 0.035)
	black.roughness = 0.75                   # matte plastic and window frames (glossy reflected the hall gray)
	var tire := StandardMaterial3D.new()
	tire.albedo_color = Color(0.045, 0.045, 0.05)
	tire.roughness = 0.88
	var rim := StandardMaterial3D.new()      # solid white plastic disc
	rim.albedo_color = Color(0.93, 0.93, 0.92)
	rim.roughness = 0.38
	rim.cull_mode = BaseMaterial3D.CULL_DISABLED
	var nut := StandardMaterial3D.new()      # anodized wheel nut
	nut.albedo_color = Color(0.9, 0.36, 0.06)
	nut.metallic = 1.0
	nut.roughness = 0.35
	_paint = paint
	return {"Paint": paint, "Paint2": paint2, "Glass": _glass, "Black": black, "Tire": tire, "Rim": rim, "Nut": nut}

## Passes the livery window, the ground, the number tile positions and the shell center of the package and its
## class to the shader.
func _set_pack(m: ShaderMaterial) -> void:
	var box := pack.livery_box()
	m.set_shader_parameter("box_front", float(box["front"]))
	m.set_shader_parameter("box_width", float(box["width"]))
	m.set_shader_parameter("inv_length", 1.0 / float(box["length"]))
	m.set_shader_parameter("inv_width", 1.0 / float(box["width"]))
	m.set_shader_parameter("inv_height", 1.0 / float(box["height"]))
	m.set_shader_parameter("ground", pack.ground())
	m.set_shader_parameter("num_top", pack.number_top())
	m.set_shader_parameter("num_side", pack.number_side())
	m.set_shader_parameter("shell_center", pack.shell_center())

## Replaces the glTF materials by the role materials (SPEC 5.2): the longest role name that is a prefix of the
## material name wins (Paint2 before Paint; Blender's ".001" suffix is harmless).
func _apply_materials(root: Node, mats: Dictionary) -> void:
	for n in root.find_children("*", "MeshInstance3D", true, false):
		var mi := n as MeshInstance3D
		for s in mi.mesh.get_surface_count():
			var m := mi.mesh.surface_get_material(s)
			var key := m.resource_name if m else ""
			var best := ""
			for k in mats:
				if key.begins_with(k) and k.length() > best.length():
					best = k
			if best != "":
				mi.set_surface_override_material(s, mats[best])

## Paint color of the shell (Paint and Glass).
func set_paint_color(c: Color) -> void:
	paint_color = c
	_paint.set_shader_parameter("paint", paint_color)
	_glass.set_shader_parameter("paint", paint_color)

## Race number on the body (sides and roof): 1-10; anything else (0, -1) = the default number of the livery.
## Only a material parameter, no per-frame work; the numbers texture is shared by all cars.
func set_number(n: int) -> void:
	_number = n if n >= 1 and n <= 10 else -1
	if _paint == null:
		return
	_paint.set_shader_parameter("race_num", _number - 1 if _number > 0 else -1)
	_glass.set_shader_parameter("race_num", _number - 1 if _number > 0 else -1)

func number() -> int:
	return _number

## Switches to livery `i` of the package (livery texture, numbers atlas and the two tile positions). Livery 0 is
## used at start.
func set_livery(i: int) -> void:
	if i < 0 or i >= pack.livery_count():
		push_error("CarModel: package %s has no livery %d" % [pack.id, i])
		return
	_livery_index = i
	for m in [_paint, _glass]:
		m.set_shader_parameter("livery", pack.livery_texture(i))
		m.set_shader_parameter("numtex", pack.numbers_texture(i))
		m.set_shader_parameter("num_top", pack.number_top(i))
		m.set_shader_parameter("num_side", pack.number_side(i))

func livery() -> int:
	return _livery_index

## All mesh instances of the body and the wheels.
func mesh_instances() -> Array[MeshInstance3D]:
	var out: Array[MeshInstance3D] = []
	for n in find_children("*", "MeshInstance3D", true, false):
		out.append(n as MeshInstance3D)
	return out

## The mesh instances under nodes whose name starts with `Chassis` (the hardware under the shell, SPEC 5.3).
func chassis_meshes() -> Array[MeshInstance3D]:
	var out: Array[MeshInstance3D] = []
	for mi in mesh_instances():
		var n: Node = mi
		while n != null and n != self:
			if n.name.begins_with("Chassis"):
				out.append(mi)
				break
			n = n.get_parent()
	return out

## Puts the four wheel pivots where the class has its wheels, relative to the model (x = -/+ half track, z = 0 at the
## front axle and wheelbase at the rear axle), for viewers and screenshots.
func place_wheels_at_rest() -> void:
	for i in 4:
		var x := pack.half_track() if i % 2 == 1 else -pack.half_track()
		wheels[i].transform = Transform3D(Basis(), Vector3(x, 0.0, 0.0 if i < 2 else pack.wheelbase()))

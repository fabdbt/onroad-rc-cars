## Car package loader: reads a package manifest (cars/<id>/car.json) and its class file (classes/<class>.json),
## and gives access to the dimensions, the numbers and the resources (models, textures) they name.
## The class fixes the dimensions (wheelbase, track, wheels, footprint, livery window); the package holds the shape
## and the look (models, liveries, window mask, race number positions). See SPEC.md of the module.
##
## Coordinates of the models: SPEC section 2 (glTF convention: +X to the car's right, +Y up, -Z forward; origin of
## the body at the center of the front axle at wheel-center height; lengths in meters).
##
## The module root (the folder that holds `cars/` and `classes/`) is the parent of the folder of this script, so the
## module can be mounted anywhere under res://. `set_root()` overrides it.
##
## Two ways to load:
## - `try_load()` / `try_class()` never abort: on any problem they return null / an empty Dictionary and set
##   `last_error` (a message with the file path). Use them for packages that may be broken (user-supplied).
## - `get_pack()` / `car_class()` are the cached loaders for packages shipped with the application: on a problem
##   they call push_error and OS.crash with the message, because a game with wrong dimensions would feed a
##   different input to its physics. No silent defaults.
## Unknown keys are ignored: the validator (tools/validate.py) is strict, the loader is lenient.
##
## Packages outside the project (the player's own cars): `add_source()` names extra folders whose subfolders are
## packages, `scan()` lists the usable ones and `scan_errors` says why the others were skipped. Such a package is
## not imported by Godot; its models and textures are read from the files at run time (`external` is true) and
## `load_resources()` loads them all at once. See "Packages outside the project" in godot/README.md.
class_name CarPack
extends RefCounted

const DEFAULT_ID := "tc10-reference"
const DEFAULT_CLASS := "tc10"
const NUM_TILE := 224            # size of a race number tile in the numbers atlas [px], constant of the standard
const SPEC := 1                  # spec number this loader understands

# Limits of SPEC 7 that are checked cheaply (file sizes) for packages outside the project.
const MAX_BODY_BYTES := 4 * 1024 * 1024
const MAX_WHEEL_BYTES := 512 * 1024
const MAX_LIVERY_BYTES := 4 * 1024 * 1024
const MAX_NUMBERS_BYTES := 2 * 1024 * 1024
const MAX_WINDOWS_BYTES := 1024 * 1024
const MAX_TOTAL_BYTES := 32 * 1024 * 1024
const NUMBERS_SIZE := Vector2i(2240, 672)   # numbers atlas [px], SPEC 6.3
const WINDOWS_SIZE := Vector2i(2048, 1024)  # window mask [px], SPEC 6.4

## Message of the last failed try_load() / try_class() (with the path of the file), "" after a success.
static var last_error := ""

static var _root := ""           # module root, "" = derive from the location of this script
static var _packs := {}          # id -> CarPack
static var _classes := {}        # class id -> Dictionary
static var _sources := PackedStringArray()   # extra package folders, searched after the module's own cars/

## One message (with the folder path) per package that the last `scan()` skipped.
static var scan_errors := PackedStringArray()

var id := ""
var dir := ""                    # package folder (<root>/cars/<id>)
var manifest := {}
var klass := {}
var _strict := false             # true for packages of the module loaded by get_pack(): a resource that cannot be loaded aborts
## True for a package from a source folder (not imported by Godot): models and textures are read from the files.
var external := false
var _rt := {}                    # external packages: file (relative path) -> loaded Resource, filled once
var _res_error := ""             # external packages: the error of the first load_resources() that failed
var _res_done := false           # external packages: load_resources() has run

# --- module root ---

## The module root: the folder that holds `cars/` and `classes/`. Default: the parent of this script's folder.
static func root() -> String:
	if _root == "":
		var script_path := (CarPack as Script).resource_path
		_root = script_path.get_base_dir().get_base_dir()
	return _root

## Overrides the module root (a folder with `cars/` and `classes/`) and clears the caches.
static func set_root(path: String) -> void:
	_root = path.trim_suffix("/")
	_packs.clear()
	_classes.clear()

## Adds a folder whose subfolders are packages (`user://…` or an absolute path). Packages found there are searched
## after the module's own `cars/` folder, in the order the sources were added. A folder that is already a source
## is ignored. Drops the cached packages from sources.
static func add_source(path: String) -> void:
	var p := path.trim_suffix("/")
	if p.is_empty() or _sources.has(p):
		return
	_sources.append(p)
	_drop_external()

## The extra package folders, in search order.
static func sources() -> PackedStringArray:
	return _sources

static func _drop_external() -> void:
	for k in _packs.keys():
		if (_packs[k] as CarPack).external:
			_packs.erase(k)

## Ids of the usable packages: those of the module's own `cars/` folder first (sorted), then those of each source
## in the order the sources were added (sorted inside). A subfolder counts when it has a `car.json`. A package that
## cannot be used is left out and `scan_errors` gets a message with its folder path: it does not load, its id is
## already taken by an earlier package (the module's own win), or a quick check fails (file sizes, PNG sizes from
## the header, glTF 2.0 header). Never aborts, never decodes an image or a model.
static func scan() -> PackedStringArray:
	scan_errors = PackedStringArray()
	var ids := PackedStringArray()
	var own := "%s/cars" % root()
	var names := DirAccess.get_directories_at(own)
	names.sort()
	for n in names:
		if not FileAccess.file_exists("%s/%s/car.json" % [own, n]):
			continue
		if try_load(n) != null:
			ids.append(n)
		else:
			scan_errors.append(last_error)
	for src in _sources:
		if not DirAccess.dir_exists_absolute(src):   # a missing folder is no error (nothing installed yet)
			continue
		var subs := DirAccess.get_directories_at(src)
		subs.sort()
		for n in subs:
			var folder := "%s/%s" % [src, n]
			if not FileAccess.file_exists(folder + "/car.json"):
				continue
			if ids.has(n):
				scan_errors.append("CarPack: package %s: id \"%s\" is already used by an earlier package" % [folder, n])
				continue
			var p := _try_external(src, n)
			if p == null:
				scan_errors.append(last_error)
				continue
			_packs[n] = p
			ids.append(n)
	return ids

# --- loading ---

## Loads a package without ever aborting: returns null and sets `last_error` on any problem. The module's own
## `cars/<id>/` is tried first, then the sources in order (the first one that loads wins). A package from a source
## has `external` set and gets the quick checks of `scan()`.
static func try_load(pack_id: String = DEFAULT_ID) -> CarPack:
	if _packs.has(pack_id):
		last_error = ""
		return _packs[pack_id]
	var p := CarPack.new()
	var err := ""
	if FileAccess.file_exists("%s/cars/%s/car.json" % [root(), pack_id]) or _sources.is_empty():
		err = p._load(pack_id, "%s/cars/%s" % [root(), pack_id])
		if err != "":
			last_error = err
			return null
		last_error = ""
		_packs[pack_id] = p
		return p
	var first_error := ""
	for src in _sources:
		if not FileAccess.file_exists("%s/%s/car.json" % [src, pack_id]):
			continue
		p = _try_external(src, pack_id)
		if p != null:
			_packs[pack_id] = p
			return p
		if first_error == "":
			first_error = last_error
	if first_error == "":   # not found anywhere: the usual message about the module's own folder
		first_error = p._load(pack_id, "%s/cars/%s" % [root(), pack_id])
	last_error = first_error
	return null

## A package of a source folder: loads it and runs the quick checks. Null and `last_error` on a problem.
static func _try_external(src: String, pack_id: String) -> CarPack:
	var p := CarPack.new()
	p.external = true
	var err := p._load(pack_id, "%s/%s" % [src, pack_id])
	if err == "":
		err = p._quick_check()
	if err != "":
		if not err.contains(p.dir):   # for example a class file of the module: say which package it is about
			err += " (package %s)" % p.dir
		last_error = err
		return null
	last_error = ""
	return p

## Package by id (default tc10-reference), cached. For packages shipped with the application: on a problem it
## prints the message and aborts (see `_fatal`).
static func get_pack(pack_id := DEFAULT_ID) -> CarPack:
	var p := try_load(pack_id)
	if p == null:
		_fatal(last_error)
		return null
	if not p.external:   # a package outside the project never aborts the application
		p._strict = true
	return p

## Class file (for example "tc10") without ever aborting: an empty Dictionary and `last_error` on a problem.
static func try_class(class_id: String = DEFAULT_CLASS) -> Dictionary:
	if _classes.has(class_id):
		last_error = ""
		return _classes[class_id]
	var path := "%s/classes/%s.json" % [root(), class_id]
	var d: Variant = _read_json(path)
	if d is String:
		last_error = d
		return {}
	var err := _check_class(d, path, class_id)
	if err != "":
		last_error = err
		return {}
	last_error = ""
	_classes[class_id] = d
	return d

## Class file, cached. On a problem the application aborts (see `_fatal`).
static func car_class(class_id := DEFAULT_CLASS) -> Dictionary:
	var d := try_class(class_id)
	if d.is_empty():
		_fatal(last_error)
	return d

## A problem in a file shipped with the application: print it and abort.
static func _fatal(msg: String) -> void:
	push_error(msg)
	OS.crash(msg)

# --- checks (each returns "" when fine, otherwise a message with the path) ---

static func _is_num(v: Variant) -> bool:
	return v is float or v is int

static func _is_str(v: Variant) -> bool:
	return v is String and not (v as String).is_empty()

## Array of `n` numbers.
static func _is_nums(v: Variant, n: int) -> bool:
	if not (v is Array) or (v as Array).size() != n:
		return false
	for x in v:
		if not _is_num(x):
			return false
	return true

## Checks `key` of dictionary `d` against `kind`: num, pos (number > 0), str (non-empty string), dict, list
## (non-empty array), nums2, nums3, nums2pos (two numbers > 0).
static func _check(d: Variant, key: String, kind: String, path: String) -> String:
	if not (d is Dictionary) or not (d as Dictionary).has(key):
		return "CarPack: file %s has no key \"%s\"" % [path, key]
	var v: Variant = d[key]
	var ok := true
	var what := ""
	match kind:
		"num":
			ok = _is_num(v)
			what = "a number"
		"pos":
			ok = _is_num(v) and float(v) > 0.0
			what = "a number greater than 0"
		"str":
			ok = _is_str(v)
			what = "a non-empty string"
		"dict":
			ok = v is Dictionary
			what = "an object"
		"list":
			ok = v is Array and not (v as Array).is_empty()
			what = "a non-empty array"
		"nums2":
			ok = _is_nums(v, 2)
			what = "an array of two numbers"
		"nums3":
			ok = _is_nums(v, 3)
			what = "an array of three numbers"
		"nums2pos":
			ok = _is_nums(v, 2) and float(v[0]) > 0.0 and float(v[1]) > 0.0
			what = "an array of two numbers greater than 0"
	if not ok:
		return "CarPack: file %s: key \"%s\" must be %s" % [path, key, what]
	return ""

## First error of a list of [key, kind] pairs, "" if all fine.
static func _check_all(d: Variant, pairs: Array, path: String) -> String:
	for pair in pairs:
		var e := _check(d, pair[0], pair[1], path)
		if e != "":
			return e
	return ""

## A relative path of the manifest: no "..", no absolute path, no drive or scheme.
static func _check_rel(rel: String, key: String, path: String) -> String:
	if rel.is_empty() or rel.begins_with("/") or rel.contains("..") or rel.contains(":") or rel.contains("\\"):
		return "CarPack: file %s: key \"%s\" is not a safe relative path: \"%s\"" % [path, key, rel]
	return ""

## The spec number: must be 1.
static func _check_spec(d: Dictionary, path: String) -> String:
	var e := _check(d, "spec", "num", path)
	if e != "":
		return e
	if float(d["spec"]) != float(SPEC):
		return "CarPack: file %s: spec %s is not supported, this loader reads spec %d" % [path, str(int(d["spec"])) if float(d["spec"]) == floorf(float(d["spec"])) else str(d["spec"]), SPEC]
	return ""

static func _check_class(d: Dictionary, path: String, class_id: String) -> String:
	var e := _check_spec(d, path)
	if e != "":
		return e
	e = _check(d, "id", "str", path)
	if e != "":
		return e
	if str(d["id"]) != class_id:
		return "CarPack: file %s has id \"%s\", expected \"%s\"" % [path, d["id"], class_id]
	e = _check_all(d, [["wheelbase", "pos"], ["half_track", "pos"], ["wheel_radius", "pos"], ["wheel_width", "pos"],
			["ground", "num"], ["footprint", "dict"], ["livery_box", "dict"], ["livery_atlas", "nums2pos"]], path)
	if e != "":
		return e
	e = _check_all(d["footprint"], [["length", "pos"], ["width", "pos"]], path + " (footprint)")
	if e != "":
		return e
	return _check_all(d["livery_box"], [["front", "num"], ["length", "pos"], ["width", "pos"], ["height", "pos"]],
			path + " (livery_box)")

## Reads a JSON file: a Dictionary, or a String with the error message.
static func _read_json(path: String) -> Variant:
	if not FileAccess.file_exists(path):
		return "CarPack: file %s is missing" % path
	var json := JSON.new()
	if json.parse(FileAccess.get_file_as_string(path)) != OK:
		return "CarPack: file %s is not valid JSON (line %d: %s)" % [path, json.get_error_line(), json.get_error_message()]
	if not (json.data is Dictionary):
		return "CarPack: file %s is not valid JSON (an object)" % path
	return json.data

## Loads and checks the package; returns "" or an error message.
func _load(pack_id: String, folder: String) -> String:
	id = pack_id
	dir = folder
	var path := dir + "/car.json"
	var d: Variant = _read_json(path)
	if d is String:
		return d
	manifest = d
	var e := _check_spec(manifest, path)
	if e != "":
		return e
	e = _check_all(manifest, [["id", "str"], ["class", "str"], ["models", "dict"], ["windows", "str"],
			["shell_center", "nums3"], ["liveries", "list"]], path)
	if e != "":
		return e
	if str(manifest["id"]) != pack_id:
		return "CarPack: file %s has id \"%s\", expected \"%s\"" % [path, manifest["id"], pack_id]
	e = _check_all(manifest["models"], [["body", "str"], ["wheel", "str"]], path + " (models)")
	if e != "":
		return e
	var files: Array = [["models.body", manifest["models"]["body"]], ["models.wheel", manifest["models"]["wheel"]],
			["windows", manifest["windows"]]]
	for l in manifest["liveries"]:
		var lp := path + " (liveries)"
		e = _check_all(l, [["id", "str"], ["file", "str"], ["numbers", "dict"]], lp)
		if e != "":
			return e
		e = _check_all(l["numbers"], [["atlas", "str"], ["side", "nums2"], ["top", "nums2"]], lp + " (numbers)")
		if e != "":
			return e
		files.append(["liveries.file", l["file"]])
		files.append(["liveries.numbers.atlas", l["numbers"]["atlas"]])
	for f in files:
		e = _check_rel(str(f[1]), str(f[0]), path)
		if e != "":
			return e
		var found := FileAccess.file_exists("%s/%s" % [dir, f[1]]) if external else ResourceLoader.exists("%s/%s" % [dir, f[1]])
		if not found:
			return "CarPack: file %s: cannot find%s %s/%s" % [path, "" if external else " or import", dir, f[1]]
	klass = try_class(str(manifest["class"]))
	if klass.is_empty():
		return last_error
	return ""

## Cheap checks of a package outside the project, without decoding anything: file sizes against the limits of
## SPEC 7, PNG sizes from the IHDR header, the 12-byte glTF 2.0 header of the models. "" when fine.
func _quick_check() -> String:
	var path := dir + "/car.json"
	var items: Array = [
		[str(manifest["models"]["body"]), MAX_BODY_BYTES, "glb", Vector2i.ZERO],
		[str(manifest["models"]["wheel"]), MAX_WHEEL_BYTES, "glb", Vector2i.ZERO],
		[str(manifest["windows"]), MAX_WINDOWS_BYTES, "png", WINDOWS_SIZE]]
	for l in manifest["liveries"]:
		items.append([str(l["file"]), MAX_LIVERY_BYTES, "png", livery_atlas()])
		items.append([str(l["numbers"]["atlas"]), MAX_NUMBERS_BYTES, "png", NUMBERS_SIZE])
	var seen := {}
	var total := 0
	for it in items:
		var file := "%s/%s" % [dir, it[0]]
		if seen.has(file):
			continue
		seen[file] = true
		var f := FileAccess.open(file, FileAccess.READ)
		if f == null:
			return "CarPack: file %s: cannot be read" % file
		var size := f.get_length()
		total += size
		if size > int(it[1]):
			return "CarPack: file %s: %d bytes is over the limit of %d bytes (SPEC 7)" % [file, size, int(it[1])]
		if it[2] == "glb":
			var head := f.get_buffer(12)
			if head.size() < 12 or head.slice(0, 4).get_string_from_ascii() != "glTF" or head.decode_u32(4) != 2:
				return "CarPack: file %s: not a binary glTF 2.0 file (.glb)" % file
		else:
			var head := f.get_buffer(24)
			if head.size() < 24 or head.slice(0, 8) != PackedByteArray([137, 80, 78, 71, 13, 10, 26, 10]) \
					or head.slice(12, 16).get_string_from_ascii() != "IHDR":
				return "CarPack: file %s: not a PNG file" % file
			var px := Vector2i(_be32(head, 16), _be32(head, 20))
			if px != it[3]:
				return "CarPack: file %s: PNG is %d x %d pixels, expected %d x %d" % [file, px.x, px.y, it[3].x, it[3].y]
	if total > MAX_TOTAL_BYTES:
		return "CarPack: file %s: the files of the package together are %d bytes, over the limit of %d bytes (SPEC 7)" % [path, total, MAX_TOTAL_BYTES]
	return ""

static func _be32(b: PackedByteArray, at: int) -> int:
	return (b[at] << 24) | (b[at + 1] << 16) | (b[at + 2] << 8) | b[at + 3]

# --- class dimensions [m] ---

func wheelbase() -> float:
	return float(klass["wheelbase"])

func half_track() -> float:
	return float(klass["half_track"])

func wheel_radius() -> float:
	return float(klass["wheel_radius"])

func wheel_width() -> float:
	return float(klass["wheel_width"])

## Height of the ground in model coordinates (negative: the wheel center is at 0).
func ground() -> float:
	return float(klass["ground"])

func footprint_length() -> float:
	return float(klass["footprint"]["length"])

func footprint_width() -> float:
	return float(klass["footprint"]["width"])

## Livery projection window: front (m ahead of the front axle), length, width, height (from the ground up).
func livery_box() -> Dictionary:
	return klass["livery_box"]

func livery_atlas() -> Vector2i:
	var a: Array = klass["livery_atlas"]
	return Vector2i(int(a[0]), int(a[1]))

# --- package ---

## Name of the package by language code; falls back to `en`, then to the id.
func display_name(locale := "en") -> String:
	return _localized(manifest.get("name"), locale, id)

func author() -> String:
	return str(manifest.get("author", ""))

func license() -> String:
	return str(manifest.get("license", ""))

## Path of the preview picture, "" when the package has none.
func preview_path() -> String:
	var p: Variant = manifest.get("preview")
	if p is String and not (p as String).is_empty():
		return _path(p)
	return ""

## The point that the normals of the inside faces of the shell point to (SPEC 6.5).
func shell_center() -> Vector3:
	var a: Array = manifest["shell_center"]
	return Vector3(float(a[0]), float(a[1]), float(a[2]))

func livery_count() -> int:
	return (manifest["liveries"] as Array).size()

func _livery(i: int) -> Dictionary:
	return (manifest["liveries"] as Array)[i]

func livery_id(i := 0) -> String:
	return str(_livery(i)["id"])

## Name of a livery by language code; falls back to `en`, then to the livery id.
func livery_name(i := 0, locale := "en") -> String:
	return _localized(_livery(i).get("name"), locale, livery_id(i))

## Top-left corner of the number tile inside a side region of the atlas [px].
func number_side(i := 0) -> Vector2:
	var a: Array = _livery(i)["numbers"]["side"]
	return Vector2(float(a[0]), float(a[1]))

## Top-left corner of the number tile inside the top region of the atlas [px].
func number_top(i := 0) -> Vector2:
	var a: Array = _livery(i)["numbers"]["top"]
	return Vector2(float(a[0]), float(a[1]))

static func _localized(names: Variant, locale: String, fallback: String) -> String:
	if names is Dictionary:
		var nd: Dictionary = names
		if nd.has(locale) and _is_str(nd[locale]):
			return nd[locale]
		if nd.has("en") and _is_str(nd["en"]):
			return nd["en"]
	return fallback

func _path(rel: String) -> String:
	return "%s/%s" % [dir, rel]

func _load_res(rel: String) -> Resource:
	if external:
		return _load_external(rel)
	var path := _path(rel)
	var r := load(path)
	if r == null:
		var msg := "CarPack: cannot load %s" % path
		last_error = msg
		if _strict:
			_fatal(msg)
		else:
			push_error(msg)
	return r

## Loads every resource of the package now: the body, the wheel, the window mask, every livery atlas and numbers
## atlas. Returns "" or an error message with the file path (a glTF that does not parse, a scene without a
## MeshInstance3D, an image that does not load). Call it before building a car from a package outside the project.
## For an external package the result is kept: after an error every later call returns the same message, and the
## accessors return null for the file that failed. A package of the module is just loaded with load().
func load_resources() -> String:
	if external and _res_done:
		return _res_error
	var err := ""
	var list: Array = [str(manifest["models"]["body"]), str(manifest["models"]["wheel"]), str(manifest["windows"])]
	for i in livery_count():
		list.append(str(_livery(i)["file"]))
		list.append(str(_livery(i)["numbers"]["atlas"]))
	for rel in list:
		if _load_res(str(rel)) == null:
			err = last_error if external else "CarPack: cannot load %s" % _path(str(rel))
			break
	if external:
		_res_done = true
		_res_error = err
	return err

func body_scene() -> PackedScene:
	return _load_res(str(manifest["models"]["body"])) as PackedScene

func wheel_scene() -> PackedScene:
	return _load_res(str(manifest["models"]["wheel"])) as PackedScene

func livery_texture(i := 0) -> Texture2D:
	return _load_res(str(_livery(i)["file"])) as Texture2D

func windows_texture() -> Texture2D:
	return _load_res(str(manifest["windows"])) as Texture2D

func numbers_texture(i := 0) -> Texture2D:
	return _load_res(str(_livery(i)["numbers"]["atlas"])) as Texture2D

# --- run-time loading of a package outside the project ---

## Loads one file of an external package (once; the result is cached in this CarPack). Never push_error, never
## aborts: null and `last_error` on a problem.
func _load_external(rel: String) -> Resource:
	if _rt.has(rel):
		return _rt[rel]
	var path := _path(rel)
	var r: Resource = null
	if rel.ends_with(".glb"):
		r = _gltf_to_scene(path)
	else:
		# Same result as the import settings of the bundled cars (godot/README.md): fix_alpha_border, mipmaps for
		# the livery atlases and the window mask, none for the numbers atlas.
		var is_numbers := false
		for l in manifest["liveries"]:
			if str(l["numbers"]["atlas"]) == rel:
				is_numbers = true
		r = _image_to_texture(path, not is_numbers)
	if r != null:
		_rt[rel] = r
	return r

func _gltf_to_scene(path: String) -> PackedScene:
	var doc := GLTFDocument.new()
	var state := GLTFState.new()
	var err := doc.append_from_file(path, state)
	if err != OK:
		last_error = "CarPack: cannot load %s (glTF: %s)" % [path, error_string(err)]
		return null
	# Vertex format as the import of a bundled model makes it (see _import_format).
	for gm in state.get_meshes():
		var im: ImporterMesh = gm.mesh
		_import_format(im)
	var root_node := doc.generate_scene(state)
	if root_node == null:
		last_error = "CarPack: cannot load %s (glTF: no scene)" % path
		return null
	_set_owner(root_node, root_node)
	if _find_mesh(root_node) == null:
		root_node.free()
		last_error = "CarPack: cannot load %s (glTF: the scene has no MeshInstance3D)" % path
		return null
	var ps := PackedScene.new()
	err = ps.pack(root_node)
	root_node.free()
	if err != OK:
		last_error = "CarPack: cannot load %s (packing the scene: %s)" % [path, error_string(err)]
		return null
	return ps

## The import stores a surface that has UV coordinates without the attribute compression flag (vertex positions
## stay 32-bit floats); the surfaces are added again that way, on the float data of the importer mesh, before the
## scene turns it into an ArrayMesh. Found by comparing the vertex formats of the bundled cars. Two things of the
## import are not repeated: lower levels of detail (`generate_lods()` works only in editor builds, an exported game
## would not make them) and the reordering of vertices and triangles for the vertex cache. Vertices, normals and
## triangles come out the same as imported; their order differs, which changes how overlapping transparent glass
## blends in some views.
static func _import_format(im: ImporterMesh) -> void:
	var data := []
	for i in im.get_surface_count():
		var lods := {}
		for l in im.get_surface_lod_count(i):
			lods[im.get_surface_lod_size(i, l)] = im.get_surface_lod_indices(i, l)
		var arrays := im.get_surface_arrays(i)
		var flags := im.get_surface_format(i)
		if arrays[Mesh.ARRAY_TEX_UV] != null:
			flags &= ~Mesh.ARRAY_FLAG_COMPRESS_ATTRIBUTES
		data.append([im.get_surface_primitive_type(i), arrays, lods, im.get_surface_material(i),
				im.get_surface_name(i), flags])
	im.clear()
	for d in data:
		im.add_surface(d[0], d[1], [], d[2], d[3], d[4], d[5])

## Every node below `n` gets `root` as its owner, so that PackedScene.pack() keeps the whole tree.
static func _set_owner(n: Node, root_node: Node) -> void:
	for c in n.get_children():
		c.owner = root_node
		_set_owner(c, root_node)

static func _find_mesh(n: Node) -> MeshInstance3D:
	if n is MeshInstance3D:
		return n
	for c in n.get_children():
		var m := _find_mesh(c)
		if m != null:
			return m
	return null

func _image_to_texture(path: String, mipmaps: bool) -> Texture2D:
	var img := Image.load_from_file(path)
	if img == null or img.is_empty():
		last_error = "CarPack: cannot load %s (the image does not load)" % path
		return null
	if img.get_format() == Image.FORMAT_RGBA8:
		img.fix_alpha_edges()
	if mipmaps:
		img.generate_mipmaps()
	return ImageTexture.create_from_image(img)

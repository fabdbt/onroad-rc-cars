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
class_name CarPack
extends RefCounted

const DEFAULT_ID := "tc10-reference"
const DEFAULT_CLASS := "tc10"
const NUM_TILE := 224            # size of a race number tile in the numbers atlas [px], constant of the standard
const SPEC := 1                  # spec number this loader understands

## Message of the last failed try_load() / try_class() (with the path of the file), "" after a success.
static var last_error := ""

static var _root := ""           # module root, "" = derive from the location of this script
static var _packs := {}          # id -> CarPack
static var _classes := {}        # class id -> Dictionary

var id := ""
var dir := ""                    # package folder (<root>/cars/<id>)
var manifest := {}
var klass := {}
var _strict := false             # true for packages loaded by get_pack(): a resource that cannot be loaded aborts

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

# --- loading ---

## Loads a package without ever aborting: returns null and sets `last_error` on any problem.
static func try_load(pack_id: String = DEFAULT_ID) -> CarPack:
	if _packs.has(pack_id):
		last_error = ""
		return _packs[pack_id]
	var p := CarPack.new()
	var err := p._load(pack_id)
	if err != "":
		last_error = err
		return null
	last_error = ""
	_packs[pack_id] = p
	return p

## Package by id (default tc10-reference), cached. For packages shipped with the application: on a problem it
## prints the message and aborts (see `_fatal`).
static func get_pack(pack_id := DEFAULT_ID) -> CarPack:
	var p := try_load(pack_id)
	if p == null:
		_fatal(last_error)
		return null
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
func _load(pack_id: String) -> String:
	id = pack_id
	dir = "%s/cars/%s" % [root(), pack_id]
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
		if not ResourceLoader.exists("%s/%s" % [dir, f[1]]):
			return "CarPack: file %s: cannot find or import %s/%s" % [path, dir, f[1]]
	klass = try_class(str(manifest["class"]))
	if klass.is_empty():
		return last_error
	return ""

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

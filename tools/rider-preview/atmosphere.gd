extends SceneTree

## Pictures and a steady frame average for time of day and weather.
##
## The frame average counts process frames after a warmup and does not call
## get_image, so the screenshot readback is not in the number.

var _viewport: SubViewport
var _game: Node
var _free: Camera3D
var _seen := 0
var _queue: Array = []
var _shot := ""
var _out := ""
var _bench := false
var _bench_name := ""
var _bench_left := 0
var _bench_warm := 0
var _bench_sum := 0.0
var _bench_n := 0
var _last_usec := 0
var _load_started := false
var _settle := 0
var _pending_name := ""


func _init() -> void:
	var args := OS.get_cmdline_user_args()
	_out = _arg(args, "--out-dir", "")
	_bench = args.has("--bench")
	DirAccess.make_dir_recursive_absolute(_out)
	_viewport = SubViewport.new()
	_viewport.size = Vector2i(1280, 800)
	_viewport.own_world_3d = true
	_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	root.add_child(_viewport)
	_game = (load("res://main.tscn") as PackedScene).instantiate()
	_viewport.add_child(_game)
	RenderingServer.frame_post_draw.connect(_on_drawn)


func _arg(args: PackedStringArray, name: String, fallback: String) -> String:
	var index := args.find(name)
	if index >= 0 and index + 1 < args.size():
		return args[index + 1]
	return fallback


func _on_drawn() -> void:
	_seen += 1
	if _bench_left > 0:
		var now := Time.get_ticks_usec()
		if _last_usec > 0 and _bench_warm <= 0:
			_bench_sum += float(now - _last_usec) / 1000.0
			_bench_n += 1
		elif _bench_warm > 0:
			_bench_warm -= 1
		_last_usec = now
		_bench_left -= 1
		if _bench_left == 0:
			var avg: float = _bench_sum / float(maxi(_bench_n, 1))
			print("ATMOS_BENCH %s avg_ms=%.3f n=%d" % [_bench_name, avg, _bench_n])
			_bench_sum = 0.0
			_bench_n = 0
			_last_usec = 0
		return
	if _seen < 4:
		return
	if _settle > 0:
		_settle -= 1
		if _settle == 0 and _pending_name != "":
			_shot = _out.path_join("%s.png" % _pending_name)
			_pending_name = ""
		return
	if _shot != "":
		var image := _viewport.get_texture().get_image()
		if image != null:
			image.save_png(_shot)
			print("ATMOS_FRAME %s" % _shot)
		_shot = ""
		return
	if _queue.is_empty():
		if _free == null:
			_setup()
		else:
			print("ATMOS_DONE")
			quit(0)
		return
	var job: Callable = _queue.pop_front()
	job.call()


func _setup() -> void:
	var theme := "desert" if OS.get_environment("PENGUIN_PASS_THEME") == "desert" else "alpine"
	if not _load_started:
		_load_started = true
		var course := "redrock_caldera" if theme == "desert" else "millbrook_crossing"
		_game.debug_show_title()
		if not _game.debug_load_course(course, 0, 0):
			push_error("failed to load course %s" % course)
			quit(1)
		return
	if _game.debug_is_course_loading():
		return
	_game.debug_start_ride()
	_free = Camera3D.new()
	_free.near = 0.05
	_free.far = 20000.0
	_free.fov = 68.0
	_viewport.add_child(_free)
	var distance := 1965.0 if theme == "desert" else 315.0
	if _bench:
		for item in [["day", "clear"], ["day", "rain"], ["day", "snow"], ["night", "clear"]]:
			_queue.append(_begin_bench.bind(str(item[0]), str(item[1]), distance))
		return
	if theme == "desert":
		_queue.append(_shoot.bind("desert-sunset", "sunset", "light-clouds", 1965.0, 0.0))
	else:
		_queue.append(_shoot.bind("alpine-dawn", "dawn", "clear", 510.0, 0.0))
		_queue.append(_shoot.bind("alpine-sunset", "sunset", "clear", 315.0, 0.0))
		_queue.append(_shoot.bind("alpine-night", "night", "clear", 140.0, 0.0))
		_queue.append(_shoot.bind("moon-night", "night", "clear", 1560.0, 18.0))
		_queue.append(_shoot.bind("alpine-clouds", "day", "light-clouds", 510.0, 0.0))
		_queue.append(_shoot.bind("alpine-fog", "day", "fog", 5225.0, 0.0))
		_queue.append(_shoot.bind("alpine-rain", "day", "rain", 140.0, 0.0))
		_queue.append(_shoot.bind("alpine-rainbow", "day", "rainbow", 510.0, 0.0))
		_queue.append(_shoot.bind("alpine-snow", "day", "snow", 315.0, 0.0))


func _place_camera(distance: float, tilt_deg: float) -> void:
	_free.current = false
	_game.debug_set_first_person(false)
	_game.debug_set_camera("chase")
	_game.debug_seek(distance, 160.0, 0.0)
	_game.debug_advance(0.05)
	var cam := _game.find_child("Camera", true, false) as Camera3D
	if cam != null:
		_free.global_transform = cam.global_transform
		_free.fov = cam.fov
	if absf(tilt_deg) > 0.01:
		_free.rotate_object_local(Vector3.RIGHT, deg_to_rad(tilt_deg))
	_free.current = true


func _apply(time_of_day: String, weather: String, distance: float, tilt_deg: float) -> void:
	_place_camera(distance, tilt_deg)
	_game.debug_set_sky(time_of_day, weather)


func _shoot(name: String, time_of_day: String, weather: String, distance: float, tilt_deg: float) -> void:
	_apply(time_of_day, weather, distance, tilt_deg)
	_pending_name = name
	_settle = 48


func _begin_bench(time_of_day: String, weather: String, distance: float) -> void:
	_apply(time_of_day, weather, distance, 0.0)
	_bench_name = "%s-%s" % [time_of_day, weather]
	_bench_warm = 40
	_bench_left = 120
	_bench_sum = 0.0
	_bench_n = 0
	_last_usec = 0

extends SceneTree

const BackgroundWindow = preload("res://tests/background_window.gd")

## Stream raw RGB8 frames from the ride (for ffmpeg).
##
## User args (after --):
##   --raw PATH (required)
##   --width N --height N --frames N --settle N
##   --distance M --power W --camera chase|first|drone|helicopter
##   --course <route_id>|gravel|desert
##   --preloaded (course already loaded from --settings)
##   --workout N --pr letters|trophy --pr-frame N
##   --sky-time TOD --sky-weather WEATHER
##   --fish --net

var _raw := ""
var _width := 1920
var _height := 1080
var _frames := 360
var _settle := 30
var _distance := 120.0
var _power := 240.0
var _seek_power := -1.0
var _advance := 0.0
var _camera := "chase"
var _course := "penguin_pass"
var _preloaded := false
var _workout := -1
var _fish := false
var _net := false
var _pr := ""
var _pr_frame := 30
var _sky_time := ""
var _sky_weather := ""

var _seen := 0
var _phase := "boot"
var _settle_left := 0
var _captured := 0
var _want_capture := false
var _load_started_ms := 0
var _net_started_ms := 0
var _setup_done := false
var _out_file: FileAccess

var _viewport: SubViewport
var _game: Node


func _init() -> void:
	_read_args()
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	Engine.max_fps = 0
	BackgroundWindow.apply()
	if _raw.is_empty():
		push_error("--raw is required")
		quit(1)
		return
	var user_args := OS.get_cmdline_user_args()
	if not user_args.has("--fake-trainer") and not user_args.has("--no-bluetooth"):
		OS.set_environment("PENGUIN_PASS_FAKE_TRAINER", "1")
		OS.set_environment("PENGUIN_PASS_DASHBOARD_PORT", "0")
		OS.set_environment("PENGUIN_PASS_DASHBOARD_LOOPBACK", "1")
	if _net:
		_net_started_ms = Time.get_ticks_msec()
	_viewport = SubViewport.new()
	_viewport.name = "ClipViewport"
	_viewport.size = Vector2i(_width, _height)
	_viewport.own_world_3d = true
	_viewport.transparent_bg = false
	_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	_viewport.msaa_3d = SubViewport.MSAA_2X
	_viewport.handle_input_locally = true
	root.add_child(_viewport)
	var packed := load("res://main.tscn") as PackedScene
	if packed == null:
		push_error("main.tscn failed to load")
		quit(1)
		return
	_game = packed.instantiate()
	_viewport.add_child(_game)
	process_frame.connect(_on_frame)
	RenderingServer.frame_post_draw.connect(_on_post_draw)


func _release() -> void:
	_phase = "done"
	_want_capture = false
	if RenderingServer.frame_post_draw.is_connected(_on_post_draw):
		RenderingServer.frame_post_draw.disconnect(_on_post_draw)
	if _out_file != null:
		_out_file.close()
		_out_file = null
	if _game != null and is_instance_valid(_game):
		_game.free()
		_game = null
	if _viewport != null and is_instance_valid(_viewport):
		_viewport.free()
		_viewport = null


func _read_args() -> void:
	var args := OS.get_cmdline_user_args()
	_raw = _arg(args, "--raw", "")
	_width = int(_arg(args, "--width", str(_width)))
	_height = int(_arg(args, "--height", str(_height)))
	_frames = int(_arg(args, "--frames", str(_frames)))
	_settle = int(_arg(args, "--settle", str(_settle)))
	_distance = float(_arg(args, "--distance", str(_distance)))
	_power = float(_arg(args, "--power", str(_power)))
	_seek_power = float(_arg(args, "--seek-power", str(_seek_power)))
	_advance = float(_arg(args, "--advance", str(_advance)))
	_camera = _arg(args, "--camera", _camera)
	_course = _arg(args, "--course", _course)
	_preloaded = args.has("--preloaded")
	_workout = int(_arg(args, "--workout", str(_workout)))
	_fish = args.has("--fish")
	_net = args.has("--net")
	_pr = _arg(args, "--pr", "")
	_pr_frame = int(_arg(args, "--pr-frame", str(_pr_frame)))
	_sky_time = _arg(args, "--sky-time", "")
	_sky_weather = _arg(args, "--sky-weather", "")


func _arg(args: PackedStringArray, name: String, fallback: String) -> String:
	var index := args.find(name)
	if index >= 0 and index + 1 < args.size():
		return args[index + 1]
	return fallback


func _start_course_load() -> void:
	if _preloaded:
		_apply_ride_setup()
		_settle_left = _settle
		_phase = "settling"
		return
	if _course == "gravel":
		_game.debug_show_title()
		if not _game.debug_load_course("gravel", 10, 7):
			push_error("failed to load gravel 10 km generated course")
			_release()
			quit(1)
			return
		_load_started_ms = Time.get_ticks_msec()
		_phase = "loading"
		return
	if _course == "desert":
		_game.debug_show_title()
		_game.debug_load_course("desert", 10, 7)
		_load_started_ms = Time.get_ticks_msec()
		_phase = "loading"
		return
	if _course != "" and _course != "penguin_pass":
		_game.debug_show_title()
		if not _game.debug_load_course(_course, 0, 0):
			push_error("failed to load course: %s" % _course)
			_release()
			quit(1)
			return
		_load_started_ms = Time.get_ticks_msec()
		_phase = "loading"
		return
	_apply_ride_setup()
	_settle_left = _settle
	_phase = "settling"


func _apply_ride_setup() -> void:
	if _workout >= 0:
		_game.debug_select_workout(_workout)
	_game.debug_start_ride()
	var sp := _seek_power if _seek_power > 0.0 else _power
	_game.debug_seek(_distance, sp, 0.0)
	_game.debug_set_target_power(_power)
	if _advance > 0.0:
		_game.debug_advance(_advance)
	_game.debug_set_camera(_camera)
	if _fish:
		_game.debug_show_fish()
	if not _sky_time.is_empty() and not _sky_weather.is_empty():
		_game.debug_set_sky(_sky_time, _sky_weather)


func _open_raw() -> bool:
	_out_file = FileAccess.open(_raw, FileAccess.WRITE)
	if _out_file == null:
		push_error("failed to open --raw %s" % _raw)
		_release()
		quit(1)
		return false
	return true


func _write_frame() -> void:
	var image := _viewport.get_texture().get_image()
	if image == null or image.get_width() == 0:
		push_error("viewport image was empty")
		_release()
		quit(1)
		return
	if image.get_format() != Image.FORMAT_RGB8:
		image.convert(Image.FORMAT_RGB8)
	_out_file.store_buffer(image.get_data())
	_captured += 1
	if _captured < _frames:
		return
	_want_capture = false
	_out_file.close()
	_out_file = null
	print("PENGUIN_PASS_CLIP_DONE frames=%d width=%d height=%d" % [_captured, _width, _height])
	_release()
	quit(0)


func _on_post_draw() -> void:
	if not _want_capture or _viewport == null or _out_file == null:
		return
	_want_capture = false
	_write_frame()


func _on_frame() -> void:
	BackgroundWindow.apply()
	_seen += 1
	if _net:
		if not _setup_done:
			if Time.get_ticks_msec() - _net_started_ms > 60000:
				push_error("net ride did not start within 60s (screen=%s together=%s)" % [
					_game.debug_screen(),
					_game.debug_together_open(),
				])
				_release()
				quit(1)
				return
			if str(_game.debug_screen()) != "ride" or _game.debug_together_open():
				return
			if _distance > 0.0:
				var sp := _seek_power if _seek_power > 0.0 else _power
				_game.debug_seek(_distance, sp, 0.0)
			_game.debug_set_target_power(_power)
			if _advance > 0.0:
				_game.debug_advance(_advance)
			_game.debug_set_camera(_camera)
			_setup_done = true
			_settle_left = _settle
			_phase = "settling"
	elif _seen == 2 and _phase == "boot":
		_start_course_load()

	if _phase == "loading":
		if _game.debug_is_course_loading():
			if Time.get_ticks_msec() - _load_started_ms > 60000:
				push_error("course load timed out for %s" % _course)
				_release()
				quit(1)
			return
		_apply_ride_setup()
		_settle_left = _settle
		_phase = "settling"

	if _phase == "settling":
		if _settle_left > 0:
			_settle_left -= 1
			return
		if not _open_raw():
			return
		_phase = "capture"
		return

	if _phase == "capture":
		if not _pr.is_empty() and _captured == _pr_frame:
			_game.debug_celebrate_pr(_pr)
		_want_capture = true
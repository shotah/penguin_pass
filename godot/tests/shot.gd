extends SceneTree

const BackgroundWindow = preload("res://tests/background_window.gd")

## Grab one frame of the ride.
##
## User args (after --):
##   --out PATH --width N --height N --distance M --power W --elapsed S
##   --camera chase|first|drone|helicopter --bench --frames N
##
## Renders through a SubViewport so the shot is the requested size even when
## the monitor is smaller. Quit is unconditional.

var _out := "/tmp/penguin-pass-shots/shot.png"
var _width := 1280
var _height := 800
var _distance := 1200.0
var _power := 220.0
var _elapsed := 754.0
var _camera := "chase"
var _bench := false
var _set := false
var _verify := false
var _wait_load_kind := ""
var _load_started_ms := 0
var _menus := false
var _lanes := false
var _polish := false
var _saved := false
var _title := false
var _fish := false
var _arcade := false
var _trail_g11b := false
var _settle_needed := 12
var _follow := false
var _extras := false
var _steam := false
var _pr_celebrate := false
var _pr_celebrate_review := false
var _banked := false
var _dir := ""
var _tour_file := ""
var _course := ""
var _tour_stops: Array = []
var _tour_course_requested := false
var _tour_loaded := false
var _tour_frames := 120
var _tour_bench_samples: Array[float] = []
var _tour_draw_samples: Array[int] = []
var _tour_gpu_samples: Array[float] = []
var _view := 0
var _settle := 0
var _view_samples: Array[float] = []
var _frames := 24
var _seen := 0
var _warmup := 20
var _samples: Array[float] = []
var _last_usec := 0
var _viewport: SubViewport
var _game: Node


func _init() -> void:
	_read_args()
	BackgroundWindow.apply()
	if _bench and not _tour_file.is_empty():
		DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
		Engine.max_fps = 0
		OS.low_processor_usage_mode_sleep_usec = 0
	if not _tour_file.is_empty():
		if not _load_tour_stops():
			quit(1)
			return
		if _dir.is_empty():
			_dir = _tour_file.get_base_dir()
	var user_args := OS.get_cmdline_user_args()
	if not user_args.has("--fake-trainer") and not user_args.has("--no-bluetooth"):
		OS.set_environment("PENGUIN_PASS_FAKE_TRAINER", "1")
		OS.set_environment("PENGUIN_PASS_DASHBOARD_PORT", "0")
		OS.set_environment("PENGUIN_PASS_DASHBOARD_LOOPBACK", "1")
		if not user_args.has("--settings"):
			var settings_dir := "/tmp/penguin-pass-shot-%d" % OS.get_process_id()
			DirAccess.make_dir_recursive_absolute(settings_dir)
			var settings_path := settings_dir.path_join("settings.toml")
			var settings_file := FileAccess.open(settings_path, FileAccess.WRITE)
			if settings_file != null:
				var body := "fullscreen = false\ndashboard_enabled = true\n"
				if _steam:
					body = "fullscreen = false\ndashboard_enabled = false\nmusic_volume = 0\ntime_of_day = \"day\"\nweather = \"light-clouds\"\nbots_count = 24\n"
				settings_file.store_string(body)
				settings_file.close()
				OS.set_environment("PENGUIN_PASS_SETTINGS", settings_path)
	_viewport = SubViewport.new()
	_viewport.name = "ShotViewport"
	_viewport.size = Vector2i(_width, _height)
	_viewport.own_world_3d = true
	_viewport.transparent_bg = false
	_viewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	var taa := false
	var msaa := 2
	var settings_path := OS.get_environment("PENGUIN_PASS_SETTINGS")
	if settings_path.is_empty() and OS.get_cmdline_user_args().has("--settings"):
		var args := OS.get_cmdline_user_args()
		var idx := args.find("--settings")
		if idx >= 0 and idx + 1 < args.size():
			settings_path = args[idx + 1]
	if not settings_path.is_empty() and FileAccess.file_exists(settings_path):
		var text := FileAccess.get_file_as_string(settings_path)
		for raw_line in text.split("\n"):
			var line := raw_line.strip_edges()
			if line.begins_with("#") or not line.contains("="):
				continue
			var parts := line.split("=", true, 1)
			var key := parts[0].strip_edges()
			var value := parts[1].strip_edges()
			if key == "taa":
				taa = value == "true"
			elif key == "msaa" and (value == "0" or value == "2" or value == "4" or value == "8"):
				msaa = int(value)
	match msaa:
		0:
			_viewport.msaa_3d = SubViewport.MSAA_DISABLED
		4:
			_viewport.msaa_3d = SubViewport.MSAA_4X
		8:
			_viewport.msaa_3d = SubViewport.MSAA_8X
		_:
			_viewport.msaa_3d = SubViewport.MSAA_2X
	if RenderingServer.get_current_rendering_method() == "forward_plus":
		_viewport.use_taa = taa
	else:
		_viewport.use_taa = false
	_viewport.handle_input_locally = true
	root.add_child(_viewport)
	var packed := load("res://main.tscn") as PackedScene
	if packed == null:
		push_error("main.tscn failed to load")
		quit(1)
		return
	_game = packed.instantiate()
	_viewport.add_child(_game)
	_last_usec = Time.get_ticks_usec()
	if _bench and not _tour_file.is_empty():
		RenderingServer.viewport_set_measure_render_time(_viewport.get_viewport_rid(), true)
	# Headless does not always emit frame_post_draw. process_frame still runs.
	process_frame.connect(_on_drawn)


func _release() -> void:
	if _game != null and is_instance_valid(_game):
		_game.free()
		_game = null
	if _viewport != null and is_instance_valid(_viewport):
		_viewport.free()
		_viewport = null


func _read_args() -> void:
	var args := OS.get_cmdline_user_args()
	_out = _arg(args, "--out", _out)
	_width = int(_arg(args, "--width", str(_width)))
	_height = int(_arg(args, "--height", str(_height)))
	_distance = float(_arg(args, "--distance", str(_distance)))
	_power = float(_arg(args, "--power", str(_power)))
	_elapsed = float(_arg(args, "--elapsed", str(_elapsed)))
	_frames = int(_arg(args, "--frames", str(_frames)))
	_camera = _arg(args, "--camera", "chase")
	_bench = args.has("--bench")
	_set = args.has("--set")
	_verify = args.has("--verify")
	_menus = args.has("--menus")
	_lanes = args.has("--lanes")
	_polish = args.has("--polish")
	_saved = args.has("--saved")
	_title = args.has("--title")
	_fish = args.has("--fish")
	_arcade = args.has("--arcade")
	_trail_g11b = args.has("--trail-g11b")
	_follow = args.has("--follow")
	_extras = args.has("--extras")
	_steam = args.has("--steam")
	_pr_celebrate = args.has("--pr-celebrate")
	_pr_celebrate_review = args.has("--pr-celebrate-review")
	_dir = _arg(args, "--dir", "")
	_tour_file = _arg(args, "--tour-file", "")
	_course = _arg(args, "--course", "")
	_tour_frames = int(_arg(args, "--tour-frames", str(_tour_frames)))
	if _bench and _tour_file.is_empty():
		_frames = max(_frames, 240)
		_warmup = 60


func _arg(args: PackedStringArray, name: String, fallback: String) -> String:
	var index := args.find(name)
	if index >= 0 and index + 1 < args.size():
		return args[index + 1]
	return fallback


func _on_drawn() -> void:
	BackgroundWindow.apply()
	if _bench and not _tour_file.is_empty():
		RenderingServer.render_loop_enabled = false
		RenderingServer.force_draw(false)
	var now := Time.get_ticks_usec()
	var dt_ms := float(now - _last_usec) / 1000.0
	_last_usec = now
	_seen += 1
	# SceneTree._init adds the scene before `_ready`. Pose once ready has run.
	if not _tour_file.is_empty():
		_on_tour_frame(dt_ms)
		return
	if _set:
		_on_set_frame(dt_ms)
		return
	if _seen == 2:
		_game.debug_start_ride()
		_game.debug_seek(_distance, _power, _elapsed)
		_game.debug_set_camera(_camera)
	if _seen <= _warmup:
		return
	_samples.append(dt_ms)
	if _samples.size() < _frames:
		return
	_finish(dt_ms)


func _views() -> Array:
	if _pr_celebrate:
		var views: Array = [
			["pr-letters", 340.0, false, 1280, 800, "pr-letters"],
			["pr-trophy", 340.0, false, 1280, 800, "pr-trophy"],
		]
		if _pr_celebrate_review:
			views.append_array([
				["pr-letters-blast", 340.0, false, 1280, 800, "pr-letters-blast"],
				["pr-trophy-spread", 340.0, false, 1280, 800, "pr-trophy-spread"],
			])
		return views
	if _verify:
		return [
			["millbrook-ride", 315.0, false, 1280, 800, "async-millbrook-ride"],
			["gravel-title", 28.0, false, 1280, 800, "async-gravel-title"],
			["gravel-ride", 185.0, false, 1280, 800, "ride"],
			["desert-ride", 1965.0, false, 1280, 800, "async-redrock-ride"],
		]
	if _steam:
		return [
			["title-1080", 28.0, false, 1920, 1080, "async-millbrook-title"],
			["alpine-peloton-1080", 300.0, false, 1920, 1080, "peloton"],
			["workout-1080", 2490.0, false, 1920, 1080, "workout-green"],
			["progress-1080", 8.0, false, 1920, 1080, "progress"],
			["desert-volcano-1080", 330.0, false, 1920, 1080, "async-redrock-ride"],
		]
	if _extras:
		return [
			["bots-peloton", 180.0, false, 1280, 800, "bots"],
			["workout-picker", 8.0, false, 1280, 800, "workout-picker"],
			["workout-hud", 80.0, false, 1280, 800, "workout-hud"],
			["settings-extras", 8.0, false, 1280, 800, "settings-extras"],
		]
	if _follow:
		return [
			["kit-sunrise", 40.0, false, 1280, 800, "kit"],
			["kit-glacier", 40.0, false, 1280, 800, "kit"],
			["kit-kom-dots", 40.0, false, 1280, 800, "kit"],
			["progress", 8.0, false, 1280, 800, "progress"],
			["banner-240", 240.0, false, 1280, 800, "banner"],
			["banner-258", 258.0, false, 1280, 800, "banner"],
			["banner-270", 270.0, false, 1280, 800, "banner"],
		]
	if _trail_g11b:
		return [
			["fish-chase", 90.0, false, 1280, 800, "fish"],
			["power-held", 2625.0, false, 1280, 800, "power-held"],
			["power-active", 2625.0, false, 1280, 800, "power-active-trail"],
			["arcade-all", 500.0, false, 1280, 800, "arcade-all-trail"],
			["preview-aero", 500.0, false, 1280, 800, "preview-aero"],
			["preview-burst", 500.0, false, 1280, 800, "preview-burst"],
			["preview-feather", 500.0, false, 1280, 800, "preview-feather"],
		]
	if _fish or _arcade:
		var views := [
			["fish-chase", 90.0, false, 1280, 800, "fish"],
			["fish-handlebar", 90.0, true, 1280, 800, "fish"],
			["fish-close", 93.0, false, 1280, 800, "fish-close"],
			["fish-golden", 4588.0, false, 1280, 800, "fish-golden"],
			["fish-collect", 113.6, false, 1280, 800, "fish-collect"],
		]
		if _arcade:
			views.append_array([
				["segment-start", 252.0, false, 1280, 800, "segment-start"],
				["segment-finish", 2610.0, false, 1280, 800, "segment-finish"],
				["ghost-ahead", 400.0, false, 1280, 800, "ghost-ahead"],
				["ghost-beside", 400.0, false, 1280, 800, "ghost-beside"],
				["power-held", 2625.0, false, 1280, 800, "power-held"],
				["power-active", 2625.0, false, 1280, 800, "power-active"],
				["arcade-all", 500.0, false, 1280, 800, "arcade-all"],
				["summary-segments", 8.0, false, 1280, 800, "summary-arcade"],
				["progress", 8.0, false, 1280, 800, "progress"],
			])
		return views
	if _title:
		return [
			["title-alpine-1280", 8.0, false, 1280, 800, "title"],
			["title-alpine-1920", 8.0, false, 1920, 1080, "title"],
		]
	if _saved:
		return [
			["summary-saved", 8.0, false, 1280, 800, "saved"],
			["summary-not-saved", 8.0, false, 1280, 800, "unsaved"],
			["summary-saved-1920", 8.0, false, 1920, 1080, "saved"],
		]
	if _polish:
		return [
			["settings-1280", 8.0, false, 1280, 800, "rider-row"],
			["settings-1920", 8.0, false, 1920, 1080, "settings"],
			["pause-1280", 8.0, false, 1280, 800, "pause"],
			["course-1280", 8.0, false, 1280, 800, "course"],
			["pairing-1280", 8.0, false, 1280, 800, "pairing"],
			["heart-1280", 8.0, false, 1280, 800, "heart"],
			["summary-1280", 8.0, false, 1280, 800, "summary"],
			["confirm-1280", 8.0, false, 1280, 800, "confirm"],
			["controllers-badge", 40.0, false, 1280, 800, "badge"],
			["lane-hint", 40.0, false, 1280, 800, "hint"],
			["fp-nils-inner-1280", 40.0, true, 1280, 800, "fp-nils-0"],
			["fp-nils-middle-1280", 40.0, true, 1280, 800, "fp-nils-1"],
			["fp-nils-outer-1280", 40.0, true, 1280, 800, "fp-nils-2"],
			["fp-sigrid-middle-1280", 40.0, true, 1280, 800, "fp-sigrid-1"],
			["fp-nils-inner-1920", 40.0, true, 1920, 1080, "fp-nils-0"],
			["fp-nils-middle-1920", 40.0, true, 1920, 1080, "fp-nils-1"],
			["fp-nils-outer-1920", 40.0, true, 1920, 1080, "fp-nils-2"],
			["fp-sigrid-middle-1920", 40.0, true, 1920, 1080, "fp-sigrid-1"],
		]
	if _lanes:
		return [
			["lanes-inner-chase", 40.0, false, 1280, 800, "lane0"],
			["lanes-middle-chase", 40.0, false, 1280, 800, "lane1"],
			["lanes-outer-chase", 40.0, false, 1280, 800, "lane2"],
			["lanes-inner-fp", 40.0, true, 1280, 800, "lane0"],
			["lanes-middle-fp", 40.0, true, 1280, 800, "lane1"],
			["lanes-outer-fp", 40.0, true, 1280, 800, "lane2"],
			["rider-sigrid", 40.0, false, 1280, 800, "sigrid"],
			["settings-rider", 8.0, false, 1280, 800, "rider-row"],
		]
	if _menus:
		return [
			["title", 8.0, false, 1280, 800, "title"],
			["pause", 8.0, false, 1280, 800, "pause"],
			["settings", 8.0, false, 1280, 800, "settings"],
			["pairing", 8.0, false, 1280, 800, "pairing"],
			["course", 8.0, false, 1280, 800, "course"],
			["summary", 8.0, false, 1280, 800, "summary"],
		]
	return [
		["start-chase", 8.0, false, 1280, 800, "ride"],
		["start-fp", 8.0, true, 1280, 800, "ride"],
		["switchback-chase", 340.0, false, 1280, 800, "ride"],
		["switchback-fp", 340.0, true, 1280, 800, "ride"],
		["climb-chase", 900.0, false, 1280, 800, "ride"],
		["climb-fp", 900.0, true, 1280, 800, "ride"],
		["summit-chase", 2500.0, false, 1280, 800, "ride"],
		["summit-fp", 2500.0, true, 1280, 800, "ride"],
		["descent-chase", 3800.0, false, 1280, 800, "ride"],
		["descent-fp", 3800.0, true, 1280, 800, "ride"],
		["tv-1080", 900.0, false, 1920, 1080, "ride"],
		["menu-main", 8.0, false, 1280, 800, "menu"],
		["menu-pairing", 8.0, false, 1280, 800, "pairing"],
		["menu-connected", 8.0, false, 1280, 800, "connected"],
		["hud-trainer", 900.0, false, 1280, 800, "hud"],
		["title", 8.0, false, 1280, 800, "title"],
		["pause", 8.0, false, 1280, 800, "pause"],
		["settings", 8.0, false, 1280, 800, "settings"],
		["pairing", 8.0, false, 1280, 800, "pairing"],
		["course", 8.0, false, 1280, 800, "course"],
		["summary", 8.0, false, 1280, 800, "summary"],
	]


func _bank() -> void:
	if _banked:
		return
	_banked = true
	_game.debug_show_title()
	_game.debug_bank_best()


func _pose(kind: String) -> void:
	if kind == "title" or kind == "course":
		if kind == "title":
			_game.debug_start_ride()
			_game.debug_seek(28.0, 40.0, 0.0)
			_game.debug_park_title()
		else:
			_game.debug_show_title()
			_focus_title("Course")
			_game.debug_menu_action("accept")
		return
	_game.debug_menu_close()
	if kind == "menu" or kind == "settings":
		_game.debug_menu_open()
	elif kind == "pause":
		_game.debug_menu_action("back")
	elif kind == "fish" or kind == "fish-close" or kind == "fish-golden" or kind == "fish-collect":
		_bank()
		var dist := 90.0
		if kind == "fish-close":
			dist = 93.0
		elif kind == "fish-golden":
			dist = 4588.0
		elif kind == "fish-collect":
			dist = 113.6
		_game.debug_seek(dist, 180.0, 0.0)
		if kind == "fish-collect":
			_game.debug_advance(0.3)
	elif kind == "segment-start":
		_bank()
		_game.debug_seek(252.0, 220.0, 0.0)
	elif kind == "segment-finish":
		_bank()
		_game.debug_seek(2610.0, 200.0, 0.0)
		_game.debug_advance(12.0)
	elif kind == "ghost-ahead":
		_bank()
		_game.debug_seek(180.0, 70.0, 0.0)
	elif kind == "ghost-beside":
		_bank()
		_game.debug_seek(350.0, 250.0, 0.0)
	elif kind == "power-held":
		_bank()
		_game.debug_seek(2625.0, 200.0, 0.0)
	elif kind == "power-active" or kind == "arcade-all":
		_bank()
		var at := 2625.0 if kind == "power-active" else 500.0
		_game.debug_seek(at, 200.0, 0.0)
		_game.debug_activate_powerup()
	elif kind == "power-active-trail" or kind == "arcade-all-trail":
		_bank()
		var at := 2625.0 if kind == "power-active-trail" else 500.0
		_game.debug_seek(at, 200.0, 0.0)
		_game.debug_activate_powerup()
		_settle_needed = 48
	elif kind == "preview-aero" or kind == "preview-burst" or kind == "preview-feather":
		_bank()
		_game.debug_seek(500.0, 200.0, 0.0)
		var pk := "aero"
		if kind == "preview-burst":
			pk = "burst"
		elif kind == "preview-feather":
			pk = "feather"
		_game.debug_preview_powerup(pk)
		_settle_needed = 48
	elif kind == "summary-arcade":
		_bank()
		_game.debug_start_ride()
		_game.debug_seek(2625.0, 220.0, 0.0)
		_game.debug_press_back()
		# End ride is pause index 6 on a free ride.
		for _step in 6:
			_game.debug_menu_action("down")
		_game.debug_menu_action("accept")
		_game.debug_menu_action("right")
		_game.debug_menu_action("accept")
	elif kind == "bots":
		_game.debug_show_title()
		_game.debug_start_ride()
		_game.debug_seek(180.0, 180.0, 0.0)
	elif kind == "workout-picker":
		_game.debug_show_title()
		_focus_title("Workout")
		_game.debug_menu_action("accept")
	elif kind == "workout-hud":
		_game.debug_show_title()
		_game.debug_select_workout(0)
		_game.debug_start_ride()
		_game.debug_seek(80.0, 180.0, 0.0)
	elif kind == "settings-extras":
		_game.debug_show_title()
		_focus_title("Settings")
		_game.debug_menu_action("accept")
		_settings_focus("Music folder")
	elif kind == "kit":
		_game.debug_show_title()
		_game.debug_set_kit(str(_views()[_view][0]))
		_game.debug_start_ride()
		_game.debug_seek(40.0, 160.0, 0.0)
	elif kind == "banner":
		_game.debug_show_title()
		_game.debug_start_ride()
		_game.debug_seek(float(_views()[_view][1]), 180.0, 0.0)
	elif kind == "peloton":
		_game.debug_show_title()
		_game.debug_start_ride()
		_game.debug_seek(float(_views()[_view][1]), 220.0, 0.0)
		_game.debug_show_fish()
	elif kind == "workout-green":
		_game.debug_show_title()
		# Workout index 2 is Sweet spot (3x10 min @ 91% FTP = 182 W at 200 W FTP).
		_game.debug_select_workout(2)
		_game.debug_start_ride()
		_game.debug_seek(2510.0, 182.0, 0.0)
		_game.debug_advance(30.0)
	elif kind == "desert":
		_game.debug_show_title()
		_game.debug_select_workout(-1)
		_game.debug_load_course("redrock_caldera", 0, 0)
		_game.debug_start_ride()
		_game.debug_seek(float(_views()[_view][1]), 220.0, 0.0)
	elif kind == "progress":
		_game.debug_show_title()
		_focus_title("Progress")
		_game.debug_menu_action("accept")
	elif kind == "saved" or kind == "unsaved":
		_game.debug_show_title()
		_game.debug_start_ride()
		_game.debug_set_target_power(300.0)
		if kind == "saved":
			_game.debug_advance(80.0)
		_game.debug_press_back()
		# End ride is pause index 6 on a free ride.
		for _step in 6:
			_game.debug_menu_action("down")
		_game.debug_menu_action("accept")
		_game.debug_menu_action("right")
		_game.debug_menu_action("accept")
	elif kind == "summary":
		# End ride is pause index 6 on a free ride.
		_game.debug_menu_action("back")
		for _step in 6:
			_game.debug_menu_action("down")
		_game.debug_menu_action("accept")
		_game.debug_menu_action("right")
		_game.debug_menu_action("accept")
	elif kind.begins_with("lane"):
		_game.debug_start_ride()
		_game.debug_set_lane(int(kind.substr(4)))
	elif kind == "sigrid":
		_game.debug_start_ride()
		_game.debug_set_rider("sigrid")
	elif kind == "heart":
		_game.debug_show_title()
		_focus_title("Heart rate")
		_game.debug_menu_action("accept")
	elif kind == "confirm":
		_game.debug_show_title()
		_game.debug_start_ride()
		_game.debug_press_back()
		# End ride is pause index 6 on a free ride.
		for _step in 6:
			_game.debug_menu_action("down")
		_game.debug_menu_action("accept")
	elif kind == "badge":
		_game.debug_start_ride()
		_game.debug_trainer_label("Tacx Neo 2T 56327", "Resistance on")
		_game.debug_show_controllers("2")
	elif kind == "lanehint":
		_game.debug_start_ride()
	elif kind.begins_with("fp-"):
		var rider := "sigrid" if kind.begins_with("fp-sigrid") else "nils"
		var slot := int(kind.substr(kind.length() - 1))
		_game.debug_start_ride()
		_game.debug_set_rider(rider)
		_game.debug_set_lane(slot)
	elif kind == "rider-row":
		_game.debug_menu_open()
		_settings_focus("Rider weight")
	elif kind == "pairing":
		_game.debug_menu_open()
		_game.debug_menu_action("accept")
		_game.debug_advance(0.35)
	elif kind == "connected" or kind == "hud":
		_game.debug_menu_open()
		_game.debug_menu_action("accept")
		_game.debug_advance(0.35)
		_game.debug_menu_action("accept")
		_game.debug_advance(0.6)
		if kind == "hud":
			_game.debug_menu_close()
	elif (
		kind == "pr-letters"
		or kind == "pr-trophy"
		or kind == "pr-letters-blast"
		or kind == "pr-trophy-spread"
	):
		var emblem := "letters"
		var advance_s := 0.55
		if kind == "pr-trophy" or kind == "pr-trophy-spread":
			emblem = "trophy"
		if kind == "pr-letters-blast":
			advance_s = 0.18
		elif kind == "pr-trophy-spread":
			advance_s = 1.10
		_game.debug_celebrate_pr(emblem)
		_game.debug_advance(advance_s)
		_settle_needed = 18


func _focus_title(label: String) -> void:
	if not _game.debug_focus_title_label(label):
		push_error("title row missing: %s" % label)


const SETTINGS_SECTION_HEADERS: PackedStringArray = [
	"Hardware",
	"Rider & zones",
	"Ride",
	"Display",
	"Audio",
	"Announcer",
	"Connections",
]


func _is_settings_section_header(row: String) -> bool:
	return SETTINGS_SECTION_HEADERS.has(row)


func _settings_expand_header_if_collapsed() -> void:
	_game.debug_menu_action("down")
	var after := str(_game.debug_menu_row())
	if _is_settings_section_header(after):
		_game.debug_menu_action("up")
		_game.debug_menu_action("accept")
		_game.debug_menu_action("down")


func _settings_focus(prefix: String) -> void:
	for _attempt in 48:
		var row := str(_game.debug_menu_row())
		if row.begins_with(prefix):
			return
		if _is_settings_section_header(row):
			_settings_expand_header_if_collapsed()
		else:
			_game.debug_menu_action("down")
	push_error("settings row missing prefix: %s" % prefix)


func _on_set_frame(dt_ms: float) -> void:
	if _seen < 3:
		return
	if _wait_load_kind != "":
		if _game.debug_is_course_loading():
			if Time.get_ticks_msec() - _load_started_ms > 60000:
				push_error("async course load timed out for %s" % _wait_load_kind)
				_release()
				quit(1)
			return
		var view: Array = _views()[_view]
		if _wait_load_kind == "async-gravel-title" or _wait_load_kind == "async-millbrook-title":
			_game.debug_start_ride()
			_game.debug_seek(28.0, 40.0, 0.0)
			_game.debug_park_title()
		elif _wait_load_kind == "async-millbrook-ride" or _wait_load_kind == "async-redrock-ride":
			_game.debug_select_workout(-1)
			_game.debug_start_ride()
			_game.debug_seek(float(view[1]), _power, 0.0)
			_game.debug_set_first_person(false)
		_wait_load_kind = ""
		_view_samples.clear()
		_settle = 1
		return
	if _settle == 0:
		if _view >= _views().size():
			if RenderingServer.frame_post_draw.is_connected(_on_drawn):
				RenderingServer.frame_post_draw.disconnect(_on_drawn)
			print("PENGUIN_PASS_SET_DONE")
			_release()
			quit(0)
			return
		var view: Array = _views()[_view]
		_viewport.size = Vector2i(int(view[3]), int(view[4]))
		var kind := str(view[5]) if view.size() > 5 else "ride"
		if kind == "async-gravel-title":
			_game.debug_show_title()
			if not _game.debug_load_course("gravel", 10, 7):
				push_error("failed to load gravel 10 km generated course")
				_release()
				quit(1)
				return
			_wait_load_kind = kind
			_load_started_ms = Time.get_ticks_msec()
			_settle = 1
			return
		if kind == "async-millbrook-ride" or kind == "async-millbrook-title":
			_game.debug_show_title()
			if not _game.debug_load_course("millbrook_crossing", 0, 0):
				push_error("failed to load millbrook_crossing")
				_release()
				quit(1)
				return
			_wait_load_kind = kind
			_load_started_ms = Time.get_ticks_msec()
			_settle = 1
			return
		if kind == "async-redrock-ride":
			_game.debug_show_title()
			if not _game.debug_load_course("redrock_caldera", 0, 0):
				push_error("failed to load redrock_caldera")
				_release()
				quit(1)
				return
			_wait_load_kind = kind
			_load_started_ms = Time.get_ticks_msec()
			_settle = 1
			return
		if kind != "title" and kind != "course":
			_game.debug_start_ride()
		_game.debug_seek(float(view[1]), _power, 0.0)
		_game.debug_set_first_person(bool(view[2]))
		_settle_needed = 12
		_pose(kind)
		_view_samples.clear()
		_settle = 1
		return
	_settle += 1
	if _settle > 3:
		_view_samples.append(dt_ms)
	if _settle < _settle_needed:
		return
	var view: Array = _views()[_view]
	var path := _dir.path_join(str(view[0]) + ".png")
	if _save(path) != OK:
		quit(1)
		return
	if _view_samples.size() > 0:
		var copy := _view_samples.duplicate()
		copy.sort()
		var total := 0.0
		for sample in copy:
			total += sample
		var p95 := int(float(copy.size() - 1) * 0.95)
		print(
			"PENGUIN_PASS_VIEW %s n=%d avg=%.2f p95=%.2f max=%.2f"
			% [view[0], copy.size(), total / float(copy.size()), copy[p95], copy[copy.size() - 1]]
		)
	_view += 1
	_settle = 0


func _load_tour_stops() -> bool:
	var file := FileAccess.open(_tour_file, FileAccess.READ)
	if file == null:
		push_error("could not open tour file: %s" % _tour_file)
		return false
	_tour_stops.clear()
	while not file.eof_reached():
		var raw := file.get_line().strip_edges()
		if raw.is_empty() or raw.begins_with("#"):
			continue
		var parts := raw.split(",")
		if parts.size() < 3:
			push_error("invalid tour stop line (expected name,distance_m,camera): %s" % raw)
			file.close()
			return false
		_tour_stops.append([
			parts[0].strip_edges(),
			float(parts[1].strip_edges()),
			parts[2].strip_edges(),
		])
	file.close()
	if _tour_stops.is_empty():
		push_error("tour file has no stops: %s" % _tour_file)
		return false
	return true


func _tour_bench_draws_and_gpu() -> Array:
	var rid := _viewport.get_viewport_rid()
	var visible := RenderingServer.VIEWPORT_RENDER_INFO_TYPE_VISIBLE
	var shadow := RenderingServer.VIEWPORT_RENDER_INFO_TYPE_SHADOW
	var draws_kind := RenderingServer.VIEWPORT_RENDER_INFO_DRAW_CALLS_IN_FRAME
	var draws := (
		RenderingServer.viewport_get_render_info(rid, visible, draws_kind)
		+ RenderingServer.viewport_get_render_info(rid, shadow, draws_kind)
	)
	var gpu_ms := RenderingServer.viewport_get_measured_render_time_gpu(rid)
	return [draws, gpu_ms]


func _on_tour_frame(dt_ms: float) -> void:
	if _seen < 3:
		return
	if not _tour_loaded:
		if not _tour_course_requested:
			_tour_course_requested = true
			if not _course.is_empty():
				_game.debug_show_title()
				if not _game.debug_load_course(_course, 0, 0):
					push_error("failed to load course: %s" % _course)
					_release()
					quit(1)
					return
				_load_started_ms = Time.get_ticks_msec()
		if _game.debug_is_course_loading():
			if Time.get_ticks_msec() - _load_started_ms > 60000:
				push_error("course load timed out for %s" % _course)
				_release()
				quit(1)
			return
		_tour_loaded = true
		_view = 0
		_settle = 0
		return
	if _game.debug_is_course_loading():
		if Time.get_ticks_msec() - _load_started_ms > 60000:
			push_error("course load timed out for %s" % _course)
			_release()
			quit(1)
		return
	if _settle == 0:
		if _view >= _tour_stops.size():
			if process_frame.is_connected(_on_drawn):
				process_frame.disconnect(_on_drawn)
			if _bench:
				_print_tour_bench_summary()
			print("PENGUIN_PASS_TOUR_DONE")
			_release()
			quit(0)
			return
		var stop: Array = _tour_stops[_view]
		_viewport.size = Vector2i(_width, _height)
		_game.debug_menu_close()
		_game.debug_start_ride()
		_game.debug_seek(float(stop[1]), _power, 0.0)
		_game.debug_set_camera(str(stop[2]))
		_view_samples.clear()
		_settle = 1
		return
	_settle += 1
	if _bench:
		const TOUR_BENCH_WARMUP := 30
		if _settle <= TOUR_BENCH_WARMUP:
			return
		if _settle <= TOUR_BENCH_WARMUP + _tour_frames:
			var metrics := _tour_bench_draws_and_gpu()
			_view_samples.append(dt_ms)
			_tour_bench_samples.append(dt_ms)
			_tour_draw_samples.append(metrics[0])
			_tour_gpu_samples.append(metrics[1])
			return
	else:
		if _settle > 3:
			_view_samples.append(dt_ms)
		if _settle < 12:
			return
	var stop: Array = _tour_stops[_view]
	if not _bench:
		var path := _dir.path_join(str(stop[0]) + ".png")
		if _save(path) != OK:
			_release()
			quit(1)
			return
	if _view_samples.size() > 0:
		var copy := _view_samples.duplicate()
		copy.sort()
		var total := 0.0
		for sample in copy:
			total += sample
		var p95 := int(float(copy.size() - 1) * 0.95)
		print(
			"PENGUIN_PASS_TOUR_STOP %s dist=%.1f cam=%s n=%d avg=%.2f p95=%.2f"
			% [stop[0], float(stop[1]), stop[2], copy.size(), total / float(copy.size()), copy[p95]]
		)
	_view += 1
	_settle = 0


func _print_tour_bench_summary() -> void:
	if _game.has_method("debug_stream_stats"):
		var stats: Variant = _game.call("debug_stream_stats")
		if stats is Dictionary:
			print(
				"PENGUIN_PASS_TOUR_STREAM chunks=%s scenery=%s landmarks=%s worst_ms=%s"
				% [
					stats.get("chunks", 0),
					stats.get("scenery", 0),
					stats.get("landmarks", 0),
					stats.get("worst_ms", 0),
				]
			)
	if _tour_bench_samples.is_empty():
		print(
			"PENGUIN_PASS_TOUR_BENCH ready_ms=%d stops=%d n=0 avg=0.00 p95=0.00 max=0.00 draws=0.0 gpu=0.000"
			% [_game.debug_ready_ms(), _tour_stops.size()]
		)
		return
	var copy := _tour_bench_samples.duplicate()
	copy.sort()
	var total := 0.0
	for sample in copy:
		total += sample
	var p95 := int(float(copy.size() - 1) * 0.95)
	print(
		"PENGUIN_PASS_TOUR_BENCH ready_ms=%d stops=%d n=%d avg=%.2f p95=%.2f max=%.2f draws=%.1f gpu=%.3f"
		% [
			_game.debug_ready_ms(),
			_tour_stops.size(),
			copy.size(),
			total / float(copy.size()),
			copy[p95],
			copy[copy.size() - 1],
			_avg_ints(_tour_draw_samples),
			_avg_floats(_tour_gpu_samples),
		]
	)


func _avg_ints(values: Array[int]) -> float:
	if values.is_empty():
		return 0.0
	var total := 0.0
	for value in values:
		total += float(value)
	return total / float(values.size())


func _avg_floats(values: Array[float]) -> float:
	if values.is_empty():
		return 0.0
	var total := 0.0
	for value in values:
		total += value
	return total / float(values.size())


func _save(path: String) -> int:
	var image := _viewport.get_texture().get_image()
	if image == null or image.get_width() == 0:
		push_error("viewport image was empty")
		return FAILED
	var dir := path.get_base_dir()
	if not dir.is_empty():
		DirAccess.make_dir_recursive_absolute(dir)
	var err := image.save_png(path)
	if err != OK:
		push_error("save_png failed: %s" % err)
		return err
	print("PENGUIN_PASS_SHOT %s %dx%d" % [path, image.get_width(), image.get_height()])
	return OK


func _finish(last_ms: float) -> void:
	if RenderingServer.frame_post_draw.is_connected(_on_drawn):
		RenderingServer.frame_post_draw.disconnect(_on_drawn)
	if _save(_out) != OK:
		quit(1)
		return
	if _bench and _samples.size() > 0:
		_samples.sort()
		var total := 0.0
		for sample in _samples:
			total += sample
		var avg := total / float(_samples.size())
		var p95_index := int(float(_samples.size() - 1) * 0.95)
		print(
			"PENGUIN_PASS_FRAME_MS n=%d min=%.2f avg=%.2f p95=%.2f max=%.2f last=%.2f"
			% [
				_samples.size(),
				_samples[0],
				avg,
				_samples[p95_index],
				_samples[_samples.size() - 1],
				last_ms,
			]
		)
	_release()
	quit(0)

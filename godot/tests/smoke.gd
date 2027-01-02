extends SceneTree

## Headless check: the extension loads, the ride moves, and missing sensors
## render as an em dash. A failed check quits non-zero and skips the sentinel.

func _init() -> void:
	# ./x smoke cannot forward arguments after `--`. Set the same switches
	# the command line would, before the scene is added, so this process
	# never opens Bluetooth and never reads the owner's settings.
	var settings_dir := "/tmp/penguin-pass-smoke-%d" % OS.get_process_id()
	DirAccess.make_dir_recursive_absolute(settings_dir)
	var settings_path := settings_dir.path_join("settings.toml")
	var settings_file := FileAccess.open(settings_path, FileAccess.WRITE)
	if settings_file == null:
		_fail("could not write the temp settings file")
		return
	settings_file.store_string("this is not toml [[[\n")
	settings_file.close()
	print("PENGUIN_PASS_SMOKE note: intentionally writing invalid settings.toml to verify fallback warning")
	OS.set_environment("PENGUIN_PASS_SETTINGS", settings_path)
	_settings_path = settings_path
	OS.set_environment("PENGUIN_PASS_FAKE_TRAINER", "1")
	OS.set_environment("PENGUIN_PASS_DASHBOARD_PORT", "0")
	OS.set_environment("PENGUIN_PASS_DASHBOARD_LOOPBACK", "1")
	OS.set_environment("PENGUIN_PASS_NO_MUSIC", "1")
	OS.set_environment("PENGUIN_PASS_NO_SOUND", "1")
	var version := _probe()
	if version.is_empty():
		return
	var packed := load("res://main.tscn") as PackedScene
	if packed == null:
		_fail("main.tscn failed to load")
		return
	var game := packed.instantiate()
	if game == null:
		_fail("main scene failed to instantiate")
		return
	# `_ready` is deferred when the node is added from SceneTree._init.
	# Exercise the ride on the first process frame, after the scene has built.
	root.add_child(game)
	_game = game
	_version = version
	process_frame.connect(_on_frame)


var _game: Node
var _version := ""
var _ran := false
var _settings_path := ""


func _on_frame() -> void:
	if _ran:
		return
	_ran = true
	await _exercise(_game, _version)


func _probe() -> String:
	var penguin_class := &"PenguinPass"
	if not ClassDB.class_exists(penguin_class):
		_fail("PenguinPass is not registered")
		return ""
	if not ClassDB.class_exists(&"Game"):
		_fail("Game is not registered")
		return ""
	var instance = ClassDB.instantiate(penguin_class)
	if instance == null:
		_fail("PenguinPass could not be instantiated")
		return ""
	var version := str(instance.version())
	if instance is Node:
		instance.free()
	return version


func _exercise(game: Node, version: String) -> void:
	# Debug Game::_ready takes about 3 s on the development desktop and an
	# estimated 5-9 s on shared CI runners. The budget is about twice the
	# slowest CI estimate.
	var ready_budget_ms := 20000
	if int(game.debug_ready_ms()) > ready_budget_ms:
		_fail("ready took %s ms (budget %s ms)" % [game.debug_ready_ms(), ready_budget_ms])
		return
	if str(game.debug_screen()) != "title":
		_fail("launch screen is '%s', expected title" % game.debug_screen())
		return
	var held: float = game.distance_m()
	game.debug_advance(1.0)
	if float(game.distance_m()) > held + 0.05:
		_fail("the rider moved on the title screen")
		return
	if game.debug_music_tracks() < 1:
		_fail("music player has no tracks")
		return
	if str(game.debug_music_scene()) != "title":
		_fail("title music did not start: %s" % game.debug_music_scene())
		return
	if not _settings_hides(game):
		return
	game.debug_start_ride()
	if str(game.debug_screen()) != "ride":
		_fail("Start did not begin the ride: %s" % game.debug_screen())
		return
	if str(game.debug_music_scene()) != "ride":
		_fail("ride music did not start: %s" % game.debug_music_scene())
		return
	game.debug_set_target_power(200.0)
	for _i in 180:
		game.debug_advance(1.0 / 60.0)
	var distance: float = game.distance_m()
	if distance <= 5.0:
		_fail("distance did not increase: %s" % distance)
		return
	if str(game.hud_power_text()) != "200":
		_fail("power label '%s'" % game.hud_power_text())
		return
	if str(game.hud_cadence_text()) != "85":
		_fail("cadence label '%s'" % game.hud_cadence_text())
		return
	if str(game.hud_heart_text()) != "—":
		_fail("heart rate should be an em dash, got '%s'" % game.hud_heart_text())
		return
	if float(game.speed_kph()) <= 5.0:
		_fail("speed did not rise: %s" % game.speed_kph())
		return
	var speed_text := str(game.hud_speed_text())
	if speed_text.find(".") < 0:
		_fail("speed should show one decimal, got '%s'" % speed_text)
		return
	var grade_text := str(game.hud_grade_text())
	if grade_text.find(".") < 0:
		_fail("grade should show one decimal, got '%s'" % grade_text)
		return
	var rider_at: Vector3 = game.rider_position()
	var course_at: Vector3 = game.course_position()
	# Start is about 1.9 m into the right lane. The right asphalt edge is 2.65 m
	# from the centre, so 4 m still means the bike is on the ribbon.
	if rider_at.distance_to(course_at) > 4.0:
		_fail("rider is not on the course: %s vs %s" % [rider_at, course_at])
		return
	var grade_label := str(game.hud_grade_text())
	var grade_value := float(game.grade_pct())
	if abs(float(grade_label) - grade_value) > 0.15:
		_fail("grade label '%s' does not match %s" % [grade_label, grade_value])
		return
	if str(game.hud_elevation_text()) == "—":
		_fail("elevation should be a number")
		return
	if int(game.profile_point_count()) < 2:
		_fail("elevation profile is empty")
		return
	if int(game.lap()) < 1:
		_fail("lap should be at least 1 after moving")
		return
	var stream_stats: Dictionary = game.debug_stream_stats()
	var planned_crowds: Dictionary = stream_stats.get("crowds", {})
	var lap_len: float = game.course_length_m()
	var far_crowd_name := ""
	var far_crowd_m := 0.0
	for crowd_name in planned_crowds:
		var crowd_m := float(planned_crowds[crowd_name])
		if crowd_name == "StartFinishCrowd":
			continue
		if crowd_m > 3000.0 and (lap_len - crowd_m) > 3000.0:
			far_crowd_name = crowd_name
			far_crowd_m = crowd_m
			break
	if far_crowd_name.is_empty():
		_fail("no planned crowd pocket > 3000 m from start and lap end")
		return
	game.debug_seek(far_crowd_m, 400.0, 0.0)
	var loaded_far := false
	var start_crowd_unloaded := not planned_crowds.has("StartFinishCrowd")
	for _fi in 240:
		game.debug_advance(1.0 / 60.0)
		stream_stats = game.debug_stream_stats()
		var loaded_crowds: PackedStringArray = stream_stats.get("loaded_crowds", PackedStringArray())
		if planned_crowds.has("StartFinishCrowd"):
			start_crowd_unloaded = not loaded_crowds.has("StartFinishCrowd")
		if loaded_crowds.has(far_crowd_name) and start_crowd_unloaded:
			loaded_far = true
			break
	if not loaded_far:
		_fail("far crowd '%s' not loaded after seek to %.0f m" % [far_crowd_name, far_crowd_m])
		return
	var world := game.get_node_or_null("World")
	if world == null:
		_fail("World node missing for crowd streaming check")
		return
	var crowds_parent := world.get_node_or_null("Crowds")
	if crowds_parent == null or not crowds_parent.has_node(far_crowd_name):
		_fail("crowd group '%s' missing under World/Crowds" % far_crowd_name)
		return
	if planned_crowds.has("StartFinishCrowd"):
		var loaded_after: PackedStringArray = stream_stats.get("loaded_crowds", PackedStringArray())
		if loaded_after.has("StartFinishCrowd"):
			_fail("StartFinishCrowd should stay unloaded far from the start")
			return
	for _si in 2:
		game.debug_advance(1.0 / 60.0)
	stream_stats = game.debug_stream_stats()
	var shadow_missing := int(stream_stats.get("shadow_missing", 0))
	if shadow_missing != 0:
		var missing_names: PackedStringArray = stream_stats.get(
			"shadow_missing_names", PackedStringArray()
		)
		_fail("shadow_missing %s inside 72 m: %s" % [shadow_missing, missing_names])
		return
	var shadow_casting := int(stream_stats.get("shadow_casting", 0))
	if shadow_casting <= 0:
		_fail("shadow_casting %s, expected > 0 near far crowd" % shadow_casting)
		return
	game.debug_seek(game.course_length_m() + 40.0, 400.0, 0.0)
	if int(game.lap()) < 2:
		_fail("a full lap should increment the lap counter, got %s" % game.lap())
		return
	if str(game.hud_status_text()).find("Simulated") < 0:
		_fail("status line missing, got '%s'" % game.hud_status_text())
		return
	game.debug_set_target_power(9999.0)
	if abs(float(game.power_w()) - 1500.0) > 0.01:
		_fail("power did not clamp to 1500: %s" % game.power_w())
		return
	game.debug_set_target_power(-50.0)
	if abs(float(game.power_w())) > 0.01:
		_fail("power did not clamp to 0: %s" % game.power_w())
		return
	game.debug_advance(1.0 / 60.0)
	if str(game.hud_cadence_text()) != "0":
		_fail("coasting cadence should be 0, got '%s'" % game.hud_cadence_text())
		return
	game.debug_show_missing_cadence()
	if str(game.hud_cadence_text()) != "—":
		_fail("missing cadence should be an em dash, got '%s'" % game.hud_cadence_text())
		return
	if str(game.hud_heart_text()) != "—":
		_fail("missing heart rate should be an em dash, got '%s'" % game.hud_heart_text())
		return
	if str(game.hud_power_text()) == "—":
		_fail("power is not a missing sensor")
		return
	if str(game.theme_name()) != "alpine":
		_fail("theme name '%s'" % game.theme_name())
		return
	if game.theme_fell_back():
		_fail("alpine theme should load")
		return
	if not game.debug_bad_theme_falls_back():
		_fail("a broken theme was accepted")
		return
	if game.scatter_count() < 10:
		_fail("scatter placed too little: %s" % game.scatter_count())
		return
	if game.scatter_checksum() != game.debug_scatter_checksum_again():
		_fail("scatter checksum changed between runs")
		return
	if game.scatter_road_violations() != 0:
		_fail("scatter sits on the road: %s" % game.scatter_road_violations())
		return
	if game.wheel_angle() < 1.0:
		_fail("wheels did not turn: %s" % game.wheel_angle())
		return
	if game.crank_angle() < 0.5:
		_fail("cranks did not turn: %s" % game.crank_angle())
		return
	var crank_stopped: float = game.crank_angle()
	game.debug_set_target_power(0.0)
	game.debug_advance(0.4)
	if abs(float(game.crank_angle()) - crank_stopped) > 0.01:
		_fail("cranks moved while coasting")
		return
	game.debug_set_target_power(200.0)
	for _i in range(90):
		game.debug_advance(1.0 / 60.0)
	if float(game.speed_kph()) <= 5.0:
		_fail("bike did not accelerate: %s" % game.speed_kph())
		return
	game.debug_set_brake(1.0)
	for _i in range(180):
		game.debug_advance(1.0 / 60.0)
	if float(game.speed_kph()) >= 0.1:
		_fail("brake did not stop the bike: %s" % game.speed_kph())
		return
	game.debug_set_brake(0.0)
	game.debug_set_target_power(0.0)
	if not game.unknown_kind_is_empty():
		_fail("unknown scatter kind resolved to a mesh")
		return
	var assets := str(game.asset_line())
	if not assets.begins_with("PENGUIN_PASS_ASSETS models="):
		_fail("asset line missing: %s" % assets)
		return
	if assets.find("textures=") < 0 or assets.find("sky=") < 0:
		_fail("asset line incomplete: %s" % assets)
		return
	var sound_line := str(game.sound_line())
	if sound_line.find("PENGUIN_PASS_SOUND") < 0 or sound_line.find("missing=0") < 0:
		_fail("sound files did not load: %s" % sound_line)
		return
	var manifests := DirAccess.open("res://assets/manifests")
	if manifests != null and game.asset_model_count() < 1:
		_fail("manifests present but no models parsed")
		return
	if str(game.settings_warning()).find("could not parse") < 0:
		_fail("corrupt settings did not warn: '%s'" % game.settings_warning())
		return
	if not _menu_and_trainer(game):
		return
	if not _pr_celebration(game):
		return
	if not _ride_together(game):
		return
	if not _end_and_course(game):
		return
	if not await _generator_editor(game):
		return
	if not await _async_course_load(game):
		return
	if game is Node:
		game.free()
	print("PENGUIN_PASS_SMOKE_OK %s" % version)
	quit(0)


func _menu_and_trainer(game: Node) -> bool:
	game.debug_menu_open()
	if not game.debug_menu_open_state():
		_fail("menu did not open")
		return false
	if str(game.debug_menu_title()) != "Settings":
		_fail("menu title '%s'" % game.debug_menu_title())
		return false
	if not _settings_focus(game, "Trainer difficulty"):
		return false
	game.debug_menu_action("left")
	if abs(float(game.debug_difficulty()) - 0.45) > 0.001:
		_fail("difficulty did not step to 45 percent: %s" % game.debug_difficulty())
		return false
	if not _settings_focus(game, "Rider weight"):
		return false
	game.debug_menu_action("right")
	if abs(float(game.debug_rider_mass_kg()) - 75.5) > 0.01:
		_fail("rider mass did not step: %s" % game.debug_rider_mass_kg())
		return false
	game.debug_menu_close()
	if game.debug_menu_open_state():
		_fail("menu did not close")
		return false
	var saved := FileAccess.get_file_as_string(str(game.settings_file()))
	if saved.find("75.5") < 0:
		_fail("settings file did not store the new weight: %s" % saved)
		return false
	if abs(float(game.debug_reload_settings()) - 75.5) > 0.01:
		_fail("a second load did not read the weight back")
		return false
	game.debug_menu_open()
	game.debug_menu_action("accept")
	game.debug_advance(0.35)
	var found := str(game.debug_discovered())
	if found.find("Fake Neo 2T") < 0 or found.find("Fake Kickr") < 0:
		_fail("fake trainers were not listed: %s" % found)
		return false
	if not found.begins_with("Fake Neo 2T"):
		_fail("strongest trainer should be first: %s" % found)
		return false
	game.debug_menu_action("accept")
	game.debug_advance(0.4)
	if str(game.debug_status_line()).find("connected") < 0:
		_fail("fake trainer did not connect: %s" % game.debug_status_line())
		return false
	if str(game.hud_power_text()) != "210":
		_fail("trainer power did not reach the HUD: %s" % game.hud_power_text())
		return false
	if str(game.hud_heart_text()) != "142":
		_fail("trainer heart rate did not reach the HUD: %s" % game.hud_heart_text())
		return false
	var grade := float(game.grade_pct()) * float(game.debug_difficulty())
	var sent := float(game.debug_fake_grade())
	if abs(sent - grade) > 0.15:
		_fail("grade command %s is not road grade times difficulty %s" % [sent, grade])
		return false
	var commands: int = game.debug_fake_grade_count()
	# Pairing was opened from Trainer (row 0), so Back returns there.
	# One Down is Resistance follows the road.
	game.debug_menu_action("back")
	game.debug_menu_action("down")
	game.debug_menu_action("accept")
	game.debug_advance(0.5)
	if int(game.debug_fake_grade_count()) != commands:
		_fail("grade commands continued while resistance was off")
		return false
	if game.debug_control_trainer():
		_fail("resistance toggle did not turn off")
		return false
	game.debug_menu_action("accept")
	game.debug_advance(0.5)
	if not game.debug_control_trainer():
		_fail("resistance toggle did not turn back on")
		return false
	# Up to Trainer, then into pairing. Three Downs reaches Disconnect.
	game.debug_menu_action("up")
	game.debug_menu_action("accept")
	game.debug_menu_action("down")
	game.debug_menu_action("down")
	game.debug_menu_action("down")
	game.debug_menu_action("accept")
	game.debug_advance(0.2)
	if str(game.debug_status_line()).find("Simulated") < 0:
		_fail("disconnect did not return to the simulated rider: %s" % game.debug_status_line())
		return false
	var blocked := "/tmp/penguin-pass-smoke-dir-%d" % OS.get_process_id()
	DirAccess.make_dir_recursive_absolute(blocked)
	game.debug_set_settings_path(blocked)
	# Back from pairing returns to Trainer. One Down still saves a change.
	game.debug_menu_action("back")
	game.debug_menu_action("down")
	game.debug_menu_action("right")
	if str(game.debug_menu_detail()).find("Could not save") < 0:
		_fail("a failed save did not show a message: %s" % game.debug_menu_detail())
		return false
	game.debug_set_settings_path(_settings_path)
	game.debug_use_no_bluetooth()
	game.debug_menu_open()
	game.debug_menu_action("accept")
	if str(game.debug_status_line()).find("Bluetooth unavailable") < 0:
		_fail("no-bluetooth did not report unavailable: %s" % game.debug_status_line())
		return false
	var before: float = game.distance_m()
	game.debug_set_target_power(200.0)
	game.debug_advance(1.0)
	if float(game.distance_m()) <= before:
		_fail("ride stopped when Bluetooth was unavailable")
		return false
	return true


func _settings_hides(game: Node) -> bool:
	# Title → Settings → Escape. The panel node must hide, not only the state.
	game.debug_show_title()
	if not game.debug_focus_title_label("Settings"):
		_fail("could not focus Settings on the title")
		return false
	game.debug_menu_action("accept")
	if not game.debug_settings_visible():
		_fail("settings panel did not show from the title")
		return false
	var quiet: float = game.debug_music_bus_db()
	if not _settings_focus(game, "Music volume"):
		return false
	game.debug_menu_action("right")
	if abs(float(game.debug_music_bus_db()) - quiet) < 0.05:
		_fail("music volume did not change the bus")
		return false
	game.debug_press_back()
	if game.debug_settings_visible():
		_fail("settings panel stayed visible after Escape from the title")
		return false
	if str(game.debug_screen()) != "title":
		_fail("Escape from settings did not return to the title")
		return false
	# Trainer is a Rider child. That pairing page is direct, so one Back
	# closes Settings and returns to the title.
	game.debug_show_title()
	if not game.debug_focus_title_label("Trainer"):
		_fail("could not focus Trainer on the title")
		return false
	game.debug_menu_action("accept")
	if not game.debug_settings_visible():
		_fail("trainer panel did not show")
		return false
	game.debug_press_back()
	if game.debug_settings_visible():
		_fail("trainer panel stayed visible after Back from the title")
		return false
	if str(game.debug_screen()) != "title":
		_fail("Back from the trainer list did not return to the title: %s" % game.debug_screen())
		return false
	game.debug_clear_trainer()
	# Ride → pause → Settings (pause index 3) → the same back key.
	game.debug_show_title()
	game.debug_start_ride()
	game.debug_press_back()
	game.debug_menu_action("down")
	game.debug_menu_action("down")
	game.debug_menu_action("down")
	game.debug_menu_action("accept")
	if not game.debug_settings_visible():
		_fail("settings panel did not show from the pause menu")
		return false
	game.debug_press_back()
	if game.debug_settings_visible():
		_fail("settings panel stayed visible after Escape from a ride")
		return false
	if str(game.debug_screen()) != "pause":
		_fail("Escape from settings did not return to pause: %s" % game.debug_screen())
		return false
	game.debug_show_title()
	return true


func _pr_celebration(game: Node) -> bool:
	game.debug_menu_close()
	game.debug_start_ride()
	var celebrate := game.get_node_or_null("PrCelebrate")
	if celebrate == null:
		_fail("PrCelebrate overlay node is missing")
		return false
	if celebrate.visible:
		_fail("PrCelebrate should start hidden")
		return false
	var letters := celebrate.get_node_or_null("EmblemStage/PrLetters")
	var trophy := celebrate.get_node_or_null("EmblemStage/PrTrophy")
	if letters == null or trophy == null:
		_fail("PrCelebrate emblem nodes are missing")
		return false
	game.debug_celebrate_pr("letters")
	game.debug_advance(0.1)
	if not celebrate.visible or not letters.visible or trophy.visible:
		_fail("PR letters preview did not show cleanly")
		return false
	game.debug_celebrate_pr("trophy")
	game.debug_advance(0.1)
	if not celebrate.visible or not trophy.visible or letters.visible:
		_fail("PR trophy preview did not show cleanly")
		return false
	game.debug_advance(3.1)
	if celebrate.visible:
		_fail("PR celebration did not expire after 3 s")
		return false
	game.debug_celebrate_pr("letters")
	game.debug_press_back()
	game.debug_advance(0.05)
	if celebrate.visible:
		_fail("PR celebration stayed visible on pause")
		return false
	return true


func _ride_together(game: Node) -> bool:
	game.debug_park_title()
	if not game.debug_focus_title_label("Ride together"):
		_fail("could not focus Ride together on the title")
		return false
	game.debug_menu_action("accept")
	if not game.debug_together_open():
		_fail("ride together did not open")
		return false
	if str(game.debug_together_title()) != "Ride together":
		_fail("ride together title '%s'" % game.debug_together_title())
		return false
	var rows: PackedStringArray = game.debug_together_rows()
	if rows.size() < 2:
		_fail("ride together has too few rows: %s" % rows)
		return false
	if str(rows[0]) != "Host on this network":
		_fail("non-Steam host row '%s'" % rows[0])
		return false
	if str(rows[1]) != "Join an address":
		_fail("non-Steam address row '%s'" % rows[1])
		return false
	game.debug_menu_action("back")
	if game.debug_together_open():
		_fail("ride together stayed open after Back")
		return false
	if str(game.debug_screen()) != "title":
		_fail("Back did not return to the title: %s" % game.debug_screen())
		return false
	game.debug_show_title()
	return true


func _end_and_course(game: Node) -> bool:
	game.debug_menu_close()
	game.debug_start_ride()
	if str(game.debug_screen()) != "ride":
		_fail("start ride before pause check: %s" % game.debug_screen())
		return false
	game.debug_menu_action("back")
	if str(game.debug_screen()) != "pause":
		_fail("pause did not open: %s" % game.debug_screen())
		return false
	game.debug_menu_action("down")
	game.debug_menu_action("down")
	game.debug_menu_action("down")
	game.debug_menu_action("accept")
	if str(game.debug_menu_title()) != "Settings":
		_fail("settings did not open from pause: %s" % game.debug_menu_title())
		return false
	# Back returns to Pause on Settings (index 3). End ride is index 6.
	game.debug_menu_action("back")
	game.debug_menu_action("down")
	game.debug_menu_action("down")
	game.debug_menu_action("down")
	game.debug_menu_action("accept")
	game.debug_menu_action("right")
	game.debug_menu_action("accept")
	if str(game.debug_screen()) != "summary":
		_fail("end ride did not show the summary: %s" % game.debug_screen())
		return false
	game.debug_menu_action("down")
	game.debug_menu_action("accept")
	if str(game.debug_screen()) != "title":
		_fail("summary did not return to the title: %s" % game.debug_screen())
		return false
	var penguin: float = game.course_length_m()
	if not game.debug_load_course("rolling", 10, 3):
		_fail("generated course did not load")
		return false
	if abs(float(game.course_length_m()) - penguin) < 1.0:
		_fail("generated course length did not change")
		return false
	# Catalog: 0 Penguin Pass, 1 Millbrook, 2 Redrock,
	# 3 Random closed loop, 4 Endless Road, 5 Lonely Road. A generated pick is not in the
	# list, so the picker opens on Penguin Pass (index 0).
	if not game.debug_focus_title_label("Course"):
		_fail("could not focus Course on the title")
		return false
	game.debug_menu_action("accept")
	if str(game.debug_screen()) != "course":
		_fail("course picker did not open: %s" % game.debug_screen())
		return false
	game.debug_menu_action("accept")
	if abs(float(game.course_length_m()) - penguin) > 1.0:
		_fail("picking Penguin Pass did not switch back")
		return false
	return true


func _generator_editor(game: Node) -> bool:
	var penguin: float = game.course_length_m()
	var wait_ms := 120000 if OS.is_debug_build() else 300000
	game.debug_show_title()
	if not game.debug_focus_title_label("Course"):
		_fail("generator: could not focus Course")
		return false
	game.debug_menu_action("accept")
	if str(game.debug_screen()) != "course":
		_fail("generator: course picker did not open")
		return false
	if not _generator_catalog_facts_startswith(game, "10.0 km"):
		return false
	if not _focus_shell_row(game, "Random closed loop"):
		return false
	game.debug_menu_action("accept")
	if str(game.debug_screen()) != "course":
		_fail("generator: editor did not open")
		return false
	var heading := _course_heading(game)
	if heading != "Rolling 10 km":
		_fail("generator: heading '%s', expected Rolling 10 km" % heading)
		return false
	game.debug_menu_action("down")
	if _course_heading(game) != "Rolling 10 km":
		_fail("generator: heading changed after focus move")
		return false
	if not _focus_shell_row(game, "Distance"):
		return false
	game.debug_menu_action("left")
	await process_frame
	var meta := _course_meta(game)
	if meta.find("Not previewed") < 0:
		_fail("generator: stale distance missing Not previewed: %s" % meta)
		return false
	if _course_elevation_visible(game):
		_fail("generator: elevation label visible while stale")
		return false
	if abs(float(game.course_length_m()) - penguin) > 1.0:
		_fail("generator: loaded course changed while editing")
		return false
	if not _focus_shell_row(game, "Cancel"):
		return false
	game.debug_menu_action("accept")
	if str(game.debug_screen()) != "course":
		_fail("generator: cancel did not return to course list")
		return false
	if not _generator_catalog_facts_startswith(game, "10.0 km"):
		return false
	if not _focus_shell_row(game, "Random closed loop"):
		return false
	game.debug_menu_action("accept")
	if not _focus_shell_row(game, "Distance"):
		return false
	game.debug_menu_action("left")
	if not _focus_shell_row(game, "Preview route"):
		return false
	game.debug_menu_action("accept")
	var pump_start: int = Time.get_ticks_msec()
	while true:
		meta = _course_meta(game)
		if meta.find("Not previewed") < 0 and meta.find("Building") < 0:
			break
		if Time.get_ticks_msec() - pump_start > wait_ms:
			_fail("generator: preview timed out: %s" % meta)
			return false
		await process_frame
	if not _course_elevation_visible(game):
		_fail("generator: elevation label hidden after preview")
		return false
	var preview_detail := _screen_row_detail(game, "Preview route")
	if preview_detail != "Up to date":
		_fail("generator: preview row '%s', expected Up to date" % preview_detail)
		return false
	if not _focus_shell_row(game, "Distance"):
		return false
	game.debug_menu_action("left")
	if not _focus_shell_row(game, "Build route"):
		return false
	game.debug_menu_action("accept")
	pump_start = Time.get_ticks_msec()
	while game.debug_is_course_loading():
		if Time.get_ticks_msec() - pump_start > wait_ms:
			_fail("generator: build route load timed out")
			return false
		await process_frame
	await process_frame
	if str(game.debug_screen()) != "title":
		_fail("generator: build did not return to title: %s" % game.debug_screen())
		return false
	var built: float = game.course_length_m()
	if abs(built - 8000.0) >= 100.0:
		_fail("generator: built length %s, expected ~8000 m" % built)
		return false
	if not game.debug_focus_title_label("Course"):
		_fail("generator: could not reopen Course")
		return false
	game.debug_menu_action("accept")
	if not _generator_catalog_facts_startswith(game, "8.0 km"):
		return false
	game.debug_menu_action("back")
	if str(game.debug_screen()) != "title":
		_fail("generator: back from course list failed: %s" % game.debug_screen())
		return false
	return true


func _course_heading(game: Node) -> String:
	var node := game.find_child("CourseHeading", true, false)
	if node == null:
		return ""
	return str(node.text)


func _course_meta(game: Node) -> String:
	var node := game.find_child("CourseMeta", true, false)
	if node == null:
		return ""
	return str(node.text)


func _course_elevation_visible(game: Node) -> bool:
	var node := game.find_child("CourseElevation", true, false)
	if node == null:
		return false
	return bool(node.visible)


func _screen_row_detail(game: Node, label: String) -> String:
	for i in 24:
		var row := game.find_child("ScreenRow%d" % i, true, false)
		var detail := game.find_child("ScreenRowDetail%d" % i, true, false)
		if row != null and str(row.text) == label and detail != null:
			return str(detail.text)
	return ""


func _focus_shell_row(game: Node, label: String) -> bool:
	game.debug_focus_shell_row(label)
	for row in game.debug_shell_rows():
		if str(row) == label:
			return true
	_fail("generator: shell row missing: %s (have %s)" % [label, game.debug_shell_rows()])
	return false


func _generator_catalog_facts(game: Node) -> String:
	for i in 24:
		var row := game.find_child("ScreenRow%d" % i, true, false)
		var detail := game.find_child("ScreenRowDetail%d" % i, true, false)
		if row == null or detail == null:
			continue
		if str(row.text) == "Random closed loop":
			return str(detail.text)
	return ""


func _generator_catalog_facts_startswith(game: Node, prefix: String) -> bool:
	var facts := _generator_catalog_facts(game)
	if facts.is_empty():
		_fail("generator: Random closed loop catalog row not found")
		return false
	if not facts.begins_with(prefix):
		_fail("generator: catalog facts '%s', expected prefix '%s'" % [facts, prefix])
		return false
	return true


func _async_course_load(game: Node) -> bool:
	game.debug_show_title()
	# Test 1 — instant non-blocking pick (Millbrook Crossing, catalog index 1).
	var t0: int = Time.get_ticks_msec()
	game.debug_pick_course_async(1)
	var pick_ms: int = Time.get_ticks_msec() - t0
	if pick_ms >= 250:
		_fail("async pick blocked %s ms (budget 250)" % pick_ms)
		return false
	if not game.debug_is_course_loading():
		_fail("Millbrook Crossing pick did not start loading")
		return false
	# Test 2 — live menu while loading.
	game.debug_menu_open()
	if not game.debug_menu_open_state():
		_fail("settings did not open while course was loading")
		return false
	game.debug_menu_close()
	if game.debug_menu_open_state():
		_fail("settings did not close while course was loading")
		return false
	var max_frame_ms := 0
	var rapid_timeout_ms := 30000 if OS.is_debug_build() else 120000
	var load_timeout_ms := 120000 if OS.is_debug_build() else 300000
	# Test 3 — rapid re-pick and cancellation (Redrock Caldera -> Millbrook Crossing).
	game.debug_pick_course_async(2)
	await process_frame
	game.debug_pick_course_async(1)
	var frames := 0
	var pump_start: int = Time.get_ticks_msec()
	while game.debug_is_course_loading():
		var frame_t0: int = Time.get_ticks_msec()
		await process_frame
		frames += 1
		var dt_ms: int = Time.get_ticks_msec() - frame_t0
		max_frame_ms = maxi(max_frame_ms, dt_ms)
		if Time.get_ticks_msec() - pump_start > rapid_timeout_ms:
			_fail("course load timed out after %s ms (%s frames)" % [rapid_timeout_ms, frames])
			return false
	if float(game.course_length_m()) < 5000.0 or float(game.course_length_m()) > 9000.0:
		_fail("Millbrook Crossing length %s" % game.course_length_m())
		return false
	game.debug_show_title()
	await process_frame
	if not _title_matches_loaded_course(game, "Millbrook Crossing"):
		return false
	if not game.debug_load_course("gravel", 10, 7):
		_fail("generated gravel 10 km did not load")
		return false
	if abs(float(game.course_length_m()) - 10000.0) > 1500.0:
		_fail("Rolling gravel 10 km length %s" % game.course_length_m())
		return false
	if game.scatter_road_violations() != 0:
		_fail("scatter on road after gravel 10 km: %s" % game.scatter_road_violations())
		return false
	if game.scatter_checksum() != game.debug_scatter_checksum_again():
		_fail("scatter checksum mismatch after gravel 10 km")
		return false
	# Test 4 — Endless Road async pick (catalog index 4).
	game.debug_pick_course_async(4)
	await process_frame
	if not game.debug_is_course_loading() and abs(float(game.course_length_m())) >= 1.0:
		_fail("Endless Road pick did not start loading")
		return false
	pump_start = Time.get_ticks_msec()
	frames = 0
	while game.debug_is_course_loading():
		var frame_t0: int = Time.get_ticks_msec()
		await process_frame
		frames += 1
		var dt_ms: int = Time.get_ticks_msec() - frame_t0
		max_frame_ms = maxi(max_frame_ms, dt_ms)
		if Time.get_ticks_msec() - pump_start > load_timeout_ms:
			_fail("Endless Road load timed out after %s ms" % load_timeout_ms)
			return false
	if abs(float(game.course_length_m())) >= 1.0:
		_fail("Endless Road length should be 0, got %s" % game.course_length_m())
		return false
	game.debug_show_title()
	await process_frame
	if not _title_matches_loaded_course(game, "Endless Road"):
		return false
	var endless_rider: Vector3 = game.rider_position()
	var endless_course: Vector3 = game.course_position()
	if abs(endless_rider.y - endless_course.y) > 0.01:
		_fail("Endless Road rider y %s drifted from road %s" % [endless_rider.y, endless_course.y])
		return false
	game.debug_advance(0.1)
	if not await _endless_haze_weather_survives_rebuild(game):
		return false
	# Test 5 — start_when_ready while loading Lonely Road (catalog index 5).
	# Welcome to the Jungle is the next row (catalog index 6, order 14).
	game.debug_pick_course_async(5)
	if not game.debug_is_course_loading():
		_fail("Lonely Road pick did not start loading")
		return false
	game.debug_start_ride()
	if str(game.debug_screen()) != "title":
		_fail("start ride while loading left screen '%s', expected title" % game.debug_screen())
		return false
	pump_start = Time.get_ticks_msec()
	frames = 0
	while game.debug_is_course_loading():
		var frame_t0: int = Time.get_ticks_msec()
		await process_frame
		frames += 1
		var dt_ms: int = Time.get_ticks_msec() - frame_t0
		max_frame_ms = maxi(max_frame_ms, dt_ms)
		if Time.get_ticks_msec() - pump_start > load_timeout_ms:
			_fail("Lonely Road load timed out after %s ms" % load_timeout_ms)
			return false
	await process_frame
	if str(game.debug_screen()) != "ride":
		_fail("start_when_ready did not enter ride: %s" % game.debug_screen())
		return false
	if float(game.course_length_m()) <= 15000.0:
		_fail("Lonely Road length %s" % game.course_length_m())
		return false
	print(
		"PENGUIN_PASS_ASYNC_OK pick_ms=%s max_upload_frame_ms=%s" % [pick_ms, max_frame_ms]
	)
	return true


func _endless_weather_haze_snapshot(game: Node) -> Dictionary:
	var snap := {
		"road_id": 0,
		"wetness": 0.0,
		"haze_start": 0.0,
		"haze_end": 0.0,
	}
	var world := game.get_node_or_null("World")
	if world == null:
		return snap
	var road := world.get_node_or_null("Road")
	if road != null:
		snap["road_id"] = road.get_instance_id()
		var road_mat: Material = road.get_surface_override_material(0)
		if road_mat != null:
			snap["wetness"] = float(road_mat.get_shader_parameter("wetness"))
	var terrain := world.get_node_or_null("Terrain")
	if terrain == null:
		return snap
	for group in terrain.get_children():
		for child in group.get_children():
			if not child is MeshInstance3D:
				continue
			if not str(child.name).begins_with("Chunk"):
				continue
			var tmat: Material = child.get_surface_override_material(0)
			if tmat == null:
				continue
			snap["haze_start"] = float(tmat.get_shader_parameter("haze_start"))
			snap["haze_end"] = float(tmat.get_shader_parameter("haze_end"))
			return snap
	return snap


func _endless_haze_weather_survives_rebuild(game: Node) -> bool:
	game.debug_set_sky("day", "rain")
	game.debug_start_ride()
	await process_frame
	game.debug_seek(game.distance_m(), 400.0, 0.0)
	await process_frame
	var before := _endless_weather_haze_snapshot(game)
	if before["road_id"] == 0:
		_fail("endless haze: World/Road missing")
		return false
	if before["wetness"] <= 0.1:
		_fail("endless haze: wetness %s in rain" % before["wetness"])
		return false
	if abs(before["haze_start"] - 600.0) > 2.0 or abs(before["haze_end"] - 1433.6) > 2.0:
		_fail(
			"endless haze: expected ~600 / 1433.6, got %s / %s"
			% [before["haze_start"], before["haze_end"]]
		)
		return false
	var road_id_before: int = before["road_id"]
	game.debug_seek(game.distance_m() + 900.0, 400.0, 0.0)
	var rebuilt := false
	for _frame in 30:
		await process_frame
		var road := game.get_node_or_null("World/Road")
		if road != null and road.get_instance_id() != road_id_before:
			rebuilt = true
			break
	if not rebuilt:
		_fail("endless haze: Road mesh did not rebuild after +900 m seek")
		return false
	var after := _endless_weather_haze_snapshot(game)
	if after["wetness"] <= 0.1:
		_fail("endless haze: wetness after rebuild %s" % after["wetness"])
		return false
	if abs(after["wetness"] - before["wetness"]) > 0.05:
		_fail("endless haze: wetness changed %s -> %s" % [before["wetness"], after["wetness"]])
		return false
	if abs(after["haze_start"] - before["haze_start"]) > 1.0:
		_fail(
			"endless haze: haze_start changed %s -> %s"
			% [before["haze_start"], after["haze_start"]]
		)
		return false
	if abs(after["haze_end"] - before["haze_end"]) > 1.0:
		_fail(
			"endless haze: haze_end changed %s -> %s"
			% [before["haze_end"], after["haze_end"]]
		)
		return false
	print(
		(
			"PENGUIN_PASS_ENDLESS_HAZE_OK road_id=%s->%s wetness=%s "
			+ "haze_start=%s haze_end=%s"
		)
		% [
			road_id_before,
			after["road_id"],
			after["wetness"],
			after["haze_start"],
			after["haze_end"],
		]
	)
	game.debug_set_sky("day", "clear")
	game.debug_show_title()
	await process_frame
	return true


func _title_course_row(game: Node) -> String:
	for i in 24:
		var label := game.find_child("ScreenRow%d" % i, true, false)
		var detail := game.find_child("ScreenRowDetail%d" % i, true, false)
		if label != null and str(label.text) == "Course" and detail != null:
			return str(detail.text)
	return ""


func _title_footer(game: Node) -> String:
	var detail := game.find_child("ScreenDetail", true, false)
	if detail == null:
		return ""
	return str(detail.text)


func _title_matches_loaded_course(game: Node, course_name: String) -> bool:
	if str(game.debug_screen()) != "title":
		_fail("expected title after course swap, got %s" % game.debug_screen())
		return false
	var row := _title_course_row(game)
	var footer := _title_footer(game)
	if row != course_name:
		_fail("Course row '%s', expected '%s'" % [row, course_name])
		return false
	if footer.find("Loading") >= 0:
		_fail("footer still loading after swap: %s" % footer)
		return false
	if footer.find("km") < 0:
		_fail("footer missing course facts after swap: %s" % footer)
		return false
	return true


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


func _settings_expand_header_if_collapsed(game: Node) -> void:
	game.debug_menu_action("down")
	var after := str(game.debug_menu_row())
	if _is_settings_section_header(after):
		game.debug_menu_action("up")
		game.debug_menu_action("accept")
		game.debug_menu_action("down")


func _settings_focus(game: Node, prefix: String) -> bool:
	for _attempt in 48:
		var row := str(game.debug_menu_row())
		if row.begins_with(prefix):
			return true
		if _is_settings_section_header(row):
			_settings_expand_header_if_collapsed(game)
		else:
			game.debug_menu_action("down")
	_fail("settings row missing prefix: %s" % prefix)
	return false


func _fail(message: String) -> void:
	push_error(message)
	print("PENGUIN_PASS_SMOKE_FAIL %s" % message)
	quit(1)

extends SceneTree

const BackgroundWindow = preload("res://tests/background_window.gd")

## Capture every Penguin Pass menu at 1280x800.
##
## User args (after --): --dir PATH
## Prints one line per shot:
##   MENU_SHOT <name> screen=<debug_screen> menu=<debug_menu_title> together=<debug_together_title>

var _dir := ""
var _pass := "all"
var _width := 1280
var _height := 800
var _viewport: SubViewport
var _game: Node
var _seen := 0
var _pc := 0
var _script: Array[String] = []
var _phase := "boot"
var _settle := 0
var _pending := ""
var _failed := false
var _saved := 0


func _init() -> void:
	_read_args()
	BackgroundWindow.apply()
	_script = _commands()
	_viewport = SubViewport.new()
	_viewport.name = "MenuShotViewport"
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


func _read_args() -> void:
	var args := OS.get_cmdline_user_args()
	_dir = _arg(args, "--dir", "/tmp/penguin-pass-menus")
	_pass = _arg(args, "--pass", "all")
	_width = int(_arg(args, "--width", str(_width)))
	_height = int(_arg(args, "--height", str(_height)))


func _arg(args: PackedStringArray, name: String, fallback: String) -> String:
	var index := args.find(name)
	if index >= 0 and index + 1 < args.size():
		return args[index + 1]
	return fallback


func _commands() -> Array[String]:
	var steps: Array[String] = []
	if _pass == "all":
		steps.append_array(_solo_commands())
		steps.append_array(_steam_commands())
		steps.append_array(_group_commands())
		return steps
	if _pass == "solo":
		return _solo_commands()
	if _pass == "steam":
		return _steam_commands()
	if _pass == "group":
		return _group_commands()
	if _pass == "generator":
		return _generator_commands()
	push_error("unknown menu shot pass %s" % _pass)
	_failed = true
	return steps


func _solo_commands() -> Array[String]:
	var steps: Array[String] = []
	# Collapsed title rail. Bottom shot focuses Quit.
	steps.append("home")
	steps.append("shot|01-title-top|title|Settings|")
	steps.append("focus-title|Quit")
	steps.append("shot|02-title-bottom|title|Settings|")
	# Direction is the first row; stepping down reaches the last course card.
	steps.append("home")
	steps.append("focus-title|Course")
	steps.append("accept")
	steps.append("shot|03-course-top|course|Settings|")
	_repeat(steps, "down", 11)
	steps.append("shot|04-course-bottom|course|Settings|")
	# Library rows fill during the top shot's settle.
	steps.append("home")
	steps.append("focus-title|Workout")
	steps.append("accept")
	steps.append("shot|05-workout-top|workout|Settings|")
	_repeat(steps, "down", 10)
	steps.append("shot|06-workout-bottom|workout|Settings|")
	steps.append("home")
	steps.append("focus-title|Rider & bike")
	steps.append("accept")
	steps.append("shot|06b-rider-bike|rider-bike|Settings|")
	steps.append("home")
	steps.append("focus-title|Progress")
	steps.append("accept")
	steps.append("shot|07-progress|progress|Settings|")
	steps.append("home")
	steps.append("focus-title|Metrics")
	steps.append("accept")
	steps.append("shot|08-metrics-top|metrics|Settings|")
	_repeat(steps, "down", 9)
	steps.append("yield")
	_repeat(steps, "down", 4)
	steps.append("shot|08b-metrics-physiology|metrics|Settings|")
	_repeat(steps, "down", 10)
	steps.append("shot|09-metrics-bottom|metrics|Settings|")
	steps.append("home")
	steps.append("focus-title|Trends")
	steps.append("accept")
	steps.append("shot|10-trends|trends|Settings|")
	# Hub index 0 is host; address is found by label.
	steps.append("home")
	steps.append("focus-title|Ride together")
	steps.append("accept")
	steps.append("shot|11-together-hub|title|Settings|Ride together")
	steps.append("home")
	steps.append("focus-title|Ride together")
	steps.append("accept")
	steps.append("together-accept|Join an address")
	steps.append("shot|12-together-address|title|Settings|Join an address")
	steps.append("home")
	steps.append("focus-title|Ride together")
	steps.append("accept")
	steps.append("accept")
	steps.append("shot|13-together-lobby|title|Settings|Lobby")
	# Capture before a settings page repaints the menu title.
	steps.append("home")
	steps.append("focus-title|Quit")
	steps.append("accept")
	steps.append("shot|20-confirm-quit-title|confirm-quit|Settings|")
	# Free ride. Pause is Resume, Trainer, Heart rate, Settings, Progress,
	# Restart ride, End ride. End ride is index 6. Restart ride is index 5.
	steps.append("home")
	steps.append("ride")
	steps.append("back")
	steps.append("shot|21-pause-top|pause|Settings|")
	_repeat(steps, "down", 6)
	steps.append("shot|22-pause-bottom|pause|Settings|")
	steps.append("up")
	steps.append("accept")
	steps.append("shot|24-confirm-restart|confirm-restart|Settings|")
	steps.append("back")
	steps.append("down")
	steps.append("accept")
	steps.append("shot|23-confirm-end|confirm-end|Settings|")
	steps.append("right")
	steps.append("accept")
	steps.append("shot|25-summary|summary|Settings|")
	# Workout pause. Intensity rows sit under Resume and are absent on a free ride.
	steps.append("home")
	steps.append("workout")
	steps.append("ride")
	steps.append("back")
	steps.append("shot|26-pause-workout|pause|Settings|")
	# Accordion headers need Accept before Down when collapsed.
	# Top is Trainer. Mid is Other riders (Ride). Minimap is in Display.
	# Bottom is Open rides folder (Connections).
	steps.append("home")
	steps.append("focus-title|Settings")
	steps.append("accept")
	steps.append("shot|14-settings-top|settings|Settings||Trainer    ")
	steps.append("settings-focus|Other riders")
	steps.append("shot|15-settings-mid|settings|Settings||Other riders")
	steps.append("settings-focus|Open rides folder")
	steps.append("shot|16-settings-bottom|settings|Settings||Open rides folder")
	# Trainer on the title opens pairing directly.
	steps.append("home")
	steps.append("focus-title|Trainer")
	steps.append("accept")
	steps.append("shot|17-pairing|settings|Trainers|")
	steps.append("home")
	steps.append("focus-title|Heart rate")
	steps.append("accept")
	steps.append("shot|18-heart-rate|settings|Heart rate|")
	# Cast to TV on the title opens the Cast page directly (same as Heart rate / Trainer).
	steps.append("home")
	steps.append("focus-title|Cast to TV")
	steps.append("accept")
	steps.append("shot|19-cast-tv|settings|Cast to TV|")
	# Cast to TV remains under Settings → Connections.
	steps.append("home")
	steps.append("focus-title|Settings")
	steps.append("accept")
	steps.append("settings-focus|Cast to TV")
	steps.append("accept")
	steps.append("shot|19b-settings-cast-tv|settings|Cast to TV|")
	return steps


func _steam_commands() -> Array[String]:
	var steps: Array[String] = []
	steps.append("shot-lobby")
	steps.append("home")
	steps.append("focus-title|Ride together")
	steps.append("accept")
	steps.append("together-accept|Friends riding")
	steps.append("yield")
	steps.append("yield")
	steps.append("shot|27-together-friends|title|Settings|Friends riding")
	steps.append("home")
	steps.append("focus-title|Ride together")
	steps.append("accept")
	steps.append("together-accept|Find a ride")
	steps.append("yield")
	steps.append("yield")
	steps.append("yield")
	steps.append("shot|28-together-find|title|Settings|Find a ride")
	return steps


func _generator_commands() -> Array[String]:
	var steps: Array[String] = []
	steps.append("home")
	steps.append("focus-title|Course")
	steps.append("accept")
	steps.append("focus-shell|Random closed loop")
	steps.append("accept")
	steps.append("focus-shell|Distance")
	steps.append("shot|04b-generator-open|course|Settings|")
	steps.append("left")
	steps.append("focus-shell|Preview route")
	steps.append("shot|04c-generator-stale|course|Settings|")
	steps.append("accept")
	steps.append("yield")
	steps.append("yield")
	steps.append("yield")
	steps.append("yield")
	steps.append("focus-shell|Build route")
	steps.append("shot|04d-generator-preview|course|Settings|")
	return steps


func _group_commands() -> Array[String]:
	var steps: Array[String] = []
	steps.append("group-ride|3")
	steps.append("back")
	steps.append("focus-shell|Leave group")
	steps.append("shot|29-pause-in-group|pause|Settings|")
	steps.append("focus-shell|Riders")
	steps.append("accept")
	steps.append("shot|30-net-riders|net-riders|Settings|")
	return steps


func _repeat(steps: Array[String], command: String, count: int) -> void:
	for _i in count:
		steps.append(command)


func _on_frame() -> void:
	BackgroundWindow.apply()
	_seen += 1
	if _game == null or not is_instance_valid(_game):
		return
	if _seen < 8:
		return
	if _phase == "settle":
		_settle += 1
		if _settle < 16:
			return
		_capture(_pending)
		_pending = ""
		_phase = "run"
		_settle = 0
	if _phase == "boot":
		_phase = "run"
	if _phase == "run":
		_run()


func _run() -> void:
	while _pc < _script.size():
		var command := _script[_pc]
		_pc += 1
		if command == "yield":
			return
		if command.begins_with("shot|"):
			_pending = command
			_phase = "settle"
			_settle = 0
			return
		_exec(command)
	if _failed:
		print("MENU_SHOT_FAIL saved=%d" % _saved)
		_release()
		quit(1)
		return
	print("MENU_SHOT_DONE saved=%d" % _saved)
	_release()
	quit(0)


func _exec(command: String) -> void:
	if command == "home":
		_home()
	elif command == "ride":
		_game.debug_start_ride()
		_game.debug_set_target_power(240.0)
		_game.debug_advance(65.0)
	elif command == "workout":
		_game.debug_select_workout(0)
	elif command == "down" or command == "up" or command == "left" or command == "right" or command == "accept":
		_game.debug_menu_action(command)
	elif command == "back":
		_game.debug_press_back()
	elif command.begins_with("together-accept|"):
		_together_accept(command.substr("together-accept|".length()))
	elif command == "shot-lobby":
		_game.debug_install_shot_lobby()
	elif command.begins_with("group-ride|"):
		var count := int(command.substr("group-ride|".length()))
		_game.debug_prepare_group_ride(count)
	elif command.begins_with("focus-shell|"):
		_game.debug_focus_shell_row(command.substr("focus-shell|".length()))
	elif command.begins_with("focus-title|"):
		var label := command.substr("focus-title|".length())
		if not _game.debug_focus_title_label(label):
			push_error("title row missing: %s" % label)
			_failed = true
	elif command.begins_with("settings-focus|"):
		_settings_focus(command.substr("settings-focus|".length()))
	else:
		push_error("unknown menu shot command %s" % command)
		_failed = true


func _home() -> void:
	for _i in 6:
		if not _game.debug_together_open() and not _game.debug_menu_open_state():
			break
		_game.debug_menu_action("back")
	_game.debug_show_title()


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
	_failed = true


func _together_accept(label: String) -> void:
	var rows: PackedStringArray = _game.debug_together_rows()
	var index := -1
	for i in rows.size():
		if str(rows[i]) == label:
			index = i
			break
	if index < 0:
		push_error("together row missing: %s rows=%s" % [label, str(rows)])
		_failed = true
		return
	for _step in index:
		_game.debug_menu_action("down")
	_game.debug_menu_action("accept")


func _capture(command: String) -> void:
	var parts := command.split("|", true)
	# shot|name|screen|menu|together|row-prefix
	var name := parts[1] if parts.size() > 1 else "shot"
	var expect_screen := parts[2] if parts.size() > 2 else ""
	var expect_menu := parts[3] if parts.size() > 3 else ""
	var expect_together := parts[4] if parts.size() > 4 else ""
	var row_prefix := parts[5] if parts.size() > 5 else ""
	var screen := str(_game.debug_screen())
	var menu := str(_game.debug_menu_title())
	var together := str(_game.debug_together_title())
	var row := str(_game.debug_menu_row())
	print(
		"MENU_SHOT %s screen=%s menu=%s together=%s"
		% [name, screen, menu, together]
	)
	if row_prefix != "" and not row.begins_with(row_prefix):
		push_error("MENU_SHOT %s row %s does not start with %s" % [name, row, row_prefix])
		_failed = true
	if screen != expect_screen or menu != expect_menu or together != expect_together:
		push_error(
			"MENU_SHOT %s expected screen=%s menu=%s together=%s"
			% [name, expect_screen, expect_menu, expect_together]
		)
		_failed = true
	if name == "29-pause-in-group":
		var shell_rows: PackedStringArray = _game.debug_shell_rows()
		for shell_row in shell_rows:
			if str(shell_row) == "Restart ride":
				push_error("MENU_SHOT 29-pause-in-group lists Restart ride")
				_failed = true
				break
		var has_riders := false
		var has_leave := false
		for shell_row in shell_rows:
			if str(shell_row) == "Riders":
				has_riders = true
			if str(shell_row) == "Leave group":
				has_leave = true
		if not has_riders or not has_leave:
			push_error(
				"MENU_SHOT 29-pause-in-group missing Riders/Leave group rows=%s"
				% str(shell_rows)
			)
			_failed = true
	var path := _dir.path_join(name + ".png")
	if _save(path) != OK:
		_failed = true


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
	_saved += 1
	print("PENGUIN_PASS_SHOT %s %dx%d" % [path, image.get_width(), image.get_height()])
	return OK


func _release() -> void:
	if _game != null and is_instance_valid(_game):
		_game.free()
		_game = null
	if _viewport != null and is_instance_valid(_viewport):
		_viewport.free()
		_viewport = null

extends SceneTree

## Capture every Penguin Pass menu at 1280x800.
##
## User args (after --): --dir PATH
## Prints one line per shot:
##   MENU_SHOT <name> screen=<debug_screen> menu=<debug_menu_title> together=<debug_together_title>

var _dir := ""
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
	_width = int(_arg(args, "--width", str(_width)))
	_height = int(_arg(args, "--height", str(_height)))


func _arg(args: PackedStringArray, name: String, fallback: String) -> String:
	var index := args.find(name)
	if index >= 0 and index + 1 < args.size():
		return args[index + 1]
	return fallback


func _commands() -> Array[String]:
	var steps: Array[String] = []
	# Title is 12 rows. Quit is index 11.
	steps.append("home")
	steps.append("shot|01-title-top|title|Settings|")
	_repeat(steps, "down", 11)
	steps.append("shot|02-title-bottom|title|Settings|")
	# Course is title index 1. Direction is the extra row after 12 catalog entries.
	steps.append("home")
	_repeat(steps, "down", 1)
	steps.append("accept")
	steps.append("shot|03-course-top|course|Settings|")
	_repeat(steps, "down", 12)
	steps.append("shot|04-course-bottom|course|Settings|")
	# Workout is title index 2. Library rows fill during the top shot's settle.
	steps.append("home")
	_repeat(steps, "down", 2)
	steps.append("accept")
	steps.append("shot|05-workout-top|workout|Settings|")
	_repeat(steps, "down", 10)
	steps.append("shot|06-workout-bottom|workout|Settings|")
	# Rider & bike is title index 3.
	steps.append("home")
	_repeat(steps, "down", 3)
	steps.append("accept")
	steps.append("shot|06b-rider-bike|rider-bike|Settings|")
	# Progress 7, metrics 8, trends 9.
	steps.append("home")
	_repeat(steps, "down", 7)
	steps.append("accept")
	steps.append("shot|07-progress|progress|Settings|")
	steps.append("home")
	_repeat(steps, "down", 8)
	steps.append("accept")
	steps.append("shot|08-metrics-top|metrics|Settings|")
	_repeat(steps, "down", 9)
	steps.append("yield")
	_repeat(steps, "down", 4)
	steps.append("shot|08b-metrics-physiology|metrics|Settings|")
	_repeat(steps, "down", 10)
	steps.append("shot|09-metrics-bottom|metrics|Settings|")
	steps.append("home")
	_repeat(steps, "down", 9)
	steps.append("accept")
	steps.append("shot|10-trends|trends|Settings|")
	# Ride together is title index 4. Hub index 0 is host; address is found by label.
	steps.append("home")
	_repeat(steps, "down", 4)
	steps.append("accept")
	steps.append("shot|11-together-hub|title|Settings|Ride together")
	steps.append("home")
	_repeat(steps, "down", 4)
	steps.append("accept")
	steps.append("together-accept|Join an address")
	steps.append("shot|12-together-address|title|Settings|Join an address")
	steps.append("home")
	_repeat(steps, "down", 4)
	steps.append("accept")
	steps.append("accept")
	steps.append("shot|13-together-lobby|title|Settings|Lobby")
	# Quit is title index 11. Capture before a settings page repaints the menu title.
	steps.append("home")
	_repeat(steps, "down", 11)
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
	# Settings focusable rows are 0..27. Down skips section headers.
	# Top is Trainer. Mid is Other riders (row 13, World & ride).
	# Bottom is Open rides folder (row 27).
	steps.append("home")
	_repeat(steps, "down", 10)
	steps.append("accept")
	steps.append("shot|14-settings-top|settings|Settings||Trainer    ")
	_repeat(steps, "down", 13)
	steps.append("shot|15-settings-mid|settings|Settings||Other riders")
	_repeat(steps, "down", 14)
	steps.append("shot|16-settings-bottom|settings|Settings||Open rides folder")
	# Trainer on the title is index 5 and opens pairing directly.
	steps.append("home")
	_repeat(steps, "down", 5)
	steps.append("accept")
	steps.append("shot|17-pairing|settings|Trainers|")
	# Heart rate on the title is index 6.
	steps.append("home")
	_repeat(steps, "down", 6)
	steps.append("accept")
	steps.append("shot|18-heart-rate|settings|Heart rate|")
	# Cast to TV is settings row 24, opened from Settings on the title.
	steps.append("home")
	_repeat(steps, "down", 10)
	steps.append("accept")
	_repeat(steps, "down", 24)
	steps.append("accept")
	steps.append("shot|19-cast-tv|settings|Cast to TV|")
	return steps


func _repeat(steps: Array[String], command: String, count: int) -> void:
	for _i in count:
		steps.append(command)


func _on_frame() -> void:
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
	else:
		push_error("unknown menu shot command %s" % command)
		_failed = true


func _home() -> void:
	for _i in 6:
		if not _game.debug_together_open() and not _game.debug_menu_open_state():
			break
		_game.debug_menu_action("back")
	_game.debug_show_title()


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

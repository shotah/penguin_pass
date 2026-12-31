extends RefCounted

## Window mode for PENGUIN_PASS_BACKGROUND automated launches.


static func requested() -> bool:
	var value := OS.get_environment("PENGUIN_PASS_BACKGROUND")
	return value == "1" or value.to_lower() == "true"


static func apply() -> void:
	if not requested():
		return
	_steer_display_server()
	_steer_root_window()


static func _steer_display_server() -> void:
	var mode: DisplayServer.WindowMode = DisplayServer.window_get_mode()
	if (
		mode == DisplayServer.WINDOW_MODE_FULLSCREEN
		or mode == DisplayServer.WINDOW_MODE_EXCLUSIVE_FULLSCREEN
		or mode == DisplayServer.WINDOW_MODE_MAXIMIZED
	):
		DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_WINDOWED)
		mode = DisplayServer.WINDOW_MODE_WINDOWED
	if DisplayServer.has_method("window_set_flag"):
		DisplayServer.window_set_flag(DisplayServer.WINDOW_FLAG_NO_FOCUS, true)
	if mode != DisplayServer.WINDOW_MODE_MINIMIZED:
		DisplayServer.window_set_mode(DisplayServer.WINDOW_MODE_MINIMIZED)


static func _steer_root_window() -> void:
	var loop := Engine.get_main_loop()
	if loop is not SceneTree:
		return
	var window: Window = (loop as SceneTree).root
	var mode: Window.Mode = window.mode
	if (
		mode == Window.MODE_FULLSCREEN
		or mode == Window.MODE_EXCLUSIVE_FULLSCREEN
		or mode == Window.MODE_MAXIMIZED
	):
		window.mode = Window.MODE_WINDOWED
		mode = Window.MODE_WINDOWED
	if window.has_method("set_flag"):
		window.set_flag(Window.FLAG_NO_FOCUS, true)
	if mode != Window.MODE_MINIMIZED:
		window.mode = Window.MODE_MINIMIZED
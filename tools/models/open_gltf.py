# SPDX-License-Identifier: CC0-1.0
"""Open a glTF file in the Blender window.

Blender's File > Open path only reads .blend files. Passing a .gltf there
reports "File format is not supported". This script imports it instead.

  flatpak run org.blender.Blender --python tools/models/open_gltf.py -- path.gltf
"""

from __future__ import annotations

import sys

import bpy


def gltf_path() -> str:
    argv = sys.argv
    if "--" not in argv:
        raise SystemExit("pass the .gltf path after --")
    path = argv[argv.index("--") + 1]
    if not path:
        raise SystemExit("pass the .gltf path after --")
    return path


def frame_selection() -> None:
    window = bpy.context.window_manager.windows[0]
    for area in window.screen.areas:
        if area.type != "VIEW_3D":
            continue
        region = next(region for region in area.regions if region.type == "WINDOW")
        with bpy.context.temp_override(window=window, area=area, region=region):
            bpy.ops.view3d.view_selected()
        return


def main() -> None:
    path = gltf_path()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    result = bpy.ops.import_scene.gltf(filepath=path)
    if result != {"FINISHED"}:
        raise SystemExit(f"glTF import failed: {result}")
    for obj in bpy.data.objects:
        obj.select_set(True)
    if bpy.data.objects:
        bpy.context.view_layer.objects.active = bpy.data.objects[0]
    try:
        frame_selection()
    except Exception as exc:
        print(f"viewport frame skipped: {exc}")


if __name__ == "__main__":
    main()

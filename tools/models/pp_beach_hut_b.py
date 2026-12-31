# SPDX-License-Identifier: CC0-1.0
"""Second coastal beach hut (`pp_beach_hut_b`) — terracotta tile roof & sea-blue colourway.

Spec (`docs/courses/coast-kit.md`):
- Target height: 4.70 m to the ridge above Z = 0; footprint ~5.10 m including porch.
- Buried timber piles / masonry pads & doorway sub-stairs to Z = -1.40 m.
- Triangle budget: 2,000-8,000 tris.
- Authors shared 512x512 matte `roof_coast_hut_tile.png` (harbour roof `#B85A3C`).
- Reuses `wood_coast_weathered.png`, `plaster_coast_hut.png`, `glass_coast_lantern.png`,
  and `mat_forged_iron.png` read-only from `pp_beach_hut_a` / `pp_lighthouse`.
- Distinct from `pp_beach_hut_a`: taller ridge (4.70 m), wider plan (5.10 m), terracotta
  tile roof, coastal slate-blue door & sunlit ochre shutters, paired side windows (+X and -X),
  and side porch bench.

Run:
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_beach_hut_b.py"
"""

from __future__ import annotations

import json
import math
import os
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pp_beach_hut_a as hut_a

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "models")
TEX_DIR = os.path.join(ROOT, "godot", "assets", "penguin-pass", "textures")

ASSET_ID = "pp_beach_hut_b"
TILE_TEX = "roof_coast_hut_tile.png"
TEX_SIZE = 512

# Distinct taller & slightly wider coastal beach hut B dimensions (4.70 m ridge, 5.10 m roof/porch)
FOOT_Z0 = -1.40
RIDGE_Z = 4.70


def ensure_tile_roof_texture(out_dir: str, force: bool = False) -> str:
    """Author shared 512x512 matte terracotta coastal roof tiles `roof_coast_hut_tile.png` (#B85A3C)."""
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, TILE_TEX)
    if not force and os.path.isfile(path):
        print(f"reusing existing {path}")
        return path

    n = TEX_SIZE
    lin = np.linspace(0.0, 1.0, n, endpoint=False, dtype=np.float64)
    u, v = np.meshgrid(lin, lin)

    cols, rows = 6, 8
    row = np.floor(v * rows).astype(np.int32) % rows
    v_loc = (v * rows) % 1.0
    u_shift = (u + np.where(row % 2 == 1, 0.5 / cols, 0.0)) % 1.0
    col = np.floor(u_shift * cols).astype(np.int32) % cols
    u_loc = (u_shift * cols) % 1.0

    rng = np.random.default_rng(6203)
    tone = rng.uniform(-0.075, 0.085, size=(rows, cols))[row, col]
    # Curved Spanish/coastal clay pan-tile crown + lap shadow at bottom of each course
    arch = 0.84 + 0.24 * np.sin(u_loc * math.pi)
    lap = np.clip(v_loc / 0.16, 0.0, 1.0)
    lap_shade = 0.66 + 0.34 * (lap * lap * (3.0 - 2.0 * lap))
    weather = hut_a._fbm_grid(u, v, 5, 5, 3, 17.3)
    salt = hut_a._fbm_grid(u, v, 3, 3, 2, 29.1)

    base = np.array(hut_a.hex_srgb(0xB85A3C))  # Tidewater harbour roof terracotta
    salt_hi = np.array(hut_a.hex_srgb(0xD89A74))
    rgb = base[None, None, :] * (arch * lap_shade * (0.90 + 0.16 * weather) + tone)[:, :, None]
    salt_w = np.clip((salt - 0.62) / 0.38, 0.0, 1.0) * 0.16
    rgb = rgb * (1.0 - salt_w)[:, :, None] + salt_hi[None, None, :] * salt_w[:, :, None]
    rgb = np.clip(rgb, 0.20, 0.85)

    hut_a._save_png(TILE_TEX, rgb)
    return path


def add_left_window_and_bench(bm: bmesh.types.BMesh, uv, col) -> None:
    """Add second paired window with shutters on the -X wall + coastal porch timber bench."""
    # Mirror shuttered window on -X wall so hut B has paired windows on both flanks
    fw = 0.075
    c_b = hut_a.ao_col(0.80, 0.04)
    c_t = hut_a.ao_col(0.97)
    x_outer = hut_a.X0
    g_x = x_outer + 0.11
    hut_a.add_face(
        bm, uv, col,
        [
            Vector((g_x, hut_a.WIN_Y1 - fw * 0.4, hut_a.WIN_Z0 + fw * 0.4)),
            Vector((g_x, hut_a.WIN_Y0 + fw * 0.4, hut_a.WIN_Z0 + fw * 0.4)),
            Vector((g_x, hut_a.WIN_Y0 + fw * 0.4, hut_a.WIN_Z1 - fw * 0.4)),
            Vector((g_x, hut_a.WIN_Y1 - fw * 0.4, hut_a.WIN_Z1 - fw * 0.4)),
        ],
        hut_a.MAT_GLASS,
        [hut_a.ao_col(0.90), hut_a.ao_col(0.90), hut_a.ao_col(1.0), hut_a.ao_col(1.0)],
        Vector((-1.0, 0.0, 0.0)),
        explicit_uvs=[(0.08, 0.08), (0.92, 0.08), (0.92, 0.92), (0.08, 0.92)],
    )
    hut_a.add_box(bm, uv, col, x_outer - 0.055, x_outer + 0.04, hut_a.WIN_Y0 - 0.01, hut_a.WIN_Y0 + fw, hut_a.WIN_Z0, hut_a.WIN_Z1, hut_a.MAT_WOOD, c_b, c_t)
    hut_a.add_box(bm, uv, col, x_outer - 0.055, x_outer + 0.04, hut_a.WIN_Y1 - fw, hut_a.WIN_Y1 + 0.01, hut_a.WIN_Z0, hut_a.WIN_Z1, hut_a.MAT_WOOD, c_b, c_t)
    hut_a.add_box(bm, uv, col, x_outer - 0.07, x_outer + 0.04, hut_a.WIN_Y0 - 0.05, hut_a.WIN_Y1 + 0.05, hut_a.WIN_Z1 - 0.02, hut_a.WIN_Z1 + 0.09, hut_a.MAT_WOOD, c_b, c_t)
    hut_a.add_box(bm, uv, col, x_outer - 0.10, x_outer + 0.03, hut_a.WIN_Y0 - 0.06, hut_a.WIN_Y1 + 0.06, hut_a.WIN_Z0 - 0.08, hut_a.WIN_Z0 + 0.035, hut_a.MAT_WOOD, c_b, c_t)
    # Paired shutters on -X face
    left_y1 = hut_a.WIN_Y0 - hut_a.SHUTTER_GAP
    left_y0 = left_y1 - hut_a.SHUTTER_W
    right_y0 = hut_a.WIN_Y1 + hut_a.SHUTTER_GAP
    right_y1 = right_y0 + hut_a.SHUTTER_W
    for sy0, sy1 in ((left_y0, left_y1), (right_y0, right_y1)):
        hut_a.add_box(
            bm, uv, col,
            x_outer - 0.018 - hut_a.SHUTTER_T, x_outer - 0.018,
            sy0, sy1, hut_a.WIN_Z0 + 0.01, hut_a.WIN_Z1 - 0.01,
            hut_a.MAT_SHUTTER, hut_a.ao_col(0.82), hut_a.ao_col(0.98),
        )

    # Side coastal timber bench on the front porch (+X porch wing)
    bz0 = hut_a.DECK_Z1
    hut_a.add_box(bm, uv, col, 0.72, 1.54, 1.32, 1.72, bz0 + 0.40, bz0 + 0.47, hut_a.MAT_WOOD, c_b, c_t)
    hut_a.add_box(bm, uv, col, 0.76, 0.88, 1.36, 1.68, bz0, bz0 + 0.42, hut_a.MAT_WOOD, c_b, c_t)
    hut_a.add_box(bm, uv, col, 1.38, 1.50, 1.36, 1.68, bz0, bz0 + 0.42, hut_a.MAT_WOOD, c_b, c_t)


def main() -> int:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    tile_path = ensure_tile_roof_texture(TEX_DIR, force="--regen-tex" in sys.argv)

    # Configure hut_a parameters for taller, wider hut B with coastal blue door & warm ochre shutters
    hut_a.ASSET_ID = ASSET_ID
    hut_a.RIDGE_Z = RIDGE_Z
    hut_a.CAP_Z = RIDGE_Z
    hut_a.ROOF_RIDGE_Z = RIDGE_Z - 0.13
    hut_a.WALL_Z1 = 2.94
    hut_a.EAVE_Z = 2.74
    hut_a.ROOF_X = 2.55
    hut_a.ROOF_Y0 = -2.32
    hut_a.ROOF_Y1 = 2.78
    hut_a.MATERIAL_DEFS = [
        ("Coast_HutPlasterB", "plaster", 0xDCE8EE),  # cool sea-spray white-blue plaster tint
        ("Coast_WeatheredWood", "wood", None),
        ("Coast_HutTileRoof", "roof", None),
        ("Coast_LanternGlass", "glass", None),
        ("Coast_ForgedIron", "iron", None),
        ("Coast_HutDoorB", "wood", 0x4E86A4),        # deep coastal harbour blue door
        ("Coast_HutShutterB", "wood", 0xE2B25E),     # warm coastal sunlit ochre shutters
        ("Coast_HutPad", "wood", 0xC4B49A),
    ]
    hut_a.MAT_PBR = {
        "Coast_HutPlasterB": (0.88, 0.0),
        "Coast_WeatheredWood": (0.78, 0.0),
        "Coast_HutTileRoof": (0.84, 0.0),
        "Coast_LanternGlass": (0.26, 0.0),
        "Coast_ForgedIron": (0.50, 0.72),
        "Coast_HutDoorB": (0.64, 0.0),
        "Coast_HutShutterB": (0.66, 0.0),
        "Coast_HutPad": (0.82, 0.0),
    }

    tex_paths = {
        "plaster": os.path.join(TEX_DIR, "plaster_coast_hut.png"),
        "wood": os.path.join(TEX_DIR, "wood_coast_weathered.png"),
        "roof": tile_path,
        "glass": os.path.join(TEX_DIR, "glass_coast_lantern.png"),
        "iron": os.path.join(TEX_DIR, "mat_forged_iron.png"),
    }
    for k, p in tex_paths.items():
        assert os.path.isfile(p), f"missing {k}: {p}"

    mats = hut_a.make_materials(tex_paths)
    mesh = bpy.data.meshes.new(ASSET_ID)
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new("UVMap")
    col = bm.loops.layers.color.new("COLOR_0")

    hut_a.add_buried_plinth_and_piles(bm, uv, col)
    hut_a.add_deck(bm, uv, col)
    # Walls with windows on BOTH +X and -X walls
    c_bot = hut_a.ao_col(0.82, 0.04)
    c_top = hut_a.ao_col(0.99, 0.0, 0.02)
    hut_a.add_wall_with_holes(bm, uv, col, "y", hut_a.Y1, 1.0, hut_a.X0, hut_a.X1, hut_a.WALL_Z0, hut_a.WALL_Z1, [(hut_a.DOOR_X0, hut_a.DOOR_X1, hut_a.DOOR_Z0, hut_a.DOOR_Z1)], hut_a.MAT_PLASTER, c_bot, c_top)
    hut_a.add_wall_with_holes(bm, uv, col, "y", hut_a.Y0, -1.0, hut_a.X0, hut_a.X1, hut_a.WALL_Z0, hut_a.WALL_Z1, [], hut_a.MAT_PLASTER, c_bot, c_top)
    hut_a.add_wall_with_holes(bm, uv, col, "x", hut_a.X1, 1.0, hut_a.YI0, hut_a.YI1, hut_a.WALL_Z0, hut_a.WALL_Z1, [(hut_a.WIN_Y0, hut_a.WIN_Y1, hut_a.WIN_Z0, hut_a.WIN_Z1)], hut_a.MAT_PLASTER, c_bot, c_top)
    hut_a.add_wall_with_holes(bm, uv, col, "x", hut_a.X0, -1.0, hut_a.YI0, hut_a.YI1, hut_a.WALL_Z0, hut_a.WALL_Z1, [(hut_a.WIN_Y0, hut_a.WIN_Y1, hut_a.WIN_Z0, hut_a.WIN_Z1)], hut_a.MAT_PLASTER, c_bot, c_top)
    post = 0.12
    for px, py in ((hut_a.X0, hut_a.Y0), (hut_a.X1 - post, hut_a.Y0), (hut_a.X0, hut_a.Y1 - post), (hut_a.X1 - post, hut_a.Y1 - post)):
        hut_a.add_box(bm, uv, col, px - 0.025, px + post + 0.025, py - 0.025, py + post + 0.025, hut_a.WALL_Z0 - 0.02, hut_a.WALL_Z1 + 0.05, hut_a.MAT_WOOD, hut_a.ao_col(0.76, 0.04), hut_a.ao_col(0.94))
    hut_a.add_box(bm, uv, col, hut_a.X0 - 0.05, hut_a.X1 + 0.05, hut_a.Y0 - 0.05, hut_a.Y1 + 0.05, hut_a.WALL_Z1 - 0.09, hut_a.WALL_Z1 + 0.07, hut_a.MAT_WOOD, hut_a.ao_col(0.80), hut_a.ao_col(0.96))

    hut_a.add_gables(bm, uv, col)
    hut_a.add_roof(bm, uv, col)
    hut_a.add_porch(bm, uv, col)
    hut_a.add_window(bm, uv, col)
    add_left_window_and_bench(bm, uv, col)
    hut_a.add_door_and_stairs(bm, uv, col)

    bm.to_mesh(mesh)
    bm.free()
    if mesh.color_attributes:
        mesh.color_attributes.active_color = mesh.color_attributes[0]
        mesh.color_attributes.render_color_index = 0
    for mat in mats:
        mesh.materials.append(mat)
    for poly in mesh.polygons:
        poly.use_smooth = True

    obj = bpy.data.objects.new(ASSET_ID, mesh)
    bpy.context.collection.objects.link(obj)
    mod = obj.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    mod.use_edge_angle = True
    mod.split_angle = math.radians(46.0)
    mod.use_edge_sharp = True
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.modifier_apply(modifier=mod.name)

    # Export glTF & fix image URIs
    os.makedirs(MODELS_DIR, exist_ok=True)
    path = os.path.join(MODELS_DIR, f"{ASSET_ID}.gltf")
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    kw = dict(
        filepath=path,
        export_format="GLTF_SEPARATE",
        use_selection=True,
        export_apply=True,
        export_yup=True,
        export_texcoords=True,
        export_normals=True,
        export_materials="EXPORT",
        export_image_format="AUTO",
        export_vertex_color="ACTIVE",
        export_all_vertex_colors=False,
    )
    try:
        bpy.ops.export_scene.gltf(**kw)
    except TypeError:
        kw.pop("export_all_vertex_colors", None)
        bpy.ops.export_scene.gltf(**kw)

    with open(path, encoding="utf-8") as f:
        doc = json.load(f)
    wanted = {k: os.path.basename(p) for k, p in tex_paths.items()}
    for img in doc.get("images", []):
        old = img.get("uri", "")
        if old and not old.startswith("../textures/"):
            stray = os.path.join(MODELS_DIR, old)
            if os.path.isfile(stray):
                os.remove(stray)
        raw = ((img.get("name") or "") + " " + old).lower()
        chosen = wanted["wood"]
        if "plaster" in raw or "hut.png" in raw:
            chosen = wanted["plaster"]
        elif "tile" in raw or "roof" in raw:
            chosen = wanted["roof"]
        elif "glass" in raw or "lantern" in raw:
            chosen = wanted["glass"]
        elif "iron" in raw or "forged" in raw:
            chosen = wanted["iron"]
        img["uri"] = f"../textures/{chosen}"
        img["name"] = chosen
        img.pop("mimeType", None)
        img.pop("bufferView", None)

    tint_by_name = {name: tint for name, _k, tint in hut_a.MATERIAL_DEFS}
    for mat in doc.get("materials", []):
        mat["alphaMode"] = "OPAQUE"
        mat["doubleSided"] = False
        pbr = mat.setdefault("pbrMetallicRoughness", {})
        rough, metal = hut_a.MAT_PBR.get(mat.get("name", ""), (0.86, 0.0))
        pbr["roughnessFactor"] = rough
        pbr["metallicFactor"] = metal
        tint = tint_by_name.get(mat.get("name", ""))
        pbr["baseColorFactor"] = list(hut_a.hex_lin_rgba(tint)) if tint is not None else [1.0, 1.0, 1.0, 1.0]
    for node in doc.get("nodes", []):
        for k in ("translation", "rotation", "scale", "matrix"):
            node.pop(k, None)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2)
        f.write("\n")

    # Verify via hut_a verifier (adapt shutter mat name)
    with open(path[:-5] + ".bin", "rb") as bf:
        blob = bf.read()
    mn, mx = [math.inf] * 3, [-math.inf] * 3
    tris, min_c0, max_r = 0, math.inf, 0.0
    for prim in doc["meshes"][0]["primitives"]:
        attrs = prim["attributes"]
        pos = hut_a._read_accessor(doc, blob, attrs["POSITION"])
        idx = hut_a._read_accessor(doc, blob, prim["indices"])
        cols = hut_a._read_accessor(doc, blob, attrs["COLOR_0"])
        tris += len(idx) // 3
        for p in pos:
            mn = [min(mn[k], p[k]) for k in range(3)]
            mx = [max(mx[k], p[k]) for k in range(3)]
            max_r = max(max_r, math.hypot(p[0], p[2]))
        for c in cols:
            min_c0 = min(min_c0, c[0], c[1], c[2])

    assert 2000 <= tris <= 8000, f"{ASSET_ID}: tris={tris} outside 2000-8000"
    assert min_c0 >= 0.27, f"{ASSET_ID}: COLOR_0 linear min {min_c0:.4f} < 0.27"
    assert abs(mn[1] - FOOT_Z0) <= 0.05, f"{ASSET_ID}: min_y={mn[1]:.3f}"
    assert abs(mx[1] - RIDGE_Z) <= 0.12, f"{ASSET_ID}: max_y={mx[1]:.3f}"
    print(f"VERIFIED {ASSET_ID}: tris={tris} height={mx[1]-mn[1]:.3f} above={mx[1]:.3f} r={max_r:.3f} c0_min={min_c0:.3f}")
    print("PP_BEACH_HUT_B_OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

# SPDX-License-Identifier: CC0-1.0
"""Rebuild every pasture animal and its group previews (Blender 5.3).

Finds each `pp_animal_<kind>.py` beside this file. Shared code lives in
`pp_animals_base.py`. Guide: `docs/animals.md`.

Run (`-- --draft` only renders review sheets, `--only sheep,pig` picks some):
  flatpak run org.blender.Blender --background --python "$PWD/tools/models/pp_animals.py"
"""

import glob
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from pp_animals_base import run

args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
only = args[args.index("--only") + 1].split(",") if "--only" in args else None
kinds = []
for path in sorted(glob.glob(os.path.join(HERE, "pp_animal_*.py"))):
    kinds += importlib.import_module(os.path.basename(path)[:-3]).ANIMALS
picked = [k for k in kinds if not only or any(o in k.asset_id for o in only)]
raise SystemExit(run([k() for k in picked], group=not only))

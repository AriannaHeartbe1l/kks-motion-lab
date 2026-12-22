"""Run in an empty Blender factory session. Never opens or saves a .blend file."""

import importlib.util
from pathlib import Path
import sys
import tempfile

import bpy

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from kks_motion_lab.scan import scan
from kks_motion_lab.validation import load

spec = importlib.util.spec_from_file_location("adapter", ROOT / "adapters/blender_export.py")
adapter = importlib.util.module_from_spec(spec)
spec.loader.exec_module(adapter)


def triangle(name, vertices):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(vertices, [], [(0, 1, 2)])
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.scene.collection.objects.link(obj)
    return obj


scene = bpy.context.scene
panel = triangle("SyntheticPanel", [(-8, 0, 0), (8, 0, 0), (0, 6, 0)])
trim = triangle("SyntheticTrim", [(0, 1, -4), (2, 3, 4), (-2, 3, 4)])
panel.location.x = trim.location.x = 50
for k, z in ((0, 10), (2, 0), (4, 10)):
    trim.location.z = z
    trim.keyframe_insert(data_path="location", frame=k)
scene.frame_set(11, subframe=0.25)
with tempfile.TemporaryDirectory() as temp:
    path = Path(temp) / "sequence.json"
    args = ["--body", panel.name, "--garment", trim.name, "--start", "0", "--end", "4",
            "--step", "2", "--clip", "fold", "--pair", "panel / trim", "--outfit", "sample",
            "--output", str(path)]
    adapter.main(args)
    doc = load(path)
    assert doc["frames"][0]["body"][0][0] == 42
    rows = scan(doc)["frames"]
    assert [(r["frame"], r["pairs"]) for r in rows] == [(0, 0), (2, 1), (4, 0)]
    assert scene.frame_current == 11 and scene.frame_subframe == 0.25
    try:
        adapter.main(args)
    except FileExistsError:
        pass
    else:
        raise AssertionError("existing file was overwritten")
    trim.modifiers.new("Topology test", "SUBSURF").levels = 1
    try:
        adapter.evaluated(trim, bpy.context.evaluated_depsgraph_get(), (3, ((0, 1, 2),)))
    except ValueError as exc:
        assert "topology changed" in str(exc)
    else:
        raise AssertionError("topology change was missed")
print("PASS | evaluated geometry, animation, source frames, restore, topology and overwrite guard")

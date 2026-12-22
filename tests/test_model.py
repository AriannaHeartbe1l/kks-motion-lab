import json
from pathlib import Path
import struct
import tempfile
import unittest

from kks_motion_lab.model import inspect_model


def write_glb(path, *, scale=1.0, name="panel", malformed=None, joint="root", sparse=False):
    raw = struct.pack("<9f3H", 0, 0, 0, scale, 0, 0, 0, 1, 0, 0, 1, 2) + b"\0\0"
    raw += bytes(12) + struct.pack("<12f", *([1, 0, 0, 0] * 3))
    doc = {
        "asset": {"version": "2.0"},
        "buffers": [{"byteLength": len(raw)}],
        "bufferViews": [{"buffer": 0, "byteOffset": i, "byteLength": n}
                        for i, n in [(0, 36), (36, 6), (44, 12), (56, 48)]],
        "accessors": [
            dict(bufferView=i, count=3, componentType=c, type=t)
            for i, (c, t) in enumerate(((5126, "VEC3"), (5123, "SCALAR"),
                                        (5121, "VEC4"), (5126, "VEC4")))
        ],
        "nodes": [{"name": joint}, {"name": name, "mesh": 0, "skin": 0,
                                    "extras": {"slot": "outer"}}],
        "skins": [{"joints": [0]}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0, "JOINTS_0": 2,
                                                   "WEIGHTS_0": 3}, "indices": 1}]}],
    }
    if sparse:
        doc["accessors"].append({"componentType": 5126, "count": 3, "type": "VEC3",
                                 "sparse": {"count": 3, "indices": {"componentType": 5123,
                                                                   "bufferView": 1},
                                            "values": {"bufferView": 0}}})
        doc["meshes"][0]["primitives"][0]["targets"] = [{"POSITION": 4}]
    if malformed == "length":
        doc["bufferViews"][0]["byteLength"] = 3
    if malformed == "cycle":
        doc["nodes"][0]["children"] = [0]
    if malformed == "external":
        doc["buffers"][0]["uri"] = "outside.bin"
    if malformed == "duplicate":
        doc["nodes"].append(doc["nodes"][1])
    if malformed == "negative":
        doc["nodes"][1]["mesh"] = -1
    if malformed == "unhashable":
        doc["meshes"][0]["primitives"][0]["attributes"]["POSITION"] = []
    chunk = json.dumps(doc).encode()
    chunk += b" " * (-len(chunk) % 4)
    path.write_bytes(struct.pack("<4sIII4s", b"glTF", 2, 28 + len(chunk) + len(raw),
                                 len(chunk), b"JSON") + chunk
                     + struct.pack("<I4s", len(raw), b"BIN\0") + raw)


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.a = Path(self.tmp.name) / "a.glb"
        self.b = Path(self.tmp.name) / "b.glb"
        write_glb(self.a)

    def test_compare(self):
        self.assertEqual(inspect_model(self.a)["baseline"]["skinJointCounts"], [1])
        self.assertEqual(inspect_model(self.a, self.a)["changed"], [])
        write_glb(self.b, scale=2)
        delta = inspect_model(self.a, self.b)
        self.assertTrue(delta["sameRig"])
        self.assertEqual(delta["affectedSlots"], ["outer"])
        self.assertEqual(delta["changed"], ["panel"])

    def test_rig_and_name_change(self):
        write_glb(self.b, name="hood", joint="hips")
        delta = inspect_model(self.a, self.b)
        self.assertFalse(delta["sameRig"])
        self.assertEqual(delta["added"], ["hood"])
        self.assertEqual(delta["removed"], ["panel"])

    def test_sparse_morph(self):
        write_glb(self.b, sparse=True)
        delta = inspect_model(self.a, self.b)
        self.assertEqual(delta["candidate"]["morphTargetCounts"], {"panel": 1})
        self.assertEqual(delta["changed"], ["panel"])

    def test_malformed_glb(self):
        for issue in ("length", "external", "cycle", "duplicate", "negative", "unhashable"):
            write_glb(self.b, malformed=issue)
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                inspect_model(self.b)
        self.b.write_bytes(b"glTF")
        with self.assertRaises(ValueError):
            inspect_model(self.b)

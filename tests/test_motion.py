import gzip
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
import zlib

from kks_motion_lab.library import build, sample
from kks_motion_lab.motions import ACTIONS, clip
from kks_motion_lab.pack import check_pack
from kks_motion_lab.pose import align
from kks_motion_lab.samples import poses
from kks_motion_lab.validation import dump, load

QC = Path(__file__).resolve().parents[1] / "examples" / "qc"


class AlignTests(unittest.TestCase):
    def test_sparse_and_permuted(self):
        source, capture = poses()
        source["notes"] = {"irrelevant": "discarded"}
        output, stats = align(source, capture)
        self.assertEqual(stats["changedBones"], 1)
        self.assertEqual(stats["peakAbsDelta"]["localRotation"], 0)
        self.assertEqual(stats["uncaptured"], 1)
        self.assertEqual([r["frame"] for r in output["frames"]], [0, 15])
        self.assertEqual(output["frames"][1]["localPosition"][1], [0, 1.25, 0])
        self.assertIsNone(output["notes"]["ikEnabled"])
        self.assertNotIn("irrelevant", output["notes"])

    def test_target_paths_strict_auxiliary_duplicates_allowed(self):
        source, capture = poses()
        capture["paths"][1] = "root"
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            align(source, capture)
        capture["paths"][1] = "helper"
        capture["paths"].append("helper")
        for row in capture["frames"]:
            row["p"].append(row["p"][1])
            row["n"] += 1
        self.assertEqual(align(source, capture)[1]["ignoredPaths"], 2)
        source["bones"][1]["parent"] = 1
        with self.assertRaisesRegex(ValueError, "parent"):
            align(source, capture)

    def test_timing_job_and_width(self):
        for change in ({"job": "wrong"}, {"fps": 24}, {"ikData": 1}):
            source, capture = poses()
            with self.subTest(change=change), self.assertRaises(ValueError):
                align(source, {**capture, **change})
        for change in ({"n": 2}, {"f": 0}, {"f": 42}, {"t": 0.1}, {"p": []}):
            source, capture = poses()
            capture["frames"][-1].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                align(source, capture)

    def test_bad_transforms(self):
        for bad in (0, float("inf"), None, False):
            source, capture = poses()
            capture["frames"][0]["p"][0][6] = bad
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                align(source, capture)
        source, capture = poses()
        source["frames"][0]["localScale"][0] = [0]
        with self.assertRaisesRegex(ValueError, "localScale"):
            align(source, capture)


class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "motions"

    def test_build_and_sample_original_ids(self):
        stats = build((clip(name) for name in ACTIONS), self.root)
        self.assertEqual(stats["clips"], len(ACTIONS))
        self.assertEqual(stats["frames"], 488)
        self.assertEqual(stats["bones"], 20)
        for name in ACTIONS:
            out = sample(self.root, name, [0, 15, 30, 45, 60])
            self.assertEqual([r["frame"] for r in out["frames"]], [0, 15, 30, 45, 60])
            self.assertEqual(out["frames"], sample(QC, name, [0, 15, 30, 45, 60])["frames"])
            self.assertEqual(out["frames"][0]["localPosition"], out["frames"][-1]["localPosition"])
        positions = sample(self.root, "squat", [30])["frames"][0]["localPosition"]
        self.assertLess(positions[1][1], 0.60)

    def test_validate_every_stored_value(self):
        count = 0
        for name in ACTIONS:
            fixture = clip(name)
            actual = sample(QC, name)
            self.assertEqual(actual["bones"], fixture["bones"])
            for a, b in zip(actual["frames"], fixture["frames"], strict=True):
                for key in ("localRotation", "localPosition", "localScale"):
                    for v, w in zip(a[key], b[key], strict=True):
                        for x, y in zip(v, w, strict=True):
                            self.assertAlmostEqual(x, y, delta=1e-6)
                            count += 1
        self.assertEqual(count, 97600)

    def test_unknown_or_ambiguous_selection(self):
        for selected in ([], [1, 1], [0, 61], [-1], [True], [2, 1]):
            with self.subTest(frames=selected), self.assertRaises(ValueError):
                sample(QC, "breath", selected)
        with self.assertRaisesRegex(ValueError, "unknown clip"):
            sample(QC, "never_seen")

    def test_never_overwrite_or_leave_partial_library(self):
        for inputs in ([], [clip("squat"), clip("squat")], [poses()[0]]):
            with self.assertRaises(ValueError):
                build(inputs, self.root)
            self.assertFalse(self.root.exists())
        build([clip("breath")], self.root)
        with self.assertRaisesRegex(ValueError, "new output"):
            build([clip("squat")], self.root)
        self.assertEqual(check_pack(self.root)["clips"], 1)

    def test_inconsistent_topology_rejected(self):
        a, b = clip("squat"), clip("twist")
        b["bones"][-1].update(name="changed", path=b["bones"][-1]["path"][:-5] + "changed")
        with self.assertRaisesRegex(ValueError, "skeleton mismatch"):
            build([a, b], self.root)

    def test_bad_offsets_and_traversal(self):
        build([clip("reach")], self.root)
        path = self.root / "index.json"
        row = load(path)[0]
        for change in ({"shard": "../outside"}, {"off": 10}, {"fps": 0}, {"len": True},
                       {"unknownBindings": 999}, {"actionId": "other"}):
            path.write_text(dump([{**row, **change}]), encoding="utf-8")
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_pack(self.root, deep=True)

    def test_tampered_record(self):
        build([clip("turn_stop")], self.root)
        shard = self.root / "data/local_01.bin.gz"
        payload = gzip.decompress(shard.read_bytes())
        for changed in (b"x" + payload[1:], payload[:-1], payload + b"\x00",
                        payload.replace(b'"fps":30', b'"fps":60')):
            shard.write_bytes(gzip.compress(changed))
            self.assertFalse(check_pack(self.root)["deep"])
            with self.assertRaises(ValueError):
                check_pack(self.root, deep=True)

    def test_streamed_dense_constant_and_rest_channels(self):
        # 同一个位置向量的三轴分属三种存储，其他通道应回填参考姿态。
        self.root.mkdir()
        (self.root / "data").mkdir()
        meta = dict(fps=2, frames=2, loop=False, dr=2, db=0, s=1, d=1, dc=1)
        header = json.dumps(meta).encode()
        streams = (struct.pack("<fiiffff", 0, 1, 0, 0, 0, 4, 1)
                   + struct.pack("<fiiffff", 1, 1, 0, 0, 0, 0, 5))
        binding = struct.pack("<IBBH", zlib.crc32(b"root"), 1, 4, 0)
        blob = (b"KCP1" + struct.pack("<I", len(header)) + header
                + struct.pack("<I", 1) + binding + struct.pack("<I", len(streams) // 4) + streams
                + struct.pack("<IffIf", 2, 7, 8, 1, 9))
        (self.root / "data/example.bin.gz").write_bytes(gzip.compress(blob))
        entry = dict(id="test", actionId="test", shard="example", frames=2, fps=2, loop=False,
                     bindings=1, unknownBindings=0, off=0, len=len(blob), streamed=1, dense=1, const=1)
        skeleton = dict(bones=[dict(name="root", path="root", parent=-1)],
                        rest=dict(localPosition=[[0, 0, 0]], localScale=[[1, 1, 1]],
                                  localRotation=[[0, 0, 0, 1]]))
        (self.root / "index.json").write_text(dump([entry]), encoding="utf-8")
        (self.root / "skeleton.json").write_text(dump(skeleton), encoding="utf-8")
        self.assertTrue(check_pack(self.root, deep=True)["deep"])
        a, b = sample(self.root, "test")["frames"]
        self.assertEqual(a["localPosition"], [[1, 7, 9]])
        self.assertEqual(b["localPosition"], [[3, 8, 9]])
        self.assertEqual(a["localRotation"], [[0, 0, 0, 1]])

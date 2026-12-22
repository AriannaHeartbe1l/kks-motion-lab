import gzip
import hashlib
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
import unittest
from zipfile import ZipFile
import zlib

from kks_motion_lab.extract import (NATIVE_ROOT, SKELETON_FILE, Bundle, discover, encode_clip,
                                   extract, inventory)
from kks_motion_lab.library import sample
from kks_motion_lab.pack import check_pack
from kks_motion_lab.plan import prepare
from kks_motion_lab.validation import load


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.game = self.base / "game"
        self.folder = self.game / NATIVE_ROOT
        self.folder.mkdir(parents=True)
        (self.folder / "01_01.unity3d").touch()
        (self.game / SKELETON_FILE).parent.mkdir(parents=True)
        (self.game / SKELETON_FILE).touch()
        self.mods = self.game / "mods"
        self.mods.mkdir()

    def test_native_mod_order_scope_and_damaged_zip(self):
        with ZipFile(self.mods / "c.ZIPMOD", "w") as archive:
            archive.writestr("abdata/h/anim/female/b.unity3d", b"b")
            archive.writestr(r"abdata\h\anim\female\a.unity3d", b"a")
            archive.writestr("abdata/h/anim/other/c.unity3d", b"")
        with ZipFile(self.mods / "a.zipmod", "w") as archive:
            archive.writestr("abdata/h/anim/female/one.unity3d", b"1")
        (self.mods / "b.zipmod").write_bytes(b"bad")
        files, errors, counts = discover(self.game)
        self.assertEqual([x.shard for x in files], ["nat_01_01", "mod_01_01", "mod_02_01", "mod_02_02"])
        self.assertEqual((len(errors), counts["modPacks"], counts["modBundles"]), (1, 2, 3))
        self.assertTrue(inventory(self.game)["incomplete"])
        result = inventory(self.game, native_only=True)
        self.assertEqual(result["modBundles"], 0)
        self.assertFalse(result["incomplete"])

    def test_empty_unrecognized_and_colliding_sources(self):
        (self.folder / "01-1.unity3d").touch()
        (self.folder / "01 01.unity3d").touch()
        with self.assertRaisesRegex(ValueError, "collision"):
            inventory(self.game)
        (self.folder / "01 01.unity3d").unlink()
        with self.assertRaisesRegex(ValueError, "outside the game"):
            extract(self.game, self.game / "output")
        with self.assertRaisesRegex(ValueError, "new directory"):
            extract(self.game, self.mods)
        with self.assertRaisesRegex(ValueError, "reference skeleton"):
            extract(self.game, self.base / "bad", loader=lambda _: NS(objects=[]))
        self.assertFalse((self.base / "bad").exists())

    def test_empty_clip_unknown_binding_and_legacy(self):
        path = zlib.crc32(b"cf_j_root/unknown")
        channels = NS(m_StreamedClip=NS(curveCount=0, data=None),
                      m_DenseClip=NS(m_FrameCount=0, m_CurveCount=3, m_SampleRate=0.0,
                                     m_SampleArray=[], m_BeginTime=0.0),
                      m_ConstantClip=NS(data=[]))
        clip = NS(m_Legacy=False, m_SampleRate=30.0,
                  m_MuscleClip=NS(m_Clip=NS(data=channels), m_StopTime=0, m_StartTime=0, m_LoopTime=False),
                  m_ClipBindingConstant=NS(genericBindings=[NS(path=path, attribute=1, typeID=4)]))
        source = Bundle("nat_01", Path("clip.unity3d"))
        row, _ = encode_clip(clip, source, 1, 0, set())
        self.assertEqual((row["frames"], row["unknownBindings"]), (0, 1))
        clip.m_SampleRate = 0
        self.assertEqual(encode_clip(clip, source, 1, 0, set())[0]["fps"], 30)
        clip.m_Legacy = True
        with self.assertRaisesRegex(ValueError, "legacy"):
            encode_clip(clip, source, 1, 0, set())
        clip.m_Legacy = False
        channels.m_DenseClip.m_CurveCount = 1
        with self.assertRaisesRegex(ValueError, "curve width"):
            encode_clip(clip, source, 1, 0, set())


@unittest.skipUnless(find_spec("UnityPy"), "optional UnityPy integration")
class UnityIntegrationTests(unittest.TestCase):
    def setUp(self):
        if __package__:
            from .unity_fixture import create
        else:
            from unity_fixture import create
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "sample game"
        self.pack = self.base / "library"
        create(self.root)

    def test_read_unity_files_and_zipmod_round_trip(self):
        def snapshot():
            return {f.relative_to(self.root): f.read_bytes() for f in self.root.rglob("*") if f.is_file()}
        original = snapshot()
        report = extract(self.root, self.pack)
        self.assertFalse(report["incomplete"])
        self.assertEqual((report["nativeClips"], report["modClips"], report["frames"]), (2, 1, 9))
        self.assertEqual(snapshot(), original)
        self.assertEqual(check_pack(self.pack, deep=True)["shards"], 2)
        registry = load(self.pack / "clips.local.json")["clips"]
        self.assertEqual(registry["nat_01_01_00001"]["clip"], "earlier")
        for key, y in (("nat_01_01_00001", .25), ("nat_01_01_00002", .75), ("mod_01_01_00001", .5)):
            self.assertEqual(sample(self.pack, key, [1])["frames"][0]["localPosition"][1], [0, y, 0])
        for line in (self.pack / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
            expected, name = line.split("  ")
            self.assertEqual(hashlib.sha256((self.pack / name).read_bytes()).hexdigest(), expected)
        plan = prepare(self.pack, self.base / "report", all_clips=True, live=True)
        self.assertEqual(plan["summary"]["expectedSteps"], 9)
        with self.assertRaisesRegex(ValueError, "new directory"):
            extract(self.root, self.pack)

    def test_empty_entry_retains_ordinal_without_a_playback_row(self):
        if __package__:
            from .unity_fixture import _bundle, _clip, _serialized
        else:
            from unity_fixture import _bundle, _clip, _serialized
        empty = _clip("zero", .5)
        dense = empty["m_MuscleClip"]["m_Clip"]["data"]["m_DenseClip"]
        dense.update(m_FrameCount=0, m_SampleArray=[])
        (self.root / NATIVE_ROOT / "01_01.unity3d").write_bytes(_bundle(_serialized(
            [(1, 74, empty), (2, 74, _clip("playable", .25))])))
        result = extract(self.root, self.pack, native_only=True)
        self.assertEqual((result["clips"], result["emptyClips"]), (2, 1))
        target = self.base / "plan"
        plan = prepare(self.pack, target, all_clips=True, live=True)
        self.assertEqual(plan["summary"]["expectedRows"], 3)
        rows = (target / "jobs.tsv").read_text().splitlines()
        self.assertEqual(len(rows), 2)
        self.assertTrue(rows[1].startswith("1\t"))
        with self.assertRaisesRegex(ValueError, "zero frames"):
            prepare(self.pack, self.base / "empty", clips=["nat_01_01_00001"])

    def test_reject_changed_pose_or_valid_looking_shard(self):
        extract(self.root, self.pack)
        path = self.pack / "data" / "nat_01_01.bin.gz"
        data = bytearray(gzip.decompress(path.read_bytes()))
        data[-8] ^= 1
        path.write_bytes(gzip.compress(data))
        with self.assertRaisesRegex(ValueError, "digest"):
            check_pack(self.pack, deep=True)
        with (self.pack / "skeleton.json").open("a") as stream:
            stream.write(" ")
        with self.assertRaisesRegex(ValueError, "skeleton.json"):
            prepare(self.pack, self.base / "plan", take=1)

    def test_bad_archive_does_not_mask_valid_data(self):
        (self.root / "mods" / "damaged.zipmod").write_bytes(b"damaged")
        result = extract(self.root, self.pack)
        self.assertEqual((result["incomplete"], result["issues"], result["clips"]), (True, 1, 3))
        errors = load(self.pack / "errors.local.json")
        self.assertEqual(errors[0]["file"], "mods/damaged.zipmod")
        self.assertTrue(prepare(self.pack, self.base / "job", take=1)["summary"]["sourceIncomplete"])
        native = extract(self.root, self.base / "native", native_only=True)
        self.assertEqual((native["incomplete"], native["modBundles"], native["frames"]), (False, 0, 6))

    def test_no_actions_still_produces_an_issue_inventory(self):
        (self.root / NATIVE_ROOT / "01_01.unity3d").write_bytes(b"not a Unity resource")
        result = extract(self.root, self.pack, native_only=True)
        self.assertTrue(result["incomplete"])
        self.assertEqual(result["clips"], 0)
        self.assertTrue(load(self.pack / "errors.local.json"))
        self.assertFalse(list((self.pack / "data").iterdir()))

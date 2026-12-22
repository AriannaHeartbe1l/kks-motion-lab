"""Optional .NET smoke tests. No game, NuGet packages or Unity DLLs required."""

import gzip
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import zlib

from kks_motion_lab.library import sample
from kks_motion_lab.plan import prepare
from kks_motion_lab.samples import meshes
from kks_motion_lab.scan import scan
from kks_motion_lab.validation import dump, save_new

BASE = Path(__file__).resolve().parents[1]
RUNTIME = BASE / "kks_motion_lab" / "runtime"


def dotnet_path(option, prefix=""):
    rows = subprocess.check_output(["dotnet", option], text=True).splitlines()
    for line in reversed(rows):
        if line.startswith(prefix) and " [" in line:
            version, folder = line[len(prefix):].split(" [")
            return Path(folder.rstrip("]")) / version
    raise unittest.SkipTest("no compatible .NET SDK or runtime")


@unittest.skipUnless(shutil.which("dotnet"), "optional .NET smoke test")
class RuntimeCoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        runtime = dotnet_path("--list-runtimes", "Microsoft.NETCore.App ")
        csc = os.getenv("KKS_TEST_CSC") or dotnet_path("--list-sdks") / "Roslyn/bincore/csc.dll"
        cls.exe = cls.work / "Smoke.dll"
        refs = [runtime / name for name in ("System.Private.CoreLib.dll", "System.Runtime.dll",
                "System.Console.dll", "System.Collections.dll", "System.Text.RegularExpressions.dll",
                "System.IO.Compression.dll", "System.Security.Cryptography.dll",
                "System.Security.Cryptography.Algorithms.dll", "System.Security.Cryptography.Primitives.dll")]
        subprocess.run(["dotnet", str(csc), "-nologo", "-noconfig", "-nostdlib", "-langversion:5",
                        "-target:exe", "-out:" + str(cls.exe), *("-r:" + str(p) for p in refs if p.is_file()),
                        str(RUNTIME / "ReplayData.cs"), str(RUNTIME / "CrossingTree.cs"),
                        str(BASE / "tests/RuntimeSmoke.cs")], check=True)
        save_new(cls.work / "Smoke.runtimeconfig.json", dump({"runtimeOptions": {
            "framework": {"name": "Microsoft.NETCore.App", "version": runtime.name}}}))

    def check_core(self, pack, frames, **selection):
        plan = self.work / self._testMethodName
        prepare(pack, plan, **selection)
        poses = plan / "reference.bin"
        poses.write_bytes(struct.pack(f"<{len(frames)}f", *frames))
        geometry = plan / "geometry.bin"
        with geometry.open("wb") as stream:
            stream.write(struct.pack("<i", 36))
            for changed in (False, True):
                doc = meshes(changed)
                doc["frames"][0]["body"][0] = doc["frames"][0]["body"][1]
                for row, counts in zip(doc["frames"], scan(doc)["frames"], strict=True):
                    for group in ("body", "garment"):
                        for v in row[group]:
                            stream.write(struct.pack("<fff", *v))
                    stream.write(struct.pack("<ii", counts["pairs"], int(row["frame"] == 0)))
        result = subprocess.check_output(["dotnet", str(self.exe), str(pack), str(plan),
                                          str(poses), str(geometry)], text=True)
        self.assertEqual(int(result), len(frames))

    def test_all_dense_values(self):
        pack = BASE / "examples" / "qc"
        values = []
        from kks_motion_lab.motions import ACTIONS
        for name in ACTIONS:
            for row in sample(pack, name)["frames"]:
                for channels in zip(row["localPosition"], row["localRotation"], row["localScale"], strict=True):
                    for v in channels:
                        values.extend(v)
        self.assertEqual(len(values), 97600)
        self.check_core(pack, values, all_clips=True)

    def test_interleaved_columns(self):
        pack = self.work / "mixed"
        (pack / "data").mkdir(parents=True)
        header = dump(dict(fps=2, frames=2, loop=False, dr=2, db=0, s=1, d=1, dc=1)).encode()
        keys = (struct.pack("<fiiffff", 0, 1, 0, 0, 0, 4, 1)
                + struct.pack("<fiiffff", 1, 1, 0, 0, 0, 0, 5))
        binding = struct.pack("<IBBH", zlib.crc32(b"root"), 1, 4, 0)
        blob = (b"KCP1" + struct.pack("<I", len(header)) + header
                + struct.pack("<I", 1) + binding + struct.pack("<I", len(keys) // 4) + keys
                + struct.pack("<IffIf", 2, 7, 8, 1, 9))
        (pack / "data/part.bin.gz").write_bytes(gzip.compress(blob * 2))
        records = [dict(id=k, actionId=k, shard="part", frames=2, fps=2, loop=False, bindings=1,
                        unknownBindings=0, off=i*len(blob), len=len(blob), streamed=1, dense=1, const=1)
                   for i, k in enumerate(("first", "second"))]
        save_new(pack / "index.json", dump(records))
        save_new(pack / "skeleton.json", dump(dict(bones=[dict(name="root", path="root", parent=-1)],
                 rest=dict(localPosition=[[0, 0, 0]], localScale=[[1, 1, 1]], localRotation=[[0, 0, 0, 1]]))))
        self.check_core(pack, [1, 7, 9, 3, 8, 9], clips=["second"])

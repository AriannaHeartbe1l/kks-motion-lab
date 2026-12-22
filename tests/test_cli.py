from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest

from adapters.verify_glm import compare_installation, verify
from kks_motion_lab.cli import main
from kks_motion_lab.samples import meshes, poses
from kks_motion_lab.validation import dump, load, save_new

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def command(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            result = main(list(map(str, args)))
        self.assertNotIn("Traceback", err.getvalue())
        return result, out.getvalue(), err.getvalue()

    def test_demo_and_flags(self):
        code, text, err = self.command("demo")
        self.assertEqual(code, 0)
        self.assertIn("Regressed frames: 28", text)
        self.assertEqual(err, "")
        code, text, _ = self.command("demo", "--json", "--fail-on-regression")
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(text)["regressed"], [28])
        for command, args in (("scan", ["before.json"]), ("compare", ["before.json", "after.json"])):
            code, _, _ = self.command(command, *(EXAMPLES / name for name in args), "--fail-on-hit")
            self.assertEqual(code, 1)

    def test_examples_reproducible(self):
        for name, expected in zip(("before", "after", "clip", "capture"),
                                  (meshes(), meshes(True), *poses()), strict=True):
            self.assertEqual(load(EXAMPLES / (name + ".json")), expected)

    def test_incomplete(self):
        a = meshes()
        a["frames"][1]["body"][1] = a["frames"][1]["body"][0]
        file = self.root / "partial.json"
        save_new(file, dump(a))
        code, body, _ = self.command("scan", file, "--fail-on-hit")
        self.assertEqual(code, 3)
        self.assertIn("Incomplete", body)

    def test_html_escapes_labels_and_refuses_overwrite(self):
        doc = meshes()
        doc["clip"] = "<b>fold</b>"
        file = self.root / "case.json"
        out = self.root / "review.html"
        save_new(file, dump(doc))
        self.assertEqual(self.command("scan", file, "--html", out)[0], 0)
        html = out.read_text(encoding="utf-8")
        self.assertIn("&lt;b&gt;fold&lt;/b&gt;", html)
        self.assertNotIn("<b>fold</b>", html)
        self.assertNotIn("<script", html)
        self.assertEqual(self.command("demo", "--html", out)[0], 2)
        self.assertEqual(out.read_text(encoding="utf-8"), html)

    def test_invalid_documents(self):
        file = self.root / "broken.json"
        for example in ('{"a":1,"a":2}', "null", "NaN", "{", "[]", "false"):
            file.write_text(example, encoding="utf-8")
            self.assertEqual(self.command("scan", file)[0], 2)

    def test_library_round_trip(self):
        root = self.root / "qc"
        self.assertEqual(self.command("fixtures", "--out", root)[0], 0)
        code, report, _ = self.command("pack", root, "--deep")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(report)["frames"], 488)
        out = self.root / "reach.json"
        self.assertEqual(self.command("sample", root, "reach", "--out", out)[0], 0)
        self.assertEqual(self.command("build", out, "--out", self.root / "one")[0], 0)
        self.assertEqual(self.command("build", out, "--out", root)[0], 2)
        self.assertEqual(self.command("sample", root, "twist", "--out", out)[0], 2)
        self.assertEqual(load(out)["actionId"], "reach")

    def test_align_writes_only_new_file(self):
        dest = self.root / "pose.json"
        args = ("align", EXAMPLES / "clip.json", EXAMPLES / "capture.json", "--out", dest)
        code, report, _ = self.command(*args)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(report)["changedBones"], 1)
        self.assertEqual(load(dest)["stage"], "postIK")
        self.assertEqual(self.command(*args)[0], 2)


class InstallationTests(unittest.TestCase):
    def test_package_and_installation_diagnostics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "BepInEx/plugins"
            folder.mkdir(parents=True)
            name = "BepInEx/plugins/Example.dll"
            path = root / name
            path.write_bytes(b"synthetic")
            hashes = {name: hashlib.sha256(path.read_bytes()).hexdigest()}
            compare_installation(root, hashes)
            with self.assertRaisesRegex(ValueError, "length"):
                verify(path)
            (folder / "old").mkdir()
            duplicate = folder / "old/example.DLL"
            duplicate.write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError, "multiple copies"):
                compare_installation(root, hashes)
            duplicate.unlink()
            path.write_bytes(b"revised")
            with self.assertRaisesRegex(ValueError, "changed"):
                compare_installation(root, hashes)
            path.unlink()
            with self.assertRaisesRegex(ValueError, "missing"):
                compare_installation(root, hashes)

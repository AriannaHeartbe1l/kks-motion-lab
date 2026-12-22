from contextlib import redirect_stderr, redirect_stdout
import csv
import io
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

from kks_motion_lab.cli import main
from kks_motion_lab.library import build
from kks_motion_lab.motions import clip
from kks_motion_lab.plan import digest, prepare
from kks_motion_lab.replay import EXE, PLUGIN, _ensure_idle, _execute, _settings, regress
from kks_motion_lab.results import COLUMNS, review
from kks_motion_lab.validation import dump, load, save_new

QC = Path(__file__).resolve().parents[1] / "examples" / "qc"


def command(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stderr(err), redirect_stdout(out):
        code = main(list(map(str, args)))
    return code, out.getvalue(), err.getvalue()


def tiny_pack(path):
    action = clip("squat")
    action["frames"] = action["frames"][:3]
    old = action["bones"][0]["name"]
    action["bones"][0]["name"] = "cf_j_root"
    for bone in action["bones"]:
        bone["path"] = "cf_j_root" + bone["path"][len(old):]
    build([action], path)


class ReplayPlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "plan"

    def test_existing_kks_session_is_left_alone(self):
        with patch.dict("os.environ", {"SystemRoot": str(self.root)}), \
                patch("kks_motion_lab.replay.subprocess.run") as run:
            run.return_value = Mock(returncode=0, stdout=b'"KoikatsuSunshine.exe","427"')
            with self.assertRaisesRegex(ValueError, "already running"):
                _ensure_idle()
            run.return_value = Mock(returncode=0, stdout=b"no matching processes")
            _ensure_idle()
            run.return_value = Mock(returncode=1, stdout=b"")
            with self.assertRaisesRegex(ValueError, "cannot check"):
                _ensure_idle()

    def test_multi_outfit_sparse(self):
        code, text, _ = command("regress", QC, "--out", self.out, "--all", "--outfits", 0, 1,
                                "--frames", 15, 30, 45, "--prepare-only")
        self.assertEqual(code, 0)
        self.assertIn('"launched": false', text)
        plan = load(self.out / "plan.json")
        self.assertEqual(plan["summary"]["expectedSteps"], 976)
        self.assertEqual(plan["summary"]["expectedRows"], 48)
        self.assertEqual(len((self.out / "bones.tsv").read_text().splitlines()), 20)
        self.assertEqual(len((self.out / "jobs.tsv").read_text().splitlines()), 9)
        self.assertEqual(command("review-run", self.out)[0], 2)
        self.assertEqual(command("regress", QC, "--all", "--prepare-only", "--out", self.out)[0], 2)

    def test_stable_ordinals_and_subsets(self):
        all_rows = load(QC / "index.json")
        ids = [all_rows[i]["id"] for i in [6, 1, 4]]
        plan = prepare(QC, self.out, clips=ids)
        self.assertEqual([j["ordinal"] for j in plan["jobs"]], [1, 4, 6])
        for field, value, count in (("take", 2, 2), ("shards", ["local_01"], 8)):
            result = prepare(QC, self.root / field, **{field: value})
            self.assertEqual(result["summary"]["playable"], count)

    def test_reject_ambiguous_selections_and_bad_frames(self):
        for args in (dict(clips=["none"]), dict(shards=["missing"]), dict(take=0),
                     dict(clips=["squat", "squat"]), dict(all_clips=True, take=1),
                     dict(take=1, outfits=[0, 7]), dict(take=1, outfits=[2, 2]),
                     dict(take=1, frames=[1, 1]), dict(take=1, frames=[61]),
                     dict(take=1, pair=["x", "x"]), dict(take=1, pair=["a\nb", "c"]),
                     dict(take=1, ik=True), dict(take=1, controller=["x", "y"])):
            with self.subTest(args=args), self.assertRaises(ValueError):
                prepare(QC, self.out, **args)
        self.assertFalse(self.out.exists())
        with self.assertRaisesRegex(ValueError, "cf_j_root"):
            prepare(QC, self.out, live=True, take=1)
        with self.assertRaisesRegex(ValueError, "outside"):
            prepare(QC, QC / "not-an-output", take=1)

    def test_unrelated_metadata_and_controller(self):
        pack = self.root / "pack"
        tiny_pack(pack)
        save_new(pack / "clips.local.json", dump({"clips": {"squat": {"clip": "test", "controllers": ["ctrl"]}}}))
        save_new(pack / "sources.local.json", dump({"local_01": {"member": "abdata/test/one.unity3d"}}))
        with self.assertRaisesRegex(ValueError, "does not reference"):
            prepare(pack, self.out, clips=["squat"], controller=["wrong", "state"])
        result = prepare(pack, self.out, live=True, clips=["squat"], controller=["ctrl", "state"], ik=True)
        self.assertEqual(result["controller"], {"asset": "test/one.unity3d", "name": "ctrl",
                                                "state": "state", "clip": "test", "ik": True})
        hashes = {k: "f" * 64 for k in ("plan.json", "jobs.tsv", "bones.tsv", "card")}
        self.assertEqual(_settings("t", self.root, pack, "样本 卡.png", result, 60, hashes).splitlines()[9:14],
                         ["test/one.unity3d", "ctrl", "state", "test", "1"])
        save_new(pack / "extraction.json", dump({"indexSha256": "wrong"}))
        with self.assertRaisesRegex(ValueError, "match index"):
            prepare(pack, self.root / "bad", take=1)


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pack = self.root / "pack"
        tiny_pack(self.pack)

    def completed(self, name, hits=(0, 0, 0), change=None, outfit=0, game="a"):
        folder = self.root / name
        plan = prepare(self.pack, folder, live=True, take=1, outfits=[outfit],
                       pair=["@body", "cloth"] if hits is not None else None)
        hashes = {f: digest(folder / f) for f in ("plan.json", "jobs.tsv", "bones.tsv")}
        hashes.update(game=game * 64, driver="b" * 64, card="c" * 64)
        token = "1" * 32
        save_new(folder / "run.json", dump(dict(schema="kks-run-1", token=token, hashes=hashes)))
        save_new(folder / "started.txt", token + "\n")
        rows = [[outfit, 0, i, plan["jobs"][0]["bindings"], 0, 0, 8, 0, 30, 1, 0.0,
                 hits[i] if hits is not None else -1, 0, -1] for i in range(3)]
        if change:
            change(rows)
        with (folder / "frames.csv").open("w", encoding="utf-8", newline="") as stream:
            csv.writer(stream).writerows([COLUMNS, *rows])
        save_new(folder / "receipt.txt", token + "\n3\n3\n" + digest(folder / "frames.csv") + "\n")
        return folder

    def test_compare_every_frame_even_when_total_falls(self):
        a = self.completed("a", [0, 12, 0])
        b = self.completed("b", [0, 0, 1])
        info = review(b, baseline=a, output=b)
        self.assertEqual(info["regressed"], 1)
        self.assertEqual(info["fewerCrossings"], 1)
        self.assertEqual(info["peak"], {"action": "squat", "outfit": 0, "frame": 2, "pairs": 1})
        self.assertEqual(info["visualReview"], "pending")
        self.assertIn("more-crossings", (b / "findings.csv").read_text())
        self.assertEqual(command("review-run", b, "--baseline", a, "--fail-on-regression")[0], 1)
        self.assertEqual(command("review-run", b, "--fail-on-hit")[0], 1)
        self.assertEqual(command("review-run", b, "--fail-on-regression")[0], 2)
        self.assertEqual(command("review-run", b, "--out", self.root / "another")[0], 0)
        self.assertEqual(command("review-run", b, "--out", self.root / "another")[0], 2)

    def test_unmeasured_is_not_zero(self):
        a = self.completed("a", None)
        self.assertIsNone(review(a)["affected"])
        self.assertEqual(command("review-run", a, "--fail-on-hit")[0], 2)
        b = self.completed("b", None, lambda rows: rows[2].__setitem__(10, .005))
        self.assertEqual(review(b, baseline=a)["regressionsByFrame"], {"pose-delta-increased": 1})
        self.assertEqual(review(b, baseline=a, tolerance=.01)["regressed"], 0)

    def test_partial_coverage_and_body_loss(self):
        def degrade(rows):
            rows[0][3] -= 1
            rows[0][4] = 1
            rows[1][8:10] = [0, 0]
            rows[2][12] = 3
        a = self.completed("a")
        b = self.completed("b", change=degrade)
        result = review(b, baseline=a)
        self.assertTrue(result["incomplete"])
        self.assertEqual(result["regressed"], 3)
        self.assertEqual(command("review-run", b, "--baseline", a)[0], 3)

    def test_reject_malformed_or_missing_samples(self):
        for i, mutation in enumerate((lambda rows: rows.pop(), lambda rows: rows.reverse(),
                                      lambda rows: rows.__setitem__(1, rows[0]), lambda rows: rows.append(rows[1]),
                                      lambda rows: rows[0].__setitem__(10, "nan"),
                                      lambda rows: rows[0].__setitem__(3, 123),
                                      lambda rows: rows[0].__setitem__(11, -1))):
            with self.subTest(case=i):
                candidate = self.completed(str(i), change=mutation)
                self.assertEqual(command("review-run", candidate)[0], 2)

    def test_reject_incompatible_baseline_stale_or_mutated_evidence(self):
        a = self.completed("a")
        for b in (self.completed("b", outfit=1), self.completed("c", game="e"),
                  self.completed("d", None)):
            with self.assertRaisesRegex(ValueError, "baseline"):
                review(a, baseline=b)
        for i, name in enumerate(("plan.json", "frames.csv", "jobs.tsv", "started.txt", "receipt.txt")):
            folder = self.completed("bad" + str(i))
            with (folder / name).open("a") as stream:
                stream.write("changed")
            self.assertEqual(command("review-run", folder)[0], 2)
        save_new(a / "failure.txt", "failure")
        self.assertEqual(command("review-run", a)[0], 2)


class LauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.game = (self.root / "模拟 游戏").resolve()
        self.plugin = self.game / "BepInEx" / "plugins" / PLUGIN
        self.plugin.parent.mkdir(parents=True)
        self.driver = self.root / "driver"
        self.driver.write_bytes(b"fixture")
        self.out = self.root / "report"
        self.out.mkdir()
        idle = patch("kks_motion_lab.replay._ensure_idle")
        self.idle = idle.start()
        self.addCleanup(idle.stop)

    def launch(self, process):
        with patch("kks_motion_lab.replay.subprocess.Popen", return_value=process) as start:
            _execute(self.game, self.out, self.driver, "token", 30)
            return start

    def test_only_kks_exe_and_owned_plugin(self):
        process = Mock()
        process.wait.return_value = 0
        save_new(self.out / "receipt.txt", "fixture")
        start = self.launch(process)
        self.assertEqual(start.call_args.args[0][0], str(self.game / EXE))
        self.assertIn("-batchmode", start.call_args.args[0])
        self.assertFalse(self.plugin.exists())
        self.plugin.write_bytes(b"other")
        with self.assertRaisesRegex(ValueError, "existing"):
            self.launch(process)
        self.assertEqual(self.plugin.read_bytes(), b"other")

    def test_timeout_stop_request_and_no_force_kill(self):
        process = Mock()
        process.wait.side_effect = [subprocess.TimeoutExpired("fixture", 30), 0]
        with self.assertRaisesRegex(ValueError, "timed out"):
            self.launch(process)
        self.assertTrue((self.out / "stop").is_file())
        self.assertFalse(self.plugin.exists())
        process.kill.assert_not_called()
        process.terminate.assert_not_called()

    def test_still_running_or_changed_file_retained(self):
        process = Mock()
        process.wait.side_effect = subprocess.TimeoutExpired("fixture", 30)
        process.poll.return_value = None
        with self.assertRaisesRegex(ValueError, "still running"):
            self.launch(process)
        self.assertEqual(self.plugin.read_bytes(), b"fixture")
        self.plugin.unlink()
        process = Mock()
        process.wait.side_effect = lambda **kwargs: self.plugin.write_bytes(b"new")
        with self.assertRaisesRegex(ValueError, "plugin changed"):
            self.launch(process)
        self.assertEqual(self.plugin.read_bytes(), b"new")

    def test_unverified_exit_and_launch_failure(self):
        process = Mock()
        process.wait.return_value = 0
        with self.assertRaisesRegex(ValueError, "without a successful run"):
            self.launch(process)
        self.assertFalse(self.plugin.exists())
        with patch("kks_motion_lab.replay.subprocess.Popen", side_effect=OSError("cannot start")):
            with self.assertRaisesRegex(OSError, "cannot start"):
                _execute(self.game, self.out, self.driver, "token", 30)
        self.assertFalse(self.plugin.exists())
        with self.assertRaisesRegex(ValueError, "needs --game"):
            regress(QC, self.out, take=1)

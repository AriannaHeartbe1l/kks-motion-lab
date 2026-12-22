"""Validate a completed main-game run and compare matching samples in streaming order."""

from collections import Counter, namedtuple
import csv
from itertools import zip_longest
from pathlib import Path
import re

from .plan import digest
from .validation import array, dump, load, number, obj, require, save_new

COLUMNS = ("outfit", "ordinal", "frame", "bound", "unmapped", "ignored", "renderers", "changed",
           "bodyVertices", "bodyVisible", "delta", "hits", "flat", "ik")
Sample = namedtuple("Sample", COLUMNS)


def _read_manifest(folder):
    folder = Path(folder)
    require(not (folder / "failure.txt").exists(), "plugin reported failure, see failure.txt")
    plan = obj(load(folder / "plan.json"), "plan")
    require(plan.get("schema") == "kks-replay-1" and plan.get("mode") == "live",
            "expected a live replay, a prepared plan has no runtime measurements")
    run = obj(load(folder / "run.json"), "run")
    require(run.get("schema") == "kks-run-1", "expected kks-run-1")
    expected = obj(run.get("hashes"), "hashes")
    for name in ("plan.json", "jobs.tsv", "bones.tsv"):
        require(expected.get(name) == digest(folder / name), f"{name} changed after preflight")
    for name in ("game", "driver", "card"):
        require(re.fullmatch("[0-9a-f]{64}", str(expected.get(name))), f"invalid {name} digest")
    token = run.get("token")
    require(isinstance(token, str) and re.fullmatch("[0-9a-f]{32}", token), "invalid run ID")
    receipt = (folder / "receipt.txt").read_text(encoding="utf-8-sig").splitlines()
    require(len(receipt) == 4 and receipt[0] == token and
            (folder / "started.txt").read_text(encoding="utf-8-sig").strip() == token,
            "missing or stale run receipt")
    summary = obj(plan.get("summary"), "plan summary")
    require(int(receipt[1]) == summary.get("expectedRows") and int(receipt[1]) > 0
            and int(receipt[2]) == summary.get("expectedSteps") and int(receipt[2]) >= int(receipt[1]),
            "step or sample count mismatch")
    require(digest(folder / "frames.csv") == receipt[3], "frame report changed after replay")
    return plan, expected


def check_baseline(folder, plan, hashes):
    previous, old = _read_manifest(folder)
    require(previous == plan, "incompatible baseline: use identical library, selection, slots, pair and controller")
    require(all(hashes[k] == old[k] for k in ("game", "driver")),
            "baseline used another main game build or driver")
    return old


def _expected(plan):
    for slot in array(plan.get("outfits"), "outfits"):
        for job in array(plan.get("jobs"), "jobs"):
            obj(job, "job")
            if not job.get("frames"):
                continue
            for frame in plan["frames"] or range(job["frames"]):
                yield slot, job, frame


def _read_rows(folder, plan):
    ik = bool(plan.get("controller") and plan["controller"]["ik"])
    with (Path(folder) / "frames.csv").open(encoding="utf-8-sig", newline="") as stream:
        source = csv.reader(stream, strict=True)
        require(next(source, None) == list(COLUMNS), "unknown frames.csv header")
        observed = 0
        for slot, job, frame in _expected(plan):
            row = next(source, None)
            require(row is not None and len(row) == len(COLUMNS), "missing or malformed runtime sample")
            s = Sample(*map(int, row[:10]), number(float(row[10]), "delta"), *map(int, row[11:]))
            require(s[:3] == (slot, job["ordinal"], frame), "missing, duplicated or reordered runtime frame")
            require(min(s[:11]) >= 0 and s.flat >= 0 and s.bodyVisible in (0, 1)
                    and (not s.bodyVisible or (s.bodyVertices > 0 and s.renderers > 0))
                    and (s.ik in (0, 1) if ik else s.ik == -1), "invalid runtime measurements")
            require((s.hits >= 0 if plan["pair"] else s.hits == -1 and not s.flat),
                    "mesh pair result does not match plan")
            require(s.bound + s.unmapped + s.ignored == job["bindings"] and s.ignored >= job["unknown"],
                    "inconsistent transform coverage")
            observed += 1
            yield job["id"], s
        require(next(source, None) is None and observed == plan["summary"]["expectedRows"],
                "unexpected runtime row count")


def _issues(s):
    if not s.bound:
        yield "no-driven-channels"
    if s.ignored:
        yield "ignored-bindings"
    if s.unmapped:
        yield "unmapped-bones"
    if not s.renderers:
        yield "no-active-renderers"
    if s.changed:
        yield "renderer-state-changed"
    if not s.bodyVertices:
        yield "no-body-mesh"
    if not s.bodyVisible:
        yield "body-renderer-inactive"
    if s.ik == 0:
        yield "ik-inactive"
    if s.flat:
        yield "flat-triangles"
    if s.hits > 0:
        yield "crossings"


def _regressions(s, before, tolerance):
    if s.hits > before.hits:
        yield "more-crossings"
    if s.bound < before.bound or s.unmapped > before.unmapped:
        yield "less-bone-coverage"
    if s.renderers < before.renderers or s.changed > before.changed:
        yield "renderer-loss-or-change"
    if s.bodyVisible < before.bodyVisible or (not s.bodyVertices and before.bodyVertices):
        yield "body-lost"
    if s.ik < before.ik:
        yield "ik-lost"
    if s.flat > before.flat:
        yield "more-flat-triangles"
    if s.delta - before.delta > tolerance:
        yield "pose-delta-increased"


def _analyze(folder, plan, baseline, tolerance, writer):
    issues, regressions = Counter(), Counter()
    rows = affected = worse = improved = 0
    maximum = 0.0
    peak = None
    focus = []
    old_rows = _read_rows(baseline, plan) if baseline else ()
    for current, previous in zip_longest(_read_rows(folder, plan), old_rows):
        require(current is not None and (not baseline or previous is not None), "unmatched baseline row")
        action, s = current
        rows += 1
        maximum = max(maximum, s.delta)
        if s.hits > 0:
            affected += 1
            if peak is None or s.hits > peak["pairs"]:
                peak = {"action": action, "outfit": s.outfit, "frame": s.frame, "pairs": s.hits}
        flags = list(_issues(s))
        new = []
        old_hits = old_delta = ""
        if previous is not None:
            before = previous[1]
            old_hits, old_delta = before.hits, before.delta
            new = list(_regressions(s, before, tolerance))
            worse += bool(new)
            improved += s.hits < before.hits
            if before.bodyVertices != s.bodyVertices:
                flags.append("body-topology-changed")
        issues.update(flags)
        regressions.update(new)
        if flags or new or (old_hits != "" and old_hits != s.hits):
            if writer is not None:
                writer.writerow([s.outfit, action, s.frame, old_hits, s.hits, old_delta, s.delta,
                                 "|".join(flags), "|".join(new)])
            if len(focus) < 10 and (new or not baseline):
                focus.append({"action": action, "outfit": s.outfit, "frame": s.frame,
                              "flags": flags, "regressions": new})
    info = plan["summary"]
    gaps = {"no-driven-channels", "ignored-bindings", "unmapped-bones", "no-active-renderers",
            "flat-triangles", "ik-inactive"}
    incomplete = bool(info["sourceIncomplete"] or info["empty"] or gaps.intersection(issues))
    return {"schema": "kks-runtime-review-1", "status": "measured", "stage": "end-of-frame",
            "playback": "controller" if plan["controller"] else "local-trs",
            "visualReview": "pending", "selection": info, "measuredRows": rows,
            "pair": plan["pair"], "affected": affected if plan["pair"] else None, "peak": peak,
            "maxPoseDelta": maximum, "issuesByFrame": dict(issues), "baseline": bool(baseline),
            "deltaTolerance": tolerance, "regressed": worse if baseline else None,
            "fewerCrossings": improved if baseline and plan["pair"] else None,
            "regressionsByFrame": dict(regressions), "firstFindings": focus, "incomplete": incomplete}


def review(folder, *, baseline=None, tolerance=0.001, output=None):
    """Re-read raw receipts, never reuse a previous run's summary as evidence."""
    require(number(tolerance, "delta tolerance") >= 0, "negative delta tolerance")
    plan, hashes = _read_manifest(folder)
    before = check_baseline(baseline, plan, hashes) if baseline else None
    if output is None:
        return _analyze(folder, plan, baseline, tolerance, None)
    output = Path(output)
    require(not (output / "summary.json").exists(), "summary already exists")
    with (output / "findings.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["outfit", "action", "frame", "previousHits", "hits", "previousDelta",
                         "delta", "flags", "regressions"])
        result = _analyze(folder, plan, baseline, tolerance, writer)
    result["cardSha256"] = hashes["card"]
    if before:
        result["baselineCardSha256"] = before["card"]
    save_new(output / "summary.json", dump(result))
    return result

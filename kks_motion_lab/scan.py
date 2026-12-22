"""Frame-by-frame surface checks and like-for-like revision comparison."""

from .geometry import Tree, intersections
from .validation import array, fps, frame_id, label, obj, require, vector

SIDES = ("body", "garment")
CONTEXT = ("clip", "outfit", "stage", "pair")


def scan(sequence, *, examples=8):
    """Scan two animated surfaces in the same coordinate space."""
    obj(sequence, "mesh sequence")
    require(sequence.get("schema") == "kks-mesh-1", "expected kks-mesh-1")
    require(type(examples) is int and 0 <= examples <= 1000, "invalid example limit")
    context = {key: label(sequence.get(key), key) for key in CONTEXT}
    context["fps"] = fps(sequence.get("fps"))
    faces = obj(sequence.get("faces"), "faces")
    trees = {}
    results = []
    previous = -1
    for row in array(sequence.get("frames"), "frames"):
        number = frame_id(obj(row, "frame").get("frame"), previous)
        previous = number
        skipped = {}
        for name in SIDES:
            vertices = array(row.get(name), f"frame {number} / {name}")
            for i, v in enumerate(vertices):
                vector(v, 3, f"frame {number} / {name} vertex {i}")
            if name not in trees:
                trees[name] = Tree(faces.get(name), vertices, name)
            skipped[name] = trees[name].refit(vertices)
            require(skipped[name] < len(trees[name].faces),
                    f"frame {number}: all {name} faces degenerate")
        hits = 0
        sample = []
        body_hits, cloth_hits = set(), set()
        for a, b in intersections(trees["body"], trees["garment"]):
            hits += 1
            body_hits.add(a)
            cloth_hits.add(b)
            if len(sample) < examples:
                sample.append([a, b])
        results.append({"frame": number, "pairs": hits, "bodyFaces": len(body_hits),
                        "garmentFaces": len(cloth_hits), "examples": sample,
                        "skippedDegenerate": skipped})
    affected = [row for row in results if row["pairs"]]
    peak = max(results, key=lambda r: r["pairs"])
    return {
        "schema": "kks-scan-1", **context,
        "geometry": {name: {"vertices": tree.width, "faces": len(tree.faces)}
                     for name, tree in trees.items()},
        "samples": len(results), "affected": len(affected),
        "firstHit": affected[0]["frame"] if affected else None,
        "peakFrame": peak["frame"] if affected else None, "peakPairs": peak["pairs"],
        "incomplete": any(any(r["skippedDegenerate"].values()) for r in results),
        "frames": results,
    }


def compare(before, after):
    """Report regressions even when the total crossing count decreased."""
    baseline = scan(before)
    candidate = scan(after)
    for key in (*CONTEXT, "fps", "geometry"):
        require(baseline[key] == candidate[key], f"cannot compare: different {key}")
    require(before["faces"] == after["faces"], "cannot compare: different topology")
    require(not baseline["incomplete"] and not candidate["incomplete"],
            "cannot compare: degenerate faces in one or both sequences")
    require([r["frame"] for r in baseline["frames"]] == [r["frame"] for r in candidate["frames"]],
            "cannot compare: different source frames")
    rows = []
    for old, new in zip(baseline["frames"], candidate["frames"], strict=True):
        delta = new["pairs"] - old["pairs"]
        rows.append({"frame": old["frame"], "before": old["pairs"], "pairs": new["pairs"],
                     "delta": delta, "examples": new["examples"]})
    return {
        "schema": "kks-comparison-1", **{k: baseline[k] for k in (*CONTEXT, "fps")},
        "samples": len(rows), "affected": candidate["affected"],
        "peakFrame": candidate["peakFrame"], "peakPairs": candidate["peakPairs"],
        "improved": [r["frame"] for r in rows if r["delta"] < 0],
        "regressed": [r["frame"] for r in rows if r["delta"] > 0],
        "frames": rows,
    }

"""Prepare an immutable replay manifest from selected KCP1 records."""

import gzip
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import zlib

from .pack import check_record, open_pack
from .validation import dump, fps, label, load, number, obj, require

JOB_COLUMNS = ("ordinal", "shard", "offset", "length", "frames", "fps", "begin", "rate",
               "streamed", "dense", "const", "bindings", "unknown", "sha256")


def digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _choose(rows, clips, shards, take, all_clips):
    require(sum(map(bool, (clips, shards, take, all_clips))) == 1,
            "choose clips, shards, a positive take count, or all clips")
    if take is not None:
        require(type(take) is int and take > 0, "take must be positive")
    if clips or shards:
        key = "id" if clips else "shard"
        names = clips or shards
        requested = set(names)
        require(len(requested) == len(names), "duplicate selection")
        require(not requested.difference(r[key] for r in rows), "unknown clip or shard")
        return [(i, r) for i, r in enumerate(rows) if r[key] in requested]
    if all_clips:
        return list(enumerate(rows))
    return [(i, r) for i, r in enumerate(rows) if r["frames"]][:take]


def _selected_records(groups, selection, local, paths):
    # 顺序读取选中分片，不让每个动作都从 gzip 起点重解一次。
    for shard, group in groups.items():
        wanted = [r for r in group if r["id"] in selection]
        if not wanted:
            continue
        with gzip.open(local(f"data/{shard}.bin.gz"), "rb") as stream:
            for row in wanted:
                require(stream.seek(row["off"]) == row["off"], "truncated shard")
                data = stream.read(row["len"])
                meta, _, _curves = check_record(data, row, paths)
                require(row["frames"] <= 2**31 - 1, "excessive frame count")
                start = number(meta.get("db", 0.0), "db")
                rate = fps(meta.get("dr", row["fps"])) if row["frames"] else row["fps"]
                if row["frames"]:
                    require(1 <= rate <= 1000, "live sample rate outside 1 to 1000 Hz")
                yield {"ordinal": selection[row["id"]], "id": row["id"], "shard": shard,
                       "offset": row["off"], "length": row["len"], "frames": row["frames"],
                       "fps": row["fps"], "begin": start, "rate": rate,
                       "streamed": row["streamed"], "dense": row["dense"], "const": row["const"],
                       "bindings": row["bindings"], "unknown": row["unknownBindings"],
                       "sha256": row.get("recordSha256") or hashlib.sha256(data).hexdigest()}
            if len(wanted) == len(group):
                require(not stream.read(1), "extra bytes at end of shard")


def _controller(local, job, controller, ik):
    name, state = (label(v, "controller or state") for v in controller)
    registry = obj(load(local("clips.local.json")), "clip registry")
    mapping = obj(obj(registry.get("clips"), "clips").get(job["id"]), "clip mapping")
    clip = label(mapping.get("clip"), "mapped clip")
    names = mapping.get("controllers")
    require(isinstance(names, list) and name in names, "controller does not reference selected clip")
    sources = obj(load(local("sources.local.json")), "source registry")
    source = obj(sources.get(job["shard"]), "shard origin")
    raw = label(source.get("member", source.get("file")), "bundle").replace("\\", "/")
    parts = raw.split("/")
    require(all(p not in ("", ".", "..") and ":" not in p for p in parts), "invalid bundle path")
    if parts[0].lower() == "abdata":
        parts = parts[1:]
    require(parts and parts[-1].lower().endswith(".unity3d"), "expected a local unity3d bundle")
    return {"asset": "/".join(parts), "name": name, "state": state, "clip": clip, "ik": bool(ik)}


def _write(path, text):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(text)


def prepare(pack, destination, *, clips=None, shards=None, take=None, all_clips=False,
            outfits=(0,), frames=None, pair=None, live=False, controller=None, ik=False):
    """Keep source ordinals stable, even when a subset is requested out of order."""
    pack = Path(pack).resolve(strict=True)
    output = Path(destination).absolute()
    require(output.parent.is_dir() and not output.exists() and not output.is_symlink(),
            "choose a new output directory under an existing parent")
    require(not output.resolve().is_relative_to(pack), "keep reports outside the motion library")
    require(outfits and len(set(outfits)) == len(outfits)
            and all(type(i) is int and 0 <= i <= 6 for i in outfits), "invalid or duplicate outfit")
    if frames is not None:
        require(frames and sorted(set(frames)) == list(frames)
                and all(type(f) is int and 0 <= f < 2**31 for f in frames),
                "expected increasing original frame IDs")
    if pair is not None:
        require(len(pair) == 2 and all(label(p, "renderer") for p in pair)
                and pair[0] != pair[1], "expected two distinct renderer selectors")

    rows, groups, skeleton, paths, local = open_pack(pack)
    source_status = pack / "extraction.json"
    status = load(local("extraction.json")) if source_status.exists() else {}
    index_digest = digest(local("index.json"))
    require(not ik or controller, "--ik requires --controller")
    if controller:
        require(len(controller) == 2 and clips and len(clips) == 1,
                "controller replay needs exactly one clip ID")
    chosen = _choose(rows, clips, shards, take, all_clips)
    require(chosen, "empty selection")
    if frames:
        for _, row in chosen:
            if row["frames"]:
                require(frames[-1] < row["frames"], f"requested frame absent from {row['id']}")
    bones = skeleton["bones"]
    if live:
        require(bones[0]["path"] == "cf_j_root",
                "live replay requires a KKS cf_j_root skeleton. Use --prepare-only for synthetic rigs")
    selection = {row["id"]: i for i, row in chosen}
    jobs = list(_selected_records(groups, selection, local, paths))
    nonempty = [j for j in jobs if j["frames"]]
    require(nonempty, "all selected actions have zero frames")
    count = sum(j["frames"] for j in jobs)
    measured = len(frames) * len(nonempty) if frames else count
    summary = {"clips": len(jobs), "playable": len(nonempty), "empty": len(jobs) - len(nonempty),
               "clipsWithUnknownBindings": sum(j["unknown"] > 0 for j in nonempty),
               "sourceFrames": count, "expectedRows": measured * len(outfits),
               "expectedSteps": count * len(outfits), "sourceIncomplete": bool(status.get("incomplete"))}
    plan = {"schema": "kks-replay-1", "mode": "live" if live else "plan",
            "controller": _controller(local, nonempty[0], controller, ik) if controller else None,
            "indexSha256": index_digest, "skeletonSha256": digest(local("skeleton.json")),
            "outfits": list(outfits), "frames": None if frames is None else list(frames),
            "pair": list(pair) if pair else None, "summary": summary, "jobs": jobs}
    with TemporaryDirectory(dir=output.parent) as tmp:
        folder = Path(tmp) / "report"
        folder.mkdir()
        _write(folder / "plan.json", dump(plan))
        _write(folder / "jobs.tsv", "\t".join(JOB_COLUMNS) + "\n" + "".join(
            "\t".join(str(job[k]) for k in JOB_COLUMNS) + "\n" for job in nonempty))
        _write(folder / "bones.tsv", "".join(
            f"{b['parent']}\t{b['name']}\t{zlib.crc32(b['path'].encode('utf-8')) & 0xffffffff}\n"
            for b in bones))
        require(not output.exists() and not output.is_symlink(), "output directory appeared")
        folder.rename(output)
    return plan

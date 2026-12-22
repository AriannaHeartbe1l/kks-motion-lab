"""Build dense KCP1 shards and sample streamed, dense and constant local TRS curves."""

from bisect import bisect_right
import gzip
import json
import math
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import zlib

from .pack import MAX_RECORD, check_pack, check_record, open_pack, width_of
from .pose import CHANNELS, bone_paths, validate_channels
from .validation import array, dump, fps, label, number, obj, require

TRANSFORMS = {i: channel[0] for i, channel in enumerate(CHANNELS, 1)}


def _hash(path):
    return zlib.crc32(path.encode("utf-8")) & 0xFFFFFFFF


def _encode(doc, offset):
    require(doc.get("schema") == "kk-pose-1" and doc.get("space") == "local"
            and doc.get("stage") == "clip", "expected local kk-pose-1 clip")
    key = label(doc.get("actionId"), "actionId")
    rate = fps(doc.get("fps"))
    rows = array(doc.get("frames"), "frames")
    paths = bone_paths(doc.get("bones"))
    loop = doc.get("loop", False)
    require(type(loop) is bool, "expected Boolean loop")
    width = len(paths) * 10
    require(width * len(rows) * 4 < MAX_RECORD, "clip too large")
    duration = number(doc.get("duration", len(rows) / rate), "duration")
    require(duration >= 0, "duration must be nonnegative")
    meta = {"frames": len(rows), "loop": loop, "fps": rate, "duration": duration,
            "s": 0, "d": width, "dc": 0, "db": 0.0, "dr": rate}
    header = json.dumps(meta, separators=(",", ":"), allow_nan=False).encode()
    buf = bytearray(b"KCP1" + struct.pack("<I", len(header)) + header)
    buf.extend(struct.pack("<I", len(paths) * 3))
    for path in paths:
        for attr in TRANSFORMS:
            buf.extend(struct.pack("<IBBH", _hash(path), attr, 4, 0))
    buf.extend(struct.pack("<II", 0, len(rows) * width))
    for i, row in enumerate(rows):
        obj(row, "frame")
        require(type(row.get("frame")) is int and row["frame"] == i,
                "dense KCP1 needs consecutive frames from zero, cannot renumber sparse input")
        if "time" in row:
            require(math.isclose(number(row["time"], "time"), i / rate,
                                 rel_tol=1e-6, abs_tol=1e-5), f"frame {i}: unexpected time")
        validate_channels(row, len(paths))
        for pos, rot, scale in zip(*(row[k] for k in TRANSFORMS.values()), strict=True):
            buf.extend(struct.pack("<10f", *pos, *rot, *scale))
    buf.extend(struct.pack("<I", 0))
    require(len(buf) <= MAX_RECORD, "record too large")
    entry = {"id": key, "actionId": key, "shard": "local_01", "off": offset,
             "len": len(buf), "fps": rate, "frames": len(rows), "duration": duration,
             "src": "local", "loop": loop, "bindings": len(paths) * 3, "unknownBindings": 0,
             "streamed": 0, "dense": width, "const": 0}
    return buf, entry


def build(clips, destination):
    """Write only a new directory. Never leave a partially built library there."""
    output = Path(destination)
    require(not output.exists() and not output.is_symlink(), "choose a new output directory")
    require(output.parent.is_dir(), "output parent does not exist")
    index = []
    skeleton = None
    offset = 0
    with TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp) / "pack"
        (root / "data").mkdir(parents=True)
        with gzip.GzipFile(filename=str(root / "data/local_01.bin.gz"), mode="wb", mtime=0) as out:
            for doc in clips:
                obj(doc, "input clip")
                record, row = _encode(doc, offset)
                if skeleton is None:
                    skeleton = {"bones": [{k: b[k] for k in ("path", "name", "parent")}
                                          for b in doc["bones"]],
                                "rest": {key: doc["frames"][0][key] for key in TRANSFORMS.values()}}
                require(bone_paths(doc["bones"]) == bone_paths(skeleton["bones"]),
                        "clip skeleton mismatch")
                out.write(record)
                offset += len(record)
                index.append(row)
        require(index, "expected at least one clip")
        (root / "index.json").write_text(dump(index), encoding="utf-8")
        (root / "skeleton.json").write_text(dump(skeleton), encoding="utf-8")
        stats = check_pack(root, deep=True)
        require(not output.exists() and not output.is_symlink(), "output was created during build")
        root.rename(output)
    return stats


def _stream_keys(data, width):
    keys = [[] for _ in range(width)]
    pos = 0
    while pos < len(data):
        require(pos + 8 <= len(data), "incomplete streamed header")
        t, count = struct.unpack_from("<fi", data, pos)
        pos += 8
        require(not math.isnan(t) and 0 <= count <= (len(data) - pos) // 20,
                "invalid streamed header")
        for _ in range(count):
            i, a, b, c, d = struct.unpack_from("<i4f", data, pos)
            pos += 20
            require(0 <= i < width, "streamed channel out of bounds")
            require(not keys[i] or t >= keys[i][-1][0], "unordered streamed curve")
            keys[i].append((t, a, b, c, d))
        if t == math.inf:
            require(pos == len(data), "data after final streamed marker")
    return keys


def _evaluate(keys, t):
    j = bisect_right(keys, t, key=lambda key: key[0]) - 1
    if j < 0:
        return 0.0
    start, a, b, c, value = keys[j]
    if start <= -1e30 or j + 1 == len(keys) or not all(map(math.isfinite, (a, b, c))):
        return value
    dt = t - start
    return ((a * dt + b) * dt + c) * dt + value


def sample(root, clip_id, selected=None):
    """Decode selected original frame IDs. Match full paths via the library's CRC32 keys."""
    rows, _, skeleton, path_ids, local = open_pack(root)
    entry = next((r for r in rows if r["id"] == clip_id), None)
    require(entry is not None, "unknown clip ID")
    with gzip.open(local("data/" + entry["shard"] + ".bin.gz"), "rb") as stream:
        stream.seek(entry["off"])
        meta, bindings, curves = check_record(stream.read(entry["len"]), entry, path_ids)
    total = meta["frames"]
    require(total > 0, "clip has no frames")
    frames = range(total) if selected is None else selected
    require(len(frames) and all(type(k) is int and 0 <= k < total for k in frames)
            and all(i < j for i, j in zip(frames, frames[1:])),
            "expected increasing original frame numbers within range")
    bones = skeleton["bones"]
    require(len(frames) * len(bones) <= 2_000_000, "select fewer frames for this skeleton")
    mapping = {_hash(b["path"]): i for i, b in enumerate(bones)}
    offset = 0
    bound = {}
    ignored = 0
    for path, attr, kind, _ in struct.iter_unpack("<IBBH", bindings):
        width = width_of(attr, kind)
        if path in mapping and kind == 4 and attr in TRANSFORMS:
            target = (mapping[path], TRANSFORMS[attr])
            require(target not in bound, "duplicate transform binding")
            bound[target] = range(offset, offset + width)
        else:
            ignored += 1
        offset += width

    start = number(meta.get("db", 0), "begin time")
    rate = fps(meta.get("dr", meta["fps"]))
    keys = _stream_keys(curves[0], meta["s"])
    require(all(keys), "missing streamed channel")
    dense, constant = curves[1:]

    def value(component, k, t):
        if component < meta["s"]:
            return _evaluate(keys[component], t)
        i = component - meta["s"]
        if i < meta["d"]:
            return struct.unpack_from("<f", dense, 4 * (k * meta["d"] + i))[0]
        return struct.unpack_from("<f", constant, 4 * (i - meta["d"]))[0]

    result = []
    for k in frames:
        t = start + k / rate
        row = {"frame": k, "time": t}
        for key in TRANSFORMS.values():
            row[key] = [v[:] for v in skeleton["rest"][key]]
        for (index, key), indices in bound.items():
            row[key][index] = [value(i, k, t) for i in indices]
        validate_channels(row, len(bones))
        result.append(row)
    return {"schema": "kk-pose-1", "space": "local", "stage": "clip", "actionId": clip_id,
            "fps": meta["fps"], "loop": meta["loop"], "bones": bones, "frames": result,
            "duration": number(meta.get("duration", total / rate), "duration"),
            "notes": {"unknownBindings": entry["unknownBindings"], "ignoredBindings": ignored,
                      "unboundChannels": "reference pose", "ikEnabled": None}}

"""Read-only KCP1 directory checks for an existing, locally held motion library."""

import gzip
import hashlib
import json
import re
import struct
import zlib
from collections import defaultdict
from pathlib import Path

from .pose import bone_paths, validate_channels
from .validation import array, fps, label, load, obj, require

MAX_RECORD = 256 * 1024 * 1024


def _index(rows):
    groups = defaultdict(list)
    seen = set()
    for row in array(rows, "index"):
        obj(row, "index row")
        key = label(row.get("id"), "clip id")
        name = label(row.get("shard"), "shard")
        require(re.fullmatch(r"[a-zA-Z0-9_-]+", name) is not None, "invalid shard name")
        require(row.get("actionId") == key and key not in seen, "duplicate or mismatched clip ID")
        seen.add(key)
        fps(row.get("fps"))
        require(type(row.get("loop")) is bool, "invalid loop flag")
        for part in ("off", "len", "frames", "bindings", "unknownBindings", "streamed", "dense", "const"):
            require(type(row.get(part)) is int and row[part] >= 0, f"{key}: invalid {part}")
        require(row["unknownBindings"] <= row["bindings"], "too many unknown bindings")
        require(24 <= row["len"] <= MAX_RECORD, "record length out of range")
        groups[name].append(row)
    require(len({s.casefold() for s in groups}) == len(groups), "ambiguous shard names")
    for name, group in groups.items():
        group.sort(key=lambda r: r["off"])
        end = 0
        for row in group:
            require(row["off"] == end, f"{name}: gap or overlap at offset {end}")
            end += row["len"]
    return groups


def width_of(attr, kind):
    return {1: 3, 2: 4, 3: 3, 4: 3}.get(attr, 1) if kind == 4 else 1


def check_record(blob, row, path_ids):
    """Validate one decompressed record, without sampling or exporting its curves."""
    require(len(blob) == row["len"] and blob[:4] == b"KCP1", "bad KCP1 length or magic")
    if "recordSha256" in row:
        require(hashlib.sha256(blob).hexdigest() == row["recordSha256"], "motion record digest mismatch")
    pos = 4

    def read(n):
        nonlocal pos
        require(n <= len(blob) - pos, "truncated KCP1 record")
        pos += n
        return memoryview(blob)[pos - n:pos]

    def integer():
        return struct.unpack("<I", read(4))[0]

    meta = obj(json.loads(read(integer()).tobytes().decode("utf-8")), "KCP1 metadata")
    for field, key in (("frames", "frames"), ("fps", "fps"), ("loop", "loop"),
                       ("s", "streamed"), ("d", "dense"), ("dc", "const")):
        value = meta.get(field)
        if field == "fps":
            fps(value)
        else:
            require(type(value) is type(row[key]), f"invalid metadata type for {field}")
        require(value == row[key], f"KCP1 metadata mismatch for {field}")

    count = integer()
    require(count == row["bindings"], "wrong number of bindings")
    width = missing = 0
    bindings = read(count * 8)
    for path, attr, kind, _ in struct.iter_unpack("<IBBH", bindings):
        missing += int(path not in path_ids)
        width += width_of(attr, kind)
    require(missing == row["unknownBindings"], "unknown binding count mismatch")
    require(width == meta["s"] + meta["d"] + meta["dc"], "curve width mismatch")
    curves = []
    for expected in (None, meta["d"] * meta["frames"], meta["dc"]):
        count = integer()
        require(expected is None or count == expected, "curve length mismatch")
        curves.append(read(count * 4))
    require(pos == len(blob), "trailing KCP1 data")
    return meta, bindings, curves


def open_pack(root):
    folder = Path(root).resolve(strict=True)

    def local(name):
        path = folder / name
        require(not path.is_symlink() and path.resolve(strict=True).is_relative_to(folder)
                and path.is_file(), "expected a regular file inside the library")
        return path

    if (folder / "extraction.json").exists():
        info = obj(load(local("extraction.json")), "extraction metadata")
        for field, file in (("indexSha256", "index.json"), ("skeletonSha256", "skeleton.json")):
            if field in info:
                with local(file).open("rb") as stream:
                    require(hashlib.file_digest(stream, "sha256").hexdigest() == info[field],
                            f"source extraction report does not match {file}")
    rows = load(local("index.json"))
    groups = _index(rows)
    skeleton = obj(load(local("skeleton.json")), "skeleton")
    paths = bone_paths(skeleton.get("bones"))
    validate_channels(obj(skeleton.get("rest"), "rest"), len(paths))
    path_ids = {zlib.crc32(p.encode("utf-8")) & 0xFFFFFFFF for p in paths}
    require(len(paths) == len(path_ids), "ambiguous path identifiers")
    return rows, groups, skeleton, path_ids, local


def check_pack(root, *, deep=False):
    rows, groups, skeleton, path_ids, local = open_pack(root)
    if deep:
        for name, records in groups.items():
            with gzip.open(local(f"data/{name}.bin.gz"), "rb") as stream:
                for row in records:
                    try:
                        check_record(stream.read(row["len"]), row, path_ids)
                    except ValueError as exc:
                        raise ValueError(f"{row['id']}: {exc}") from exc
                require(not stream.read(1), f"{name}: extra data after final record")
    return {"schema": "kks-pack-check-1", "deep": deep, "clips": len(rows),
            "frames": sum(r["frames"] for r in rows), "shards": len(groups),
            "bones": len(skeleton["bones"]), "emptyClips": sum(r["frames"] == 0 for r in rows),
            "clipsWithUnknownBindings": sum(r["unknownBindings"] > 0 for r in rows)}

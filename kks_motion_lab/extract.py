"""Read local KKS v1 animation sources into the KCP1 format without launching Unity."""

from __future__ import annotations

from array import array
from collections import Counter
from dataclasses import dataclass
import gc
import gzip
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile
import zlib

from .pack import MAX_RECORD, check_pack, check_record, width_of
from .pose import bone_paths, validate_channels
from .validation import dump, fps, number, require

SKELETON_FILE = "abdata/chara/oo_base.unity3d"
NATIVE_ROOT = "abdata/h/anim/female"
MAX_MEMBER = 2 * 1024**3


@dataclass(frozen=True)
class Bundle:
    shard: str
    file: Path
    member: str | None = None

    def local_source(self, root):
        result = {"file": self.file.relative_to(root).as_posix()}
        if self.member is not None:
            result["member"] = self.member
        return result


def _members(file):
    with ZipFile(file) as archive:
        names = []
        for item in archive.infolist():
            path = "/" + item.filename.lower().replace("\\", "/")
            if path.endswith(".unity3d") and "/female/" in path and "anim" in path:
                require(0 < item.file_size <= MAX_MEMBER, "invalid animation member length")
                require(not item.flag_bits & 1, "encrypted member not supported")
                names.append(item.filename)
        require(len(set(names)) == len(names), "duplicate animation member")
        return sorted(names)


def discover(root, native_only=False):
    root = Path(root).resolve(strict=True)
    require((root / SKELETON_FILE).is_file() and (root / SKELETON_FILE).resolve().is_relative_to(root), f"missing {SKELETON_FILE}")
    folder = root / NATIVE_ROOT
    require(folder.is_dir(), f"missing {NATIVE_ROOT}")
    bundles, errors = [], []
    used = set()
    for path in sorted(folder.rglob("*")):
        if path.suffix.lower() != ".unity3d" or not path.is_file():
            continue
        require(path.resolve().is_relative_to(root), "source outside game folder")
        # 平铺目录沿用 v1 编号，嵌套目录用相对路径，遇到冲突时明确报错。
        key = path.relative_to(folder).with_suffix("").as_posix()
        shard = "nat_" + re.sub(r"[^a-zA-Z0-9_-]", "_", key)
        require(shard.casefold() not in used, "native shard name collision")
        used.add(shard.casefold())
        bundles.append(Bundle(shard, path))
    require(bundles, "no native animation bundles found")
    native_count = len(bundles)
    mods = root / "mods"
    mod_count = 0
    if not native_only and mods.is_dir():
        # Windows 下与旧工具一样，先按相对路径排序，再分配包号。
        files = [p for p in mods.rglob("*") if p.is_file() and p.suffix.lower() == ".zipmod"]
        for file in sorted(files, key=lambda p: str(p.relative_to(mods)).replace("/", "\\")):
            try:
                require(file.resolve().is_relative_to(root), "mod outside game folder")
                names = _members(file)
            except (BadZipFile, OSError, ValueError, NotImplementedError) as exc:
                errors.append({"file": file.relative_to(root).as_posix(), "reason": str(exc)})
                continue
            if names:
                mod_count += 1
                bundles.extend(Bundle(f"mod_{mod_count:02d}_{i:02d}", file, name)
                               for i, name in enumerate(names, 1))
    return bundles, errors, {"nativeBundles": native_count, "modBundles": len(bundles) - native_count,
                             "modPacks": mod_count, "nativeOnly": native_only}


def inventory(root, *, native_only=False):
    _, errors, counts = discover(root, native_only)
    return {"schema": "kks-inventory-1", **counts, "unreadableArchives": len(errors), "errors": errors,
            "incomplete": bool(errors), "scope": "source listing only"}


def _xyz(v):
    return [v.x, v.y, v.z]


def read_skeleton(environment):
    transforms = {}
    objects = {}
    for item in environment.objects:
        if item.type.name == "Transform":
            transforms[item.path_id] = item.read()
        elif item.type.name == "GameObject":
            objects[item.path_id] = item.read().m_Name

    def name(pid):
        return objects.get(transforms[pid].m_GameObject.m_PathID)

    def children(pid):
        return [c.m_PathID for c in transforms[pid].m_Children]

    roots = [pid for pid, t in transforms.items() if not (t.m_Father and t.m_Father.m_PathID)
             and name(pid) == "p_cf_body_bone"]
    require(len(roots) == 1, "expected one p_cf_body_bone")
    joints = [p for p in children(roots[0]) if name(p) == "cf_j_root"]
    require(len(joints) == 1, "expected one cf_j_root")
    bones, seen = [], set()
    rest = {"localPosition": [], "localRotation": [], "localScale": []}
    pending = [(joints[0], -1)]
    while pending:
        pid, parent = pending.pop()
        require(pid not in seen, "cycle or repeated skeleton node")
        seen.add(pid)
        t = transforms[pid]
        label = name(pid)
        require(isinstance(label, str) and bool(label), "unnamed bone")
        path = bones[parent]["path"] + "/" + label if parent >= 0 else label
        i = len(bones)
        bones.append({"name": label, "parent": parent, "path": path})
        rest["localPosition"].append(_xyz(t.m_LocalPosition))
        rest["localRotation"].append([*_xyz(t.m_LocalRotation), t.m_LocalRotation.w])
        rest["localScale"].append(_xyz(t.m_LocalScale))
        for child in sorted(children(pid), key=lambda p: name(p) or "", reverse=True):
            pending.append((child, i))
    bone_paths(bones)
    validate_channels(rest, len(bones))
    return {"bones": bones, "rest": rest}


def _array_bytes(code, values):
    data = array(code, values)
    require(data.itemsize == 4, "32-bit storage required")
    if sys.byteorder != "little":
        data.byteswap()
    return struct.pack("<I", len(data)) + data.tobytes()


def encode_clip(clip, bundle, serial, offset, path_ids):
    """Preserve the streamed, dense and constant columns in their original order."""
    require(not clip.m_Legacy, "legacy curve layout")
    muscle = clip.m_MuscleClip
    raw = muscle.m_Clip.data
    stream, dense, const = raw.m_StreamedClip, raw.m_DenseClip, raw.m_ConstantClip
    s, d, dc = int(stream.curveCount or 0), int(dense.m_CurveCount), len(const.data)
    frames = int(dense.m_FrameCount)
    require(min(s, d, frames) >= 0 and frames <= 2**31 - 1, "invalid curve counts")
    require(len(dense.m_SampleArray) == d * frames, "dense sample count mismatch")
    words = stream.data if stream.data is not None else ()
    require(not s or len(words), "empty streamed data")
    dense_rate = number(float(dense.m_SampleRate), "dense rate")
    require(not frames or dense_rate > 0, "invalid dense sample rate")
    # 极少数空记录不声明采样率，沿用 v1 的 30 Hz 占位，帧数仍为 0。
    rate = fps(float(clip.m_SampleRate or dense_rate or 30.0))
    duration = number(float(muscle.m_StopTime - muscle.m_StartTime), "duration")
    require(duration >= 0, "negative duration")
    meta = dict(frames=frames, fps=rate, loop=bool(muscle.m_LoopTime), duration=duration,
                s=s, d=d, dc=dc, db=number(float(dense.m_BeginTime), "begin"), dr=dense_rate)
    bindings = clip.m_ClipBindingConstant.genericBindings
    table = bytearray()
    unknown = width = 0
    for binding in bindings:
        path = int(binding.path) & 0xFFFFFFFF
        attr, kind = int(binding.attribute), int(binding.typeID)
        unknown += int(path not in path_ids)
        width += width_of(attr, kind)
        # KCP1 的属性和类型字段各占一字节，非 TRS 的宽属性仍占一个曲线槽。
        require(width_of(attr & 255, kind & 255) == width_of(attr, kind)
                and not (kind != 4 and kind & 255 == 4), "ambiguous KCP1 binding")
        table.extend(struct.pack("<IBBH", path, attr & 255, kind & 255, 0))
    require(width == s + d + dc, "curve width mismatch")
    header = json.dumps(meta, allow_nan=False, separators=(",", ":")).encode()
    buf = bytearray(b"KCP1" + struct.pack("<I", len(header)) + header)
    buf += struct.pack("<I", len(bindings)) + table
    buf += _array_bytes("I", (int(x) & 0xFFFFFFFF for x in words))
    buf += _array_bytes("f", dense.m_SampleArray)
    buf += _array_bytes("f", const.data)
    require(len(buf) <= MAX_RECORD, "record exceeds KCP1 size limit")
    key = f"{bundle.shard}_{serial:05d}"
    row = dict(id=key, actionId=key, shard=bundle.shard, off=offset, len=len(buf),
               src="mod" if bundle.member is not None else "native", frames=frames,
               fps=rate, loop=meta["loop"], duration=duration, bindings=len(bindings),
               unknownBindings=unknown, streamed=s, dense=d, const=dc)
    check_record(buf, row, path_ids)
    return row, buf


def _unity_loader():
    try:
        import UnityPy
    except ImportError as exc:
        raise ValueError("extract requires UnityPy. Install the optional extra with "
                         "python -m pip install '.[extract]'") from exc
    return UnityPy.load


def _source(bundle, loader):
    if bundle.member is None:
        return loader(str(bundle.file))
    # 直接从压缩包读取，并不把包里的路径写到磁盘上。
    with ZipFile(bundle.file) as archive:
        return loader(archive.read(bundle.member))


def _read_bundle(env, bundle, paths, target, errors, mapping, controller_issues):
    controllers = {}
    for item in env.objects:
        if item.type.name != "AnimatorController":
            continue
        try:
            controller = item.read()
            for ref in controller.m_AnimationClips or ():
                if not ref.m_FileID:
                    controllers.setdefault(ref.m_PathID, set()).add(controller.m_Name)
        except Exception as exc:
            controller_issues.append({"shard": bundle.shard, "pathID": item.path_id,
                                      "reason": str(exc)})
    clips = sorted((item for item in env.objects if item.type.name == "AnimationClip"),
                   key=lambda x: x.path_id)
    require(clips, "no AnimationClip objects")
    rows, offset = [], 0
    with gzip.GzipFile(filename=str(target), mode="xb", compresslevel=6, mtime=0) as output:
        for item in clips:
            try:
                clip = item.read()
                row, data = encode_clip(clip, bundle, len(rows) + 1, offset, paths)
            except Exception as exc:
                # 单条损坏时给出可回查位置，整库状态会标为不完整。
                errors.append({"shard": bundle.shard, "pathID": item.path_id,
                               "reason": f"{type(exc).__name__}: {exc}"})
                continue
            output.write(data)
            row["sourcePathId"] = str(item.path_id)
            row["recordSha256"] = hashlib.sha256(data).hexdigest()
            mapping[row["id"]] = {"clip": getattr(clip, "m_Name", ""),
                                  "controllers": sorted(controllers.get(item.path_id, ()))}
            rows.append(row)
            offset += len(data)
    return rows


def _sha(path):
    with path.open("rb") as fp:
        return hashlib.file_digest(fp, "sha256").hexdigest()


def extract(root, destination, *, native_only=False, loader=None, progress=None):
    """Build in a new directory. A partial run keeps its local error inventory."""
    root = Path(root).resolve(strict=True)
    output = Path(destination).absolute()
    require(output.parent.is_dir() and not output.exists() and not output.is_symlink(),
            "choose a new directory under an existing parent")
    require(not output.resolve().is_relative_to(root), "choose an output outside the game")
    bundles, errors, counts = discover(root, native_only)
    loader = loader or _unity_loader()
    try:
        skeleton = read_skeleton(loader(str(root / SKELETON_FILE)))
    except Exception as exc:
        raise ValueError(f"cannot read reference skeleton: {exc}") from exc
    paths = {zlib.crc32(p.encode("utf-8")) & 0xFFFFFFFF for p in bone_paths(skeleton["bones"])}
    require(len(paths) == len(skeleton["bones"]), "ambiguous skeleton identifiers")
    rows, origins, mapping, controller_issues = [], {}, {}, []
    with TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp) / "library"
        (work / "data").mkdir(parents=True)
        for count, bundle in enumerate(bundles, 1):
            origins[bundle.shard] = bundle.local_source(root)
            target = work / "data" / (bundle.shard + ".bin.gz")
            try:
                env = _source(bundle, loader)
            except Exception as exc:
                errors.append({"shard": bundle.shard, "reason": f"{type(exc).__name__}: {exc}"})
            else:
                try:
                    group = _read_bundle(env, bundle, paths, target, errors, mapping, controller_issues)
                except (ValueError, AttributeError, TypeError, KeyError, IndexError) as exc:
                    errors.append({"shard": bundle.shard, "reason": str(exc)})
                    group = []
                finally:
                    del env
                if not group:
                    target.unlink(missing_ok=True)
                rows.extend(group)
            if count % 4 == 0:
                gc.collect()
            if progress:
                progress(count, len(bundles), len(rows), len(errors))

        def store(name, data):
            (work / name).write_text(dump(data), encoding="utf-8", newline="\n")

        store("skeleton.json", skeleton)
        store("index.json", rows)
        store("sources.local.json", origins)
        store("clips.local.json", {"clips": mapping, "controllerIssues": controller_issues})
        store("errors.local.json", errors)
        details = check_pack(work, deep=True) if rows else dict(
            clips=0, frames=0, emptyClips=0, bones=len(paths), shards=0,
            clipsWithUnknownBindings=0, deep=False)
        details.pop("schema", None)
        clips = Counter(r["src"] for r in rows)
        summary = {"schema": "kks-extraction-1", **counts, **details,
                   "nativeClips": clips["native"], "modClips": clips["mod"],
                   "controllerReadIssues": len(controller_issues),
                   "issues": len(errors), "incomplete": bool(errors or not rows),
                   "indexSha256": _sha(work / "index.json"),
                   "skeletonSha256": _sha(work / "skeleton.json")}
        store("extraction.json", summary)
        files = sorted(p for p in work.rglob("*") if p.is_file())
        (work / "SHA256SUMS.txt").write_text(
            "".join(f"{_sha(p)}  {p.relative_to(work).as_posix()}\n" for p in files),
            encoding="utf-8", newline="\n")
        require(not output.exists() and not output.is_symlink(), "output appeared during extraction")
        work.rename(output)
    return summary

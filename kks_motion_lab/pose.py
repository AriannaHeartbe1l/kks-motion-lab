"""Align a runtime transform capture with the local channels of a kk-pose-1 clip."""

from collections import Counter
from math import hypot, isclose

from .validation import array, fps, frame_id, label, number, obj, require, vector

CHANNELS = (("localPosition", 0, 3), ("localRotation", 3, 7), ("localScale", 7, 10))


def bone_paths(bones):
    paths = []
    for i, bone in enumerate(array(bones, "bones")):
        parent = obj(bone, f"bone {i}").get("parent")
        require(type(parent) is int and (parent == -1 if not i else 0 <= parent < i),
                f"bone {i}: expected a root or a preceding parent")
        name = label(bone.get("name"), f"bone {i} name")
        expected = (paths[parent] + "/" if i else "") + name
        require("/" not in name and bone.get("path") == expected,
                f"bone {i}: inconsistent path")
        paths.append(expected)
    require(len(set(paths)) == len(paths), "duplicate reference bone path")
    return paths


def _rotation(values):
    require(abs(hypot(*values) - 1.0) <= 1e-3, "rotation must be a unit quaternion")


def validate_channels(row, width):
    for key, a, b in CHANNELS:
        for v in array(row.get(key), key, width):
            vector(v, b - a, key)
            if key == "localRotation":
                _rotation(v)


def _timing(value, index, rate):
    require(isclose(number(value, "time"), index / rate, rel_tol=1e-6, abs_tol=1e-5),
            f"frame {index}: invalid sample time")


def _difference(v, ref, rotation):
    worst = max(abs(x - y) for x, y in zip(v, ref, strict=True))
    if rotation:
        # 四元数 q 和 -q 表示同一姿态。
        worst = min(worst, max(abs(x + y) for x, y in zip(v, ref, strict=True)))
    return worst


def align(clip, capture):
    """Return a local-space pose document and a component-wise difference summary."""
    obj(clip, "clip")
    obj(capture, "capture")
    require(clip.get("schema") == "kk-pose-1" and clip.get("stage") == "clip"
            and clip.get("space") == "local", "expected a local kk-pose-1 reference clip")
    action = label(clip.get("actionId"), "actionId")
    rate = fps(clip.get("fps"))
    require(capture.get("job") == action and fps(capture.get("fps")) == rate,
            "job or fps mismatch")
    require(type(capture.get("ikData")) is bool, "expected a Boolean ikData flag")
    target = bone_paths(clip.get("bones"))
    paths = array(capture.get("paths"), "capture paths")
    for path in paths:
        label(path, "capture path")
    counts = Counter(paths)
    indices = {path: i for i, path in enumerate(paths)}
    require(all(counts[path] == 1 for path in target), "missing or ambiguous target bone path")
    mapping = [indices[path] for path in target]

    reference = {}
    last = -1
    for row in array(clip.get("frames"), "reference frames"):
        last = frame_id(obj(row, "reference frame").get("frame"), last)
        if "time" in row:
            _timing(row["time"], last, rate)
        validate_channels(row, len(target))
        reference[last] = row

    rows = []
    worst = [0.0] * len(target)
    by_channel = {key: 0.0 for key, _, _ in CHANNELS}
    last = -1
    for sample in array(capture.get("frames"), "captured frames"):
        last = frame_id(obj(sample, "sample").get("f"), last)
        require(last in reference, f"frame {last} missing from reference")
        _timing(sample.get("t"), last, rate)
        require(type(sample.get("n")) is int and sample["n"] == len(paths),
                "capture path count mismatch")
        blocks = array(sample.get("p"), "capture transforms", len(paths))
        for block in blocks:
            vector(block, 10, "capture transform")
        row = {"frame": last, "time": last / rate}
        for key, start, end in CHANNELS:
            values = []
            for i, source in enumerate(mapping):
                value = blocks[source][start:end]
                is_rotation = key == "localRotation"
                if is_rotation:
                    _rotation(value)
                delta = _difference(value, reference[last][key][i], is_rotation)
                worst[i] = max(worst[i], delta)
                by_channel[key] = max(by_channel[key], delta)
                values.append(value)
            row[key] = values
        rows.append(row)

    # 只保留必要的通道与标识，不传播运行环境、文件路径或自定义备注。
    aligned = {"schema": "kk-pose-1", "stage": "postIK", "space": "local",
               "actionId": action, "fps": rate, "frames": rows,
               "bones": [{k: b[k] for k in ("name", "parent", "path")} for b in clip["bones"]],
               "notes": {"motionIKData": capture["ikData"], "ikEnabled": None}}
    for key in ("role", "game", "source", "clip", "modId", "duration", "loop"):
        if key not in clip:
            continue
        value = clip[key]
        if key == "duration":
            require(number(value, key) >= 0, "negative duration")
        elif key == "loop":
            require(type(value) is bool, "invalid loop flag")
        elif value is not None:
            require(isinstance(value, str), f"invalid {key} field")
        aligned[key] = value
    stats = {"schema": "kks-alignment-1", "actionId": action, "samples": len(rows),
             "firstFrame": rows[0]["frame"], "lastFrame": last, "mapped": len(target),
             "ignoredPaths": len(paths) - len(target), "uncaptured": len(reference) - len(rows),
             "changedBones": sum(d > 1e-4 for d in worst), "peakAbsDelta": by_channel,
             "ikData": capture["ikData"], "ikEnabled": None}
    return aligned, stats

"""Small, strict validators shared by the file formats."""

import json
import math
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"duplicate JSON field {key!r}")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"non-finite JSON value {value!r}")


def load(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        return json.load(stream, object_pairs_hook=_unique_object, parse_constant=_reject_constant)


def dump(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, indent=2) + "\n"


def save_new(path, text):
    # 输出路径由用户指定。已有文件一律保留。
    data = text.encode("utf-8")
    with Path(path).open("xb") as stream:
        stream.write(data)


def obj(value, where):
    require(isinstance(value, dict), f"{where}: expected an object")
    return value


def array(value, where, width=None):
    require(isinstance(value, list) and value, f"{where}: expected a nonempty array")
    if width is not None:
        require(len(value) == width, f"{where}: expected {width} values")
    return value


def number(value, where):
    # 限制极端数值，避免几何计算中的乘法溢出。
    require(type(value) in (float, int) and -1e30 <= value <= 1e30 and math.isfinite(value),
            f"{where}: expected a finite number within ±1e30")
    return value


def vector(value, width, where):
    array(value, where, width)
    for item in value:
        number(item, where)
    return value


def label(value, where):
    require(isinstance(value, str) and value.strip() and value.isprintable()
            and len(value) <= 1024, f"{where}: expected a printable label")
    return value


def frame_id(value, previous=-1):
    require(type(value) is int and previous < value <= 2**31 - 1,
            "frame IDs must be nonnegative 32-bit integers in strictly increasing order")
    return value


def fps(value):
    require(1e-6 <= number(value, "fps") <= 1e6, "fps outside supported range")
    return value

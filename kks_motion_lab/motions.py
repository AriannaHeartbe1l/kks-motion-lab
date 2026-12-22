"""Small authored motion tests. No game files, external tools or character data."""

from math import cos, pi, radians, sin

# 测试骨架使用米，右手系，Y 向上，正面朝 +Z。左右从角色自身看。
_RIG = [
    ("root", None, (0, 0, 0)), ("hips", "root", (0, 0.94, 0)),
    ("spine", "hips", (0, 0.16, 0)), ("chest", "spine", (0, 0.22, 0)),
    ("neck", "chest", (0, 0.14, 0)), ("head", "neck", (0, 0.10, 0)),
]
for _side, _sign in (("L", 1), ("R", -1)):
    _RIG.extend([
        ("upperArm." + _side, "chest", (0.18 * _sign, 0.08, 0)),
        ("forearm." + _side, "upperArm." + _side, (0, -0.27, 0)),
        ("hand." + _side, "forearm." + _side, (0, -0.24, 0)),
        ("thigh." + _side, "hips", (0.09 * _sign, 0, 0)),
        ("shin." + _side, "thigh." + _side, (0, -0.44, 0)),
        ("foot." + _side, "shin." + _side, (0, -0.43, 0)),
        ("toe." + _side, "foot." + _side, (0, -0.07, 0.15)),
    ])

ACTIONS = ("breath", "knee_left", "knee_right", "squat", "reach", "twist", "turn_stop", "walk")


def skeleton():
    nodes, indices = [], {}
    for name, parent, _ in _RIG:
        i = indices[parent] if parent is not None else -1
        path = nodes[i]["path"] + "/" + name if i >= 0 else name
        indices[name] = len(nodes)
        nodes.append({"name": name, "path": path, "parent": i})
    return nodes


def _quat(x=0, y=0, z=0):
    # XYZ 欧拉角转成局部 XYZW 四元数。
    a, b, c = (radians(angle) * 0.5 for angle in (x, y, z))
    cx, sx, cy, sy, cz, sz = cos(a), sin(a), cos(b), sin(b), cos(c), sin(c)
    return [sx * cy * cz - cx * sy * sz, cx * sy * cz + sx * cy * sz,
            cx * cy * sz - sx * sy * cz, cx * cy * cz + sx * sy * sz]


def _frame(action, k):
    t = k / 60
    weight = sin(pi * t) ** 2 if 0 < k < 60 else 0.0
    cycle = sin(2 * pi * t) if 0 < k < 60 else 0.0
    rot = {}
    positions = [list(rest) for _, _, rest in _RIG]
    if action == "breath":
        rot["chest"] = _quat(x=-3 * weight)
        positions[3][1] += 0.008 * weight
    if action == "squat":
        angle = 54 * weight
        # 髋部高度随膝盖弯曲下降，补偿大腿和小腿的长度差。
        positions[1][1] -= 0.87 * (1 - cos(radians(angle)))
        positions[1][2] -= 0.01 * sin(radians(angle))
        rot["spine"] = _quat(x=18 * weight)
        rot["neck"] = _quat(x=-12 * weight)
    if action == "twist":
        rot["spine"] = _quat(y=27 * cycle)
        rot["chest"] = _quat(y=18 * cycle)
        rot["neck"] = _quat(y=-14 * cycle)
    if action == "turn_stop":
        # 前 15 帧加速转向，停留，后 15 帧回正。用于复看拖尾与回程。
        u = min(k / 15, (60 - k) / 15, 1.0)
        rot["root"] = _quat(y=82 * u * u * (3 - 2 * u))
    for side, sign in (("L", 1), ("R", -1)):
        if action == ("knee_left" if sign > 0 else "knee_right"):
            rot["thigh." + side] = _quat(x=-84 * weight)
            rot["shin." + side] = _quat(x=98 * weight)
            rot["foot." + side] = _quat(x=-14 * weight)
        elif action == "squat":
            rot["thigh." + side] = _quat(x=-angle)
            rot["shin." + side] = _quat(x=2 * angle)
            rot["foot." + side] = _quat(x=-angle)
            rot["upperArm." + side] = _quat(x=-78 * weight)
        elif action == "reach":
            rot["upperArm." + side] = _quat(z=sign * 155 * weight)
            rot["forearm." + side] = _quat(x=-18 * weight)
            rot["hand." + side] = _quat(y=sign * 40 * weight)
        elif action == "walk":
            swing = cycle * sign
            rot["thigh." + side] = _quat(x=-26 * swing)
            rot["shin." + side] = _quat(x=32 * max(0, swing))
            rot["upperArm." + side] = _quat(x=20 * swing)
    return {"frame": k, "time": k / 30, "localPosition": positions,
            "localRotation": [rot.get(name, [0, 0, 0, 1]) for name, _, _ in _RIG],
            "localScale": [[1, 1, 1] for _ in _RIG]}


def clip(action):
    if action not in ACTIONS:
        raise ValueError("unknown synthetic action")
    return {"schema": "kk-pose-1", "actionId": action, "stage": "clip", "space": "local",
            "fps": 30, "loop": action in ("walk", "breath"), "duration": 2.0,
            "bones": skeleton(), "frames": [_frame(action, i) for i in range(61)]}

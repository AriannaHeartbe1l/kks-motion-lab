"""Refit two triangle trees per frame and count proper surface crossings."""

from dataclasses import dataclass
from math import hypot

from .validation import array, require

RELATIVE_EPSILON = 1e-9


def sub(a, b):
    return a[0] - b[0], a[1] - b[1], a[2] - b[2]


def dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2],
            a[0] * b[1] - a[1] * b[0])


def bounds(points):
    x, y, z = zip(*points)
    return min(x), min(y), min(z), max(x), max(y), max(z)


def merge(a, b):
    return (min(a[0], b[0]), min(a[1], b[1]), min(a[2], b[2]),
            max(a[3], b[3]), max(a[4], b[4]), max(a[5], b[5]))


def overlaps(a, b):
    # 盒子可能在一个轴上完全扁平，边界相等时留给精确测试。
    return (a[0] <= b[3] and a[1] <= b[4] and a[2] <= b[5]
            and b[0] <= a[3] and b[1] <= a[4] and b[2] <= a[5])


@dataclass(slots=True)
class Triangle:
    points: tuple
    box: tuple
    normal: tuple | None
    size: float

    @classmethod
    def make(cls, points):
        a, b, c = points
        ab, ac = sub(b, a), sub(c, a)
        size = max(hypot(*ab), hypot(*ac), hypot(*sub(c, b)))
        normal = cross(ab, ac)
        length = hypot(*normal)
        if length <= RELATIVE_EPSILON * size * size:
            unit = None
        else:
            unit = tuple(component / length for component in normal)
        return cls(points, bounds(points), unit, size)


def _section(points, distances, origin, axis):
    # 将三角形被另一平面截出的线段投影到公共交线方向。
    ends = []
    projected = [dot(sub(p, origin), axis) for p in points]
    for i, d in enumerate(distances):
        j = (i + 1) % 3
        if d == 0:
            ends.append(projected[i])
        elif (d < 0 < distances[j]) or (d > 0 > distances[j]):
            t = d / (d - distances[j])
            ends.append(projected[i] + t * (projected[j] - projected[i]))
    return min(ends), max(ends)


def crosses(a, b):
    """The open interiors must share a nonzero segment in distinct planes."""
    if a.normal is None or b.normal is None or not overlaps(a.box, b.box):
        return False
    tol = RELATIVE_EPSILON * max(a.size, b.size)
    da = [dot(sub(p, b.points[0]), b.normal) for p in a.points]
    if min(da) >= -tol or max(da) <= tol:
        return False
    db = [dot(sub(p, a.points[0]), a.normal) for p in b.points]
    if min(db) >= -tol or max(db) <= tol:
        return False
    direction = cross(a.normal, b.normal)
    magnitude = hypot(*direction)
    if magnitude <= RELATIVE_EPSILON:
        return False
    axis = tuple(v / magnitude for v in direction)
    left = _section(a.points, da, a.points[0], axis)
    right = _section(b.points, db, a.points[0], axis)
    return min(left[1], right[1]) - max(left[0], right[0]) > tol


@dataclass(slots=True)
class Node:
    count: int
    face_ids: tuple = ()
    children: tuple = ()
    box: tuple = ()

    @classmethod
    def build(cls, ids, centers):
        if len(ids) <= 4:
            return cls(len(ids), face_ids=tuple(ids))
        box = bounds(centers[i] for i in ids)
        axis = max(range(3), key=lambda k: box[k + 3] - box[k])
        ordered = sorted(ids, key=lambda i: centers[i][axis])
        mid = len(ids) // 2
        return cls(len(ids), children=(cls.build(ordered[:mid], centers),
                                      cls.build(ordered[mid:], centers)))

    def refit(self, triangles):
        if self.children:
            a, b = self.children
            self.box = merge(a.refit(triangles), b.refit(triangles))
        else:
            self.box = triangles[self.face_ids[0]].box
            for i in self.face_ids[1:]:
                self.box = merge(self.box, triangles[i].box)
        return self.box


class Tree:
    """Build once for fixed topology. Update all bounds after deformation."""

    def __init__(self, faces, points, name):
        self.faces = array(faces, f"{name} faces")
        self.width = len(points)
        centers = []
        for i, face in enumerate(self.faces):
            where = f"{name} face {i}"
            array(face, where, 3)
            require(all(type(n) is int and 0 <= n < self.width for n in face)
                    and len(set(face)) == 3, f"{where}: expected 3 distinct vertex indices in range")
            centers.append(tuple(sum(points[n][axis] for n in face) / 3 for axis in range(3)))
        self.root = Node.build(range(len(faces)), centers)

    def refit(self, points):
        require(len(points) == self.width, "vertex count changed between frames")
        self.triangles = [Triangle.make(tuple(points[i] for i in face)) for face in self.faces]
        self.root.refit(self.triangles)
        return sum(t.normal is None for t in self.triangles)


def intersections(left, right):
    """Yield each crossing pair exactly once in original face numbering."""
    pending = [(left.root, right.root)]
    while pending:
        a, b = pending.pop()
        if not overlaps(a.box, b.box):
            continue
        if a.children and (not b.children or a.count >= b.count):
            pending.extend((child, b) for child in a.children)
        elif b.children:
            pending.extend((a, child) for child in b.children)
        else:
            for i in a.face_ids:
                for j in b.face_ids:
                    if crosses(left.triangles[i], right.triangles[j]):
                        yield i, j

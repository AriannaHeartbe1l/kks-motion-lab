"""Compare two embedded character GLBs without importing geometry into a 3D editor."""

from functools import lru_cache
import hashlib
import json
from pathlib import Path
import struct

from .validation import array, label, obj, require

COMPONENT = {5120: 1, 5121: 1, 5122: 2, 5123: 2, 5125: 4, 5126: 4}
WIDTH = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _at(values, i, where):
    require(type(i) is int and 0 <= i < len(values), f"{where}: invalid index")
    return obj(values[i], where)


def _size(value, name, *, minimum=0):
    require(type(value) is int and value >= minimum, f"invalid {name}")
    return value


def _signature(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False,
                                     separators=(",", ":")).encode()).hexdigest()


def _chunks(file):
    data = memoryview(Path(file).read_bytes())
    require(len(data) >= 28, "truncated GLB header")
    magic, version, size, length, kind = struct.unpack_from("<4sIII4s", data)
    require((magic, version, size, kind) == (b"glTF", 2, len(data), b"JSON"),
            "expected GLB 2 with a complete JSON chunk")
    end = 20 + length
    require(end + 8 <= size and not length % 4, "invalid GLB JSON size")
    doc = obj(json.loads(data[20:end].tobytes()), "glTF")
    n, kind = struct.unpack_from("<I4s", data, end)
    require(kind == b"BIN\0" and end + 8 + n == size and not n % 4,
            "expected one embedded BIN chunk")
    buffers = array(doc.get("buffers"), "buffers", 1)
    buf = obj(buffers[0], "buffer")
    used = _size(buf.get("byteLength"), "buffer length", minimum=1)
    require("uri" not in buf and used <= n <= used + 3, "external or incomplete buffer")
    return doc, data[end + 8:end + 8 + used]


def _inventory(file):
    doc, binary = _chunks(file)
    views = array(doc.get("bufferViews"), "bufferViews")
    accessors = array(doc.get("accessors"), "accessors")
    nodes = array(doc.get("nodes"), "nodes")
    meshes = array(doc.get("meshes"), "meshes")
    skins = doc.get("skins", [])
    require(isinstance(skins, list), "invalid skin table")

    def payload(ref, count, width):
        section = _at(views, ref.get("bufferView"), "bufferView")
        require(section.get("buffer") == 0, "external buffer reference")
        start = _size(section.get("byteOffset", 0), "view offset")
        length = _size(section.get("byteLength"), "view length", minimum=1)
        offset = _size(ref.get("byteOffset", 0), "accessor offset")
        step = _size(section.get("byteStride", width), "stride", minimum=width)
        require(start + length <= len(binary) and offset + (count - 1) * step + width <= length,
                "accessor extends beyond its buffer view")
        digest = hashlib.sha256()
        if step == width:
            digest.update(binary[start + offset:start + offset + count * width])
        else:
            for i in range(count):
                pos = start + offset + i * step
                digest.update(binary[pos:pos + width])
        return digest.hexdigest()

    def accessor(i):
        require(type(i) is int, "invalid accessor index")
        return describe(i)

    @lru_cache(maxsize=None)
    def describe(i):
        a = _at(accessors, i, "accessor")
        count = _size(a.get("count"), "accessor count", minimum=1)
        kind, component = a.get("type"), a.get("componentType")
        require(isinstance(kind, str) and kind in WIDTH and type(component) is int
                and component in COMPONENT, "unsupported accessor type")
        width = WIDTH[kind] * COMPONENT[component]
        contents = [kind, component, count, a.get("normalized", False)]
        contents.append(payload(a, count, width) if "bufferView" in a else "zero")
        if "sparse" in a:
            sparse = obj(a["sparse"], "sparse")
            n = _size(sparse.get("count"), "sparse count", minimum=1)
            indices = obj(sparse.get("indices"), "sparse indices")
            code = indices.get("componentType")
            require(n <= count and code in (5121, 5123, 5125), "invalid sparse accessor")
            contents.extend([n, code, payload(indices, n, COMPONENT[code]),
                             payload(obj(sparse.get("values"), "sparse data"), n, width)])
        return _signature(contents)

    parents = {}
    for i, n in enumerate(nodes):
        children = obj(n, "node").get("children", [])
        require(isinstance(children, list), "expected child indices")
        for child in children:
            _at(nodes, child, "child")
            require(child not in parents, "ambiguous node parent")
            parents[child] = i

    def path(i):
        chain = []
        seen = set()
        while i is not None:
            node = _at(nodes, i, "node")
            require(i not in seen, "node cycle")
            seen.add(i)
            local = {k: node[k] for k in ("translation", "rotation", "scale", "matrix") if k in node}
            chain.append((node.get("name", f"#{i}"), local))
            i = parents.get(i)
        return chain[::-1]

    rig = []
    joint_counts = []
    for s in skins:
        joints = array(obj(s, "skin").get("joints"), "skin joints")
        bind = s.get("inverseBindMatrices")
        if bind is not None:
            a = _at(accessors, bind, "bind matrices")
            require(a.get("type") == "MAT4" and a.get("count") == len(joints),
                    "invalid inverse bind matrices")
        rig.append(_signature(([path(j) for j in joints], accessor(bind) if bind is not None else None)))
        joint_counts.append(len(joints))

    parts = {}
    slots = {}
    morphs = {}
    primitives = 0
    for i, node in enumerate(nodes):
        if "mesh" not in node:
            continue
        mesh = _at(meshes, node["mesh"], "mesh")
        name = label(node.get("name", mesh.get("name", f"#{i}")), "mesh node name")
        require(name not in parts, "expected unique mesh node names")
        extras = node.get("extras")
        slot = extras.get("slot") if isinstance(extras, dict) else None
        slots[name] = slot if isinstance(slot, str) and slot else "unassigned"
        skin = node.get("skin")
        if skin is not None:
            _at(skins, skin, "node skin")
        geometry = []
        for p in array(mesh.get("primitives"), "primitives"):
            attr = obj(obj(p, "primitive").get("attributes"), "attributes")
            require("POSITION" in attr, "missing positions")
            if skin is not None:
                require("JOINTS_0" in attr and "WEIGHTS_0" in attr, "missing joint or weight data")
            targets = p.get("targets", [])
            require(isinstance(targets, list), "expected morph targets")
            groups = [{key: accessor(v) for key, v in obj(group, "attribute group").items()}
                      for group in [attr, *targets]]
            geometry.append((p.get("mode", 4), groups,
                             accessor(p["indices"]) if "indices" in p else None))
            morphs[name] = max(morphs.get(name, 0), len(targets))
            primitives += 1
        extra = mesh.get("extras")
        target_names = extra.get("targetNames", []) if isinstance(extra, dict) else []
        parts[name] = _signature((path(i), skin, geometry, target_names, mesh.get("weights"),
                                  node.get("weights"), slots[name]))
    require(parts, "no mesh nodes found")
    info = {"meshNodes": len(parts), "primitives": primitives, "skinJointCounts": joint_counts,
            "morphTargetCounts": {k: v for k, v in morphs.items() if v},
            "slots": sorted(set(slots.values()))}
    return info, parts, slots, rig


def inspect_model(file, candidate=None):
    """Flag changes to node transforms, attributes, indices, skin bindings and morphs."""
    info, parts, slots, rig = _inventory(file)
    report = {"schema": "kks-model-check-1", "baseline": info}
    if candidate is None:
        return report
    newer, other, new_slots, new_rig = _inventory(candidate)
    added = sorted(other.keys() - parts.keys())
    removed = sorted(parts.keys() - other.keys())
    changed = sorted(k for k in parts.keys() & other.keys() if parts[k] != other[k])
    all_keys = added + removed + changed
    report.update(candidate=newer, sameRig=rig == new_rig if rig and new_rig else None,
                  added=added, removed=removed, changed=changed,
                  affectedSlots=sorted({table[k] for table in (slots, new_slots)
                                        for k in all_keys if k in table}))
    return report

"""Export two evaluated Blender meshes to kks-mesh-1. Run with Blender's Python."""

import argparse
import json
from pathlib import Path
import sys

import bpy


def evaluated(obj, depsgraph, baseline):
    instance = obj.evaluated_get(depsgraph)
    mesh = instance.to_mesh()
    try:
        if mesh is None or not mesh.vertices or not mesh.polygons:
            raise ValueError(f"{obj.name}: empty mesh")
        topology = (len(mesh.vertices), tuple(tuple(poly.vertices) for poly in mesh.polygons))
        if baseline is not None and baseline != topology:
            raise ValueError(f"{obj.name}: evaluated topology changed")
        faces = None
        if baseline is None:
            # 只在首帧确定对角线，避免四边形在后续姿势中被重新分割。
            mesh.calc_loop_triangles()
            faces = [list(tri.vertices) for tri in mesh.loop_triangles]
        matrix = instance.matrix_world.copy()
        coords = [list(matrix @ vert.co) for vert in mesh.vertices]
        return topology, faces, coords
    finally:
        instance.to_mesh_clear()


def export(scene, body, garment, start, end, step, clip, outfit, stage, pair):
    if start < 0 or end < start or step < 1:
        raise ValueError("expected 0 <= start <= end and step >= 1")
    if body == garment:
        raise ValueError("select two distinct mesh objects")
    objects = {"body": scene.objects.get(body), "garment": scene.objects.get(garment)}
    for side, obj in objects.items():
        if obj is None or obj.type != "MESH":
            raise ValueError(f"{side}: mesh object missing in current scene")
    doc = {"schema": "kks-mesh-1", "clip": clip, "outfit": outfit, "pair": pair,
           "stage": stage, "fps": scene.render.fps / scene.render.fps_base,
           "faces": {}, "frames": []}
    original, subframe = scene.frame_current, scene.frame_subframe
    reference = {}
    try:
        for k in range(start, end + 1):
            scene.frame_set(k)
            if (k - start) % step:
                continue
            depsgraph = bpy.context.evaluated_depsgraph_get()
            row = {"frame": k}
            for side, obj in objects.items():
                topology, faces, coords = evaluated(obj, depsgraph, reference.get(side))
                if side not in reference:
                    reference[side] = topology
                    doc["faces"][side] = faces
                row[side] = coords
            doc["frames"].append(row)
    finally:
        scene.frame_set(original, subframe=subframe)
    return doc


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("body", "garment", "clip", "outfit", "pair"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--start", type=int, required=True)
    parser.add_argument("--end", type=int, required=True)
    parser.add_argument("--step", type=int, default=1)
    parser.add_argument("--stage", default="blender-evaluated")
    parser.add_argument("--output", required=True, type=Path)
    args = vars(parser.parse_args(argv))
    path = args.pop("output")
    if path.exists():
        raise FileExistsError(path)
    doc = export(bpy.context.scene, **args)
    data = json.dumps(doc, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    with path.open("x", encoding="utf-8") as file:
        file.write(data + "\n")
    print(f"Exported {len(doc['frames'])} samples")


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

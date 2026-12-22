"""Deterministic fixtures consisting only of triangles and two imaginary joints."""


def meshes(revised=False):
    """Twelve disconnected patches in two planes, with a delayed crossing."""
    faces = [[3 * i + j for j in range(3)] for i in range(12)]
    frames = []
    for number, count in zip((0, 7, 15, 28, 41), (0, 0, 0, 1, 0) if revised else (0, 2, 12, 0, 0)):
        body, garment = [], []
        for n in range(12):
            y = n * 10
            body.extend([[-8, y, 0], [8, y, 0], [0, y + 6, 0]])
            z = 0 if n < count else 10
            garment.extend([[0, y + 1, z - 4], [2, y + 3, z + 4], [-2, y + 3, z + 4]])
        frames.append({"frame": number, "body": body, "garment": garment})
    return {"schema": "kks-mesh-1", "clip": "fold", "outfit": "sample",
            "pair": "panel / trim", "stage": "evaluated", "fps": 30,
            "faces": {"body": faces, "garment": [f[:] for f in faces]}, "frames": frames}


def poses():
    bones = [{"name": "root", "parent": -1, "path": "root"},
             {"name": "tip", "parent": 0, "path": "root/tip"}]
    clip = {"schema": "kk-pose-1", "actionId": "fold", "stage": "clip", "space": "local",
            "fps": 30, "bones": bones, "frames": []}
    capture = {"job": "fold", "fps": 30, "ikData": False,
               "paths": ["root/tip", "helper", "root"], "frames": []}
    for k in (0, 7, 15):
        clip["frames"].append({"frame": k, "time": k / 30, "localPosition": [[0, 0, 0], [0, 1, 0]],
                               "localRotation": [[0, 0, 0, 1], [0, 0, 0, 1]],
                               "localScale": [[1, 1, 1], [1, 1, 1]]})
        if k == 7:
            continue
        capture["frames"].append({"f": k, "t": k / 30, "n": 3,
                                  "p": [[0, 1.25 if k else 1, 0, 0, 0, 0, -1, 1, 1, 1],
                                        [0, 0, 0, 0, 0, 0, 1, 1, 1, 1],
                                        [0, 0, 0, 0, 0, 0, 1, 1, 1, 1]]})
    return clip, capture

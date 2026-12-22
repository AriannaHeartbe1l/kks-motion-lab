"""Generate tiny local SerializedFiles from scratch for the optional UnityPy integration test."""

import struct
from zipfile import ZipFile
import zlib

from lz4.block import compress
from UnityPy.helpers.Tpk import get_typetree_node
from UnityPy.helpers.TypeTreeHelper import write_typetree
from UnityPy.helpers.UnityVersion import UnityVersion
from UnityPy.streams import EndianBinaryWriter

from kks_motion_lab.extract import NATIVE_ROOT, SKELETON_FILE

VERSION = "2019.4.9f1"


def _tree(kind):
    return get_typetree_node(kind, UnityVersion.from_str(VERSION))


def _blank(node):
    if node.m_Type == "string":
        return ""
    if node.m_Type == "bool":
        return False
    if node.m_Type == "TypelessData":
        return b""
    if not node.m_Children:
        return 0
    if node.m_Children[0].m_Type == "Array":
        return []
    return {child.m_Name: _blank(child) for child in node.m_Children}


def _serialized(objects):
    # Unity 序列化版本 17，类型树由解析库根据版本号提供。
    types = sorted({kind for _, kind, _ in objects})
    meta = bytearray(VERSION.encode() + b"\0" + struct.pack("<i?i", 19, False, len(types)))
    for kind in types:
        meta.extend(struct.pack("<i?h16s", kind, False, -1, b"\0" * 16))
    meta.extend(struct.pack("<i", len(objects)))
    binary = bytearray()
    for pid, kind, data in objects:
        writer = EndianBinaryWriter(endian="<")
        write_typetree(data, _tree(kind), writer)
        payload = writer.bytes
        meta += bytes(-len(meta) % 4)
        meta += struct.pack("<qIIi", pid, len(binary), len(payload), types.index(kind))
        binary += payload
        binary += bytes(-len(binary) % 8)
    meta += struct.pack("<iiB", 0, 0, 0)
    offset = (20 + len(meta) + 15) // 16 * 16
    header = struct.pack(">IIII4x", len(meta), offset + len(binary), 17, offset)
    return bytes(header + meta + bytes(offset - 20 - len(meta)) + binary)


def _bundle(data):
    # 从零封装单块 UnityFS，分别验证 LZ4 解压和文件内对象解析。
    compressed = compress(data, store_size=False)
    info = bytes(16) + struct.pack(">IIIH", 1, len(data), len(compressed), 2)
    info += struct.pack(">IQQI", 1, 0, len(data), 4) + b"sample.assets\0"
    header = b"UnityFS\0" + struct.pack(">I", 6) + b"5.x.x\0" + VERSION.encode() + b"\0"
    total = len(header) + 20 + len(info) + len(compressed)
    return header + struct.pack(">QIII", total, len(info), len(info), 0x40) + info + compressed


def _skeleton():
    objects = []
    for i, name in enumerate(["p_cf_body_bone", "cf_j_root", "arm"]):
        game = _blank(_tree(1))
        game["m_Name"] = name
        tr = _blank(_tree(4))
        tr["m_GameObject"]["m_PathID"] = i + 1
        tr["m_LocalRotation"]["w"] = 1
        tr["m_LocalScale"] = dict(x=1.0, y=1.0, z=1.0)
        if i < 2:
            tr["m_Children"] = [dict(m_FileID=0, m_PathID=12 + i)]
        if i:
            tr["m_Father"]["m_PathID"] = 10 + i
        objects += [(i + 1, 1, game), (11 + i, 4, tr)]
    return _serialized(objects)


def _clip(name, tip):
    tree = _tree(74)
    clip = _blank(tree)
    clip.update(m_Name=name, m_SampleRate=30.0)
    muscle = clip["m_MuscleClip"]
    muscle.update(m_StopTime=2 / 30, m_LoopTime=False)
    dense = muscle["m_Clip"]["data"]["m_DenseClip"]
    dense.update(m_FrameCount=3, m_CurveCount=3, m_SampleRate=30.0,
                 m_SampleArray=[0, 0, 0, 0, tip, 0, 0, 0, 0])
    binding = dict(path=zlib.crc32(b"cf_j_root/arm"), attribute=1,
                   script=dict(m_FileID=0, m_PathID=0), typeID=4, customType=0, isPPtrCurve=0)
    clip["m_ClipBindingConstant"]["genericBindings"] = [binding]
    return clip


def create(root):
    bone_file = root / SKELETON_FILE
    bone_file.parent.mkdir(parents=True)
    bone_file.write_bytes(_bundle(_skeleton()))
    path = root / NATIVE_ROOT
    path.mkdir(parents=True)
    (path / "01_01.unity3d").write_bytes(_bundle(_serialized(
        [(20, 74, _clip("later", 0.75)), (10, 74, _clip("earlier", 0.25))])))
    (root / "mods").mkdir()
    with ZipFile(root / "mods" / "sample.zipmod", "w") as archive:
        archive.writestr("abdata/h/anim/female/probe.unity3d", _bundle(_serialized(
            [(50, 74, _clip("synthetic", 0.5))])))

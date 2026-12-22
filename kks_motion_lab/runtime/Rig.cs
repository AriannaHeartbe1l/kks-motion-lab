using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace KksMotionLab
{
    internal sealed class Rig
    {
        readonly Transform[] joints;
        readonly Vector3[] positions, scales;
        readonly Quaternion[] rotations;
        internal readonly Dictionary<uint, int> Map = new Dictionary<uint, int>();

        static Transform Child(Transform parent, string name)
        {
            Transform match = null;
            if (parent)
                for (int i = 0; i < parent.childCount; ++i)
                {
                    var child = parent.GetChild(i);
                    if (child.name != name) continue;
                    Job.Check(!match, "Ambiguous bone " + name);
                    match = child;
                }
            return match;
        }

        internal Rig(Transform parent, string file, int slot, TextWriter log)
        {
            string[] lines = File.ReadAllLines(file);
            Job.Check(lines.Length > 0, "Empty skeleton");
            joints = new Transform[lines.Length];
            positions = new Vector3[lines.Length];
            scales = new Vector3[lines.Length];
            rotations = new Quaternion[lines.Length];
            for (int i = 0; i < lines.Length; ++i)
            {
                var row = lines[i].Split('\t');
                Job.Check(row.Length == 3, "Invalid skeleton row");
                int p = int.Parse(row[0], Job.Inv);
                Job.Check(i == 0 ? p == -1 && row[1] == "cf_j_root" : p >= 0 && p < i, "Invalid bone parent");
                Map.Add(uint.Parse(row[2], Job.Inv), i);
                Transform joint = joints[i] = Child(i == 0 ? parent : joints[p], row[1]);
                log.WriteLine("{0}\t{1}\t{2}\t{3}\t{4}", slot, i, p, row[1], joint ? 1 : 0);
                if (!joint) continue;
                positions[i] = joint.localPosition;
                rotations[i] = joint.localRotation;
                scales[i] = joint.localScale;
            }
            log.Flush();
            Job.Check(joints[0], "Missing animBody/cf_j_root");
        }

        internal void Restore()
        {
            for (int i = 0; i < joints.Length; ++i)
            {
                Transform t = joints[i];
                if (!t) continue;
                t.localPosition = positions[i];
                t.localRotation = rotations[i];
                t.localScale = scales[i];
            }
        }

        internal int Missing(Clip clip)
        {
            int count = 0;
            foreach (var channel in clip.Channels)
                if (!joints[channel.Bone]) count++;
            return count;
        }

        internal void Apply(Clip clip)
        {
            var v = clip.Values;
            foreach (var c in clip.Channels)
            {
                Transform t = joints[c.Bone];
                if (!t) continue;
                int k = c.Offset;
                if (c.Attr == 2) t.localRotation = new Quaternion(v[k], v[k+1], v[k+2], v[k+3]);
                else if (c.Attr == 1) t.localPosition = new Vector3(v[k], v[k+1], v[k+2]);
                else t.localScale = new Vector3(v[k], v[k+1], v[k+2]);
            }
        }

        // 帧尾再次读取，记录实际姿态与写入值之间最大的单分量差。
        internal float Delta(Clip clip)
        {
            float worst = 0;
            var v = clip.Values;
            foreach (var c in clip.Channels)
            {
                Transform t = joints[c.Bone];
                if (!t) continue;
                int k = c.Offset;
                float error;
                if (c.Attr == 2)
                {
                    Quaternion q = t.localRotation;
                    float sign = q.x*v[k] + q.y*v[k+1] + q.z*v[k+2] + q.w*v[k+3] < 0 ? -1f : 1f;
                    error = Math.Max(Math.Max(Math.Abs(q.x - sign*v[k]), Math.Abs(q.y - sign*v[k+1])),
                                     Math.Max(Math.Abs(q.z - sign*v[k+2]), Math.Abs(q.w - sign*v[k+3])));
                }
                else
                {
                    Vector3 a = c.Attr == 1 ? t.localPosition : t.localScale;
                    error = Math.Max(Math.Abs(a.x - v[k]), Math.Max(Math.Abs(a.y - v[k+1]), Math.Abs(a.z - v[k+2])));
                }
                worst = Math.Max(worst, error);
            }
            Job.Check(worst <= 1e30f, "Invalid runtime pose");
            return worst;
        }
    }
}

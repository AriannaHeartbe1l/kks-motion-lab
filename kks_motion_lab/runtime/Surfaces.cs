using System;
using System.Collections.Generic;
using System.IO;
using UnityEngine;

namespace KksMotionLab
{
    internal sealed class Surfaces : IDisposable
    {
        readonly ChaControl actor;
        readonly SkinnedMeshRenderer[] items;
        readonly Mesh[] original;
        readonly bool[] enabled;
        readonly SampleMesh first, second;
        internal int Active, Changed, BodyVertices, BodyVisible, Flat;
        internal long Hits = -1;

        static bool ActiveMesh(SkinnedMeshRenderer r)
        {
            return r && r.sharedMesh && r.enabled && !r.forceRenderingOff && r.gameObject.activeInHierarchy;
        }

        string Relative(SkinnedMeshRenderer r)
        {
            var t = r.transform;
            string path = t.name;
            while (t.parent && t.parent != actor.objTop.transform)
            {
                t = t.parent;
                path = t.name + "/" + path;
            }
            return path;
        }

        SkinnedMeshRenderer Select(string name)
        {
            if (name == "@body") return actor.rendBody as SkinnedMeshRenderer;
            SkinnedMeshRenderer match = null;
            foreach (var r in items)
            {
                if (!ActiveMesh(r) || (name != r.name && name != Relative(r))) continue;
                Job.Check(!match, "Ambiguous renderer, use its relative path: " + name);
                match = r;
            }
            Job.Check(match, "No active renderer: " + name);
            return match;
        }

        internal Surfaces(ChaControl actor, int slot, string a, string b, TextWriter inventory)
        {
            this.actor = actor;
            items = actor.objTop.GetComponentsInChildren<SkinnedMeshRenderer>(true);
            original = new Mesh[items.Length];
            enabled = new bool[items.Length];
            for (int i = 0; i < items.Length; ++i)
            {
                var r = items[i];
                original[i] = r.sharedMesh;
                enabled[i] = ActiveMesh(r);
                string path = Relative(r).Replace('\t', ' ').Replace('\n', ' ').Replace('\r', ' ');
                inventory.WriteLine("{0}\t{1}\t{2}\t{3}\t{4}", slot, enabled[i] ? 1 : 0,
                    r == actor.rendBody ? 1 : 0, r.sharedMesh ? r.sharedMesh.vertexCount : 0, path);
            }
            inventory.Flush();
            if (a.Length == 0 && b.Length == 0) return;
            var left = Select(a);
            var right = Select(b);
            Job.Check(ActiveMesh(left) && ActiveMesh(right) && left != right, "Expected two distinct active renderers");
            first = new SampleMesh(left);
            second = new SampleMesh(right);
        }

        internal void Measure()
        {
            Active = Changed = 0;
            for (int i = 0; i < items.Length; ++i)
            {
                var r = items[i];
                bool active = ActiveMesh(r);
                if (active) Active++;
                if (active != enabled[i] || (active && r.sharedMesh != original[i])) Changed++;
            }
            var body = actor.rendBody as SkinnedMeshRenderer;
            BodyVisible = ActiveMesh(body) ? 1 : 0;
            BodyVertices = body && body.sharedMesh ? body.sharedMesh.vertexCount : 0;
            if (first == null) return;
            first.Bake();
            second.Bake();
            Hits = first.Tree.Count(second.Tree);
            Flat = first.Tree.Flat + second.Tree.Flat;
        }

        public void Dispose()
        {
            if (first != null) first.Dispose();
            if (second != null) second.Dispose();
        }

        sealed class SampleMesh : IDisposable
        {
            readonly SkinnedMeshRenderer source;
            readonly Mesh mesh, baked;
            readonly List<Vector3> vertices;
            readonly Point[] points;
            internal CrossingTree Tree;

            internal SampleMesh(SkinnedMeshRenderer source)
            {
                this.source = source;
                mesh = source.sharedMesh;
                vertices = new List<Vector3>(mesh.vertexCount);
                points = new Point[mesh.vertexCount];
                baked = new Mesh();
                baked.MarkDynamic();
            }

            internal void Bake()
            {
                Job.Check(ActiveMesh(source) && source.sharedMesh == mesh, "Selected renderer changed during replay");
                source.BakeMesh(baked);
                baked.GetVertices(vertices);
                Job.Check(vertices.Count == points.Length && vertices.Count > 0, "Missing or changed mesh");
                // 此版 KKS 的 BakeMesh 已应用缩放，此处只叠加旋转和平移。
                var m = Matrix4x4.TRS(source.transform.position, source.transform.rotation, Vector3.one);
                for (int i = 0; i < points.Length; ++i)
                {
                    Vector3 p = m.MultiplyPoint3x4(vertices[i]);
                    Job.Check(p.sqrMagnitude < 1e20f, "Non-finite or excessive mesh coordinates");
                    points[i] = new Point(p.x, p.y, p.z);
                }
                if (Tree == null) Tree = new CrossingTree(points, baked.triangles);
                Tree.Refit(points);
            }

            public void Dispose() { UnityEngine.Object.Destroy(baked); }
        }
    }
}

using System;
using System.Collections.Generic;
using System.IO;

namespace KksMotionLab
{
    // 独立运行插件中的解码和几何代码，逐值与 Python 生成的参考数据比对。
    internal static class RuntimeSmoke
    {
        static void Main(string[] args)
        {
            var map = new Dictionary<uint, int>();
            foreach (string row in File.ReadAllLines(Path.Combine(args[1], "bones.tsv")))
                map.Add(uint.Parse(row.Split('\t')[2]), map.Count);
            int total = 0;
            using (var expected = new BinaryReader(File.OpenRead(args[2])))
            using (var shards = new ShardReader(args[0]))
            {
                foreach (var job in Job.Read(Path.Combine(args[1], "jobs.tsv")))
                {
                    var clip = new Clip(job, shards.Read(job), map);
                    for (int frame = 0; frame < job.Frames; ++frame)
                    {
                        clip.Sample(frame);
                        foreach (float value in clip.Values)
                        {
                            Job.Check(Math.Abs(value - expected.ReadSingle()) < 0.000001f, "Sample mismatch");
                            total++;
                        }
                    }
                }
                Job.Check(expected.BaseStream.Position == expected.BaseStream.Length, "Missing clip");
            }

            using (var meshes = new BinaryReader(File.OpenRead(args[3])))
            {
                int count = meshes.ReadInt32();
                int[] indices = new int[count];
                for (int i = 0; i < count; ++i) indices[i] = i;
                var points = new Point[count];
                var trees = new CrossingTree[2];
                while (meshes.BaseStream.Position < meshes.BaseStream.Length)
                {
                    for (int side = 0; side < 2; ++side)
                    {
                        for (int i = 0; i < count; ++i)
                            points[i] = new Point(meshes.ReadSingle(), meshes.ReadSingle(), meshes.ReadSingle());
                        if (trees[side] == null) trees[side] = new CrossingTree(points, indices);
                        trees[side].Refit(points);
                    }
                    Job.Check(trees[0].Count(trees[1]) == meshes.ReadInt32(), "Crossing mismatch");
                    Job.Check(trees[0].Flat + trees[1].Flat == meshes.ReadInt32(), "Flat count mismatch");
                }
            }
            Console.WriteLine(total);
        }
    }
}

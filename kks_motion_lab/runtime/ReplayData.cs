using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text.RegularExpressions;

namespace KksMotionLab
{
    // 与 plan.py 生成的清单共用字段顺序，帧号和动作序号都从 0 开始。
    internal sealed class Job
    {
        internal const string Header = "ordinal\tshard\toffset\tlength\tframes\tfps\tbegin\trate\tstreamed\tdense\tconst\tbindings\tunknown\tsha256";
        internal static readonly CultureInfo Inv = CultureInfo.InvariantCulture;
        internal readonly int Ordinal, Length, Frames, Streamed, Dense, Constant, Bindings, Unknown;
        internal readonly double Start, Rate;
        internal readonly long Offset;
        internal readonly string Shard, Digest;

        internal static void Check(bool ok, string message)
        {
            if (!ok) throw new InvalidDataException(message);
        }

        internal static int Int(string text) { return int.Parse(text, NumberStyles.None, Inv); }
        internal static string Hex(byte[] bytes) { return BitConverter.ToString(bytes).Replace("-", "").ToLowerInvariant(); }

        internal Job(string line)
        {
            string[] f = line.Split('\t');
            Check(f.Length == 14 && Regex.IsMatch(f[1], @"\A[a-zA-Z0-9_-]+\z"), "Invalid job row");
            Ordinal = Int(f[0]);
            Shard = f[1];
            Offset = long.Parse(f[2], NumberStyles.None, Inv);
            Length = Int(f[3]);
            Frames = Int(f[4]);
            Start = double.Parse(f[6], Inv);
            Rate = double.Parse(f[7], Inv);
            Streamed = Int(f[8]);
            Dense = Int(f[9]);
            Constant = Int(f[10]);
            Bindings = Int(f[11]);
            Unknown = Int(f[12]);
            Digest = f[13];
            Check(Length >= 24 && Length <= 256 * 1024 * 1024 && Frames > 0 &&
                  Rate >= 1 && Rate <= 1000 &&
                  Math.Abs(Start) <= 1e30 && Bindings <= Length / 8 && Unknown <= Bindings &&
                  Streamed <= Length / 20 && (long)Dense * Frames + Constant <= Length / 4,
                  "Invalid job counts or timing");
        }

        internal static IEnumerable<Job> Read(string file)
        {
            using (var input = File.OpenText(file))
            {
                Check(input.ReadLine() == Header, "Unknown jobs format");
                string line;
                while ((line = input.ReadLine()) != null) yield return new Job(line);
            }
        }
    }

    // 逐段前进，分片仅解压一次。每条数据与预检时的指纹一致才交给解码器。
    internal sealed class ShardReader : IDisposable
    {
        readonly string directory;
        readonly byte[] scratch = new byte[65536];
        Stream input;
        string shard;
        long cursor;

        internal ShardReader(string pack) { directory = Path.Combine(pack, "data"); }

        void ReadBytes(byte[] buffer, int length)
        {
            int done = 0;
            while (done < length)
            {
                int n = input.Read(buffer, done, length - done);
                if (n == 0) throw new EndOfStreamException("Truncated motion shard " + shard);
                cursor += n;
                done += n;
            }
        }

        internal byte[] Read(Job job)
        {
            if (job.Shard != shard)
            {
                Dispose();
                shard = job.Shard;
                input = new BufferedStream(new GZipStream(
                    File.OpenRead(Path.Combine(directory, shard + ".bin.gz")), CompressionMode.Decompress), 65536);
                cursor = 0;
            }
            Job.Check(cursor <= job.Offset, "Overlapping records");
            while (cursor < job.Offset) ReadBytes(scratch, (int)Math.Min(scratch.Length, job.Offset - cursor));
            var data = new byte[job.Length];
            ReadBytes(data, data.Length);
            using (var hash = SHA256.Create())
                Job.Check(Job.Hex(hash.ComputeHash(data)) == job.Digest, "Motion changed since preflight");
            return data;
        }

        public void Dispose()
        {
            if (input != null) input.Dispose();
            input = null;
            shard = null;
        }
    }

    internal sealed class Clip
    {
        internal struct Binding
        {
            internal int Bone, Attr, Offset;
        }

        struct Key
        {
            internal float Time, A, B, C, D;
        }

        internal readonly List<Binding> Channels = new List<Binding>();
        internal readonly float[] Values;
        internal readonly int Ignored;
        readonly Job job;
        readonly List<Key>[] keys;
        readonly int[] cursors;
        readonly float[] dense, constant;
        int previous = -1;

        static float[] ReadFloats(BinaryReader r, int count)
        {
            Job.Check(r.ReadInt32() == count, "Invalid sample count");
            var result = new float[count];
            for (int i = 0; i < count; ++i) result[i] = r.ReadSingle();
            return result;
        }

        static List<Key>[] StreamKeys(BinaryReader r, int count)
        {
            var result = new List<Key>[count];
            for (int i = 0; i < count; i++) result[i] = new List<Key>();
            uint words = r.ReadUInt32();
            long end = r.BaseStream.Position + 4L * words;
            Job.Check(end <= r.BaseStream.Length, "Truncated streamed block");
            while (r.BaseStream.Position < end)
            {
                float t = r.ReadSingle();
                int n = r.ReadInt32();
                Job.Check(!float.IsNaN(t) && n >= 0 && r.BaseStream.Position + n * 20L <= end,
                          "Invalid streamed header");
                for (int j = 0; j < n; ++j)
                {
                    int index = r.ReadInt32();
                    Job.Check(index >= 0 && index < count, "Invalid streamed key");
                    var list = result[index];
                    Job.Check(list.Count == 0 || t >= list[list.Count - 1].Time, "Unordered keys");
                    list.Add(new Key { Time = t, A = r.ReadSingle(), B = r.ReadSingle(),
                                       C = r.ReadSingle(), D = r.ReadSingle() });
                }
                Job.Check(!float.IsPositiveInfinity(t) || r.BaseStream.Position == end, "Invalid end key");
            }
            foreach (var list in result) Job.Check(list.Count > 0, "Missing streamed key");
            return result;
        }

        internal Clip(Job job, byte[] data, Dictionary<uint, int> boneMap)
        {
            this.job = job;
            Values = new float[checked(job.Streamed + job.Dense + job.Constant)];
            cursors = new int[job.Streamed];
            using (var r = new BinaryReader(new MemoryStream(data, false)))
            {
                Job.Check(r.ReadUInt32() == 0x3150434B, "Expected KCP1");
                uint json = r.ReadUInt32();
                Job.Check(r.BaseStream.Seek(json, SeekOrigin.Current) <= data.Length, "Invalid metadata");
                Job.Check(r.ReadInt32() == job.Bindings, "Binding count changed");
                int offset = 0, unknown = 0;
                var touched = new HashSet<int>();
                for (int i = 0; i < job.Bindings; i++)
                {
                    uint path = r.ReadUInt32();
                    int attr = r.ReadByte(), kind = r.ReadByte();
                    r.ReadUInt16();
                    int bone;
                    bool known = boneMap.TryGetValue(path, out bone);
                    if (!known) unknown++;
                    if (known && kind == 4 && attr >= 1 && attr <= 3)
                    {
                        Job.Check(touched.Add(checked(4 * bone + attr)), "Duplicate bound transform");
                        Channels.Add(new Binding { Bone = bone, Attr = attr, Offset = offset });
                    }
                    offset += kind == 4 && attr >= 1 && attr <= 4 ? (attr == 2 ? 4 : 3) : 1;
                }
                Job.Check(unknown == job.Unknown && offset == Values.Length, "Binding layout changed");
                Ignored = job.Bindings - Channels.Count;
                keys = StreamKeys(r, job.Streamed);
                dense = ReadFloats(r, checked(job.Dense * job.Frames));
                constant = ReadFloats(r, job.Constant);
                Job.Check(r.BaseStream.Position == data.Length, "Extra clip data");
            }
            Array.Copy(constant, 0, Values, job.Streamed + job.Dense, constant.Length);
        }

        static bool Finite(float v) { return !float.IsNaN(v) && !float.IsInfinity(v); }

        float Evaluate(int i, double time)
        {
            List<Key> list = keys[i];
            int j = cursors[i];
            if (time < list[j].Time) return 0;
            while (j + 1 < list.Count && list[j + 1].Time <= time) j++;
            cursors[i] = j;
            Key k = list[j];
            if (k.Time <= -1e30f || j + 1 == list.Count || !Finite(k.A) || !Finite(k.B) || !Finite(k.C))
                return k.D;
            double t = time - k.Time;
            return (float)(((k.A * t + k.B) * t + k.C) * t + k.D);
        }

        // 对齐 Python sample 的原帧时间，未绑定通道保留当前角色的初始值。
        internal void Sample(int frame)
        {
            Job.Check(frame >= previous && frame >= 0 && frame < job.Frames, "Invalid frame order");
            previous = frame;
            double time = job.Start + frame / job.Rate;
            for (int i = 0; i < keys.Length; ++i) Values[i] = Evaluate(i, time);
            Array.Copy(dense, frame * job.Dense, Values, job.Streamed, job.Dense);
            foreach (var c in Channels)
            {
                int k = c.Offset;
                for (int j = 0; j < (c.Attr == 2 ? 4 : 3); j++)
                    Job.Check(Math.Abs(Values[k + j]) <= 1e30f, "Invalid transform sample");
                if (c.Attr != 2) continue;
                float norm = 0;
                for (int j = 0; j < 4; ++j) norm += Values[k+j] * Values[k+j];
                Job.Check(norm > 0.00000001f && Finite(norm), "Invalid quaternion");
                float factor = (float)(1 / Math.Sqrt(norm));
                for (int j = 0; j < 4; ++j) Values[k+j] *= factor;
            }
        }
    }
}

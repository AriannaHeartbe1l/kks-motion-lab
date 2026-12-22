using System;
using System.Collections.Generic;

namespace KksMotionLab
{
    // 以双精度实现与 geometry.py 相同的双向跨面测试。接触、共面与退化面分开处理。
    internal struct Point
    {
        internal double X, Y, Z;
        internal Point(double x, double y, double z) { X = x; Y = y; Z = z; }

        internal double Axis(int k) { return k == 0 ? X : k == 1 ? Y : Z; }
        internal double Length { get { return Math.Sqrt(Dot(this)); } }
        internal double Dot(Point b) { return X * b.X + Y * b.Y + Z * b.Z; }
        internal Point Cross(Point b) { return new Point(Y*b.Z - Z*b.Y, Z*b.X - X*b.Z, X*b.Y - Y*b.X); }
        public static Point operator +(Point a, Point b) { return new Point(a.X+b.X, a.Y+b.Y, a.Z+b.Z); }
        public static Point operator -(Point a, Point b) { return new Point(a.X-b.X, a.Y-b.Y, a.Z-b.Z); }
        public static Point operator /(Point a, double k) { return new Point(a.X / k, a.Y / k, a.Z / k); }
    }

    internal sealed class CrossingTree
    {
        const double Epsilon = 1e-9;

        struct Bounds
        {
            internal Point Low, High;
            internal void Include(Point p)
            {
                Low.X = Math.Min(Low.X, p.X); High.X = Math.Max(High.X, p.X);
                Low.Y = Math.Min(Low.Y, p.Y); High.Y = Math.Max(High.Y, p.Y);
                Low.Z = Math.Min(Low.Z, p.Z); High.Z = Math.Max(High.Z, p.Z);
            }
            internal bool Overlaps(Bounds b)
            {
                return Low.X <= b.High.X && Low.Y <= b.High.Y && Low.Z <= b.High.Z &&
                       b.Low.X <= High.X && b.Low.Y <= High.Y && b.Low.Z <= High.Z;
            }
        }

        sealed class Face
        {
            internal int A, B, C;
            internal Point Center, Normal, P, Q, R;
            internal Bounds Box;
            internal double Size;
            internal bool Flat;

            internal void Update(Point[] points)
            {
                P = points[A]; Q = points[B]; R = points[C];
                Box.Low = Box.High = P;
                Box.Include(Q); Box.Include(R);
                Point u = Q - P, v = R - P;
                Size = Math.Max(Math.Max(u.Length, v.Length), (Q - R).Length);
                Normal = u.Cross(v);
                double length = Normal.Length;
                Flat = length <= Epsilon * Size * Size;
                if (!Flat) Normal = Normal / length;
            }

            internal bool Section(Face other, Point axis, Point origin, double tol, out double low, out double high)
            {
                double a = other.Normal.Dot(P - other.P);
                double b = other.Normal.Dot(Q - other.P);
                double c = other.Normal.Dot(R - other.P);
                low = double.PositiveInfinity;
                high = double.NegativeInfinity;
                if (Math.Min(a, Math.Min(b, c)) >= -tol || Math.Max(a, Math.Max(b, c)) <= tol)
                    return false;
                double x = axis.Dot(P - origin), y = axis.Dot(Q - origin), z = axis.Dot(R - origin);
                Edge(a, b, x, y, ref low, ref high);
                Edge(b, c, y, z, ref low, ref high);
                Edge(c, a, z, x, ref low, ref high);
                return true;
            }

            static void Edge(double a, double b, double x, double y, ref double low, ref double high)
            {
                if (a != 0 && !((a < 0 && b > 0) || (a > 0 && b < 0))) return;
                double value = a == 0 ? x : x + (y - x) * (a / (a - b));
                low = Math.Min(low, value);
                high = Math.Max(high, value);
            }

            internal bool Crosses(Face other)
            {
                if (Flat || other.Flat || !Box.Overlaps(other.Box)) return false;
                Point direction = Normal.Cross(other.Normal);
                double length = direction.Length;
                if (length <= Epsilon) return false;
                Point axis = direction / length;
                double tol = Epsilon * Math.Max(Size, other.Size);
                double a, b, c, d;
                return Section(other, axis, P, tol, out a, out b) &&
                       other.Section(this, axis, P, tol, out c, out d) &&
                       Math.Min(b, d) - Math.Max(a, c) > tol;
            }
        }

        sealed class Node
        {
            readonly int start, count;
            readonly Face[] faces;
            readonly Node left, right;
            Bounds box;

            internal Node(Face[] faces, int start, int count)
            {
                this.faces = faces;
                this.start = start;
                this.count = count;
                if (count <= 4) return;
                box.Low = box.High = faces[start].Center;
                for (int i = start + 1; i < start + count; ++i) box.Include(faces[i].Center);
                Point size = box.High - box.Low;
                int axis = size.X >= size.Y && size.X >= size.Z ? 0 : size.Y >= size.Z ? 1 : 2;
                Array.Sort(faces, start, count, Comparer<Face>.Create(
                    (a, b) => a.Center.Axis(axis).CompareTo(b.Center.Axis(axis))));
                left = new Node(faces, start, count / 2);
                right = new Node(faces, start + count / 2, count - count / 2);
            }

            internal void Refit()
            {
                if (left == null)
                {
                    box = faces[start].Box;
                    for (int i = start + 1; i < start + count; ++i)
                    {
                        box.Include(faces[i].Box.Low);
                        box.Include(faces[i].Box.High);
                    }
                    return;
                }
                left.Refit(); right.Refit();
                box = left.box;
                box.Include(right.box.Low);
                box.Include(right.box.High);
            }

            internal long Count(Node other)
            {
                if (!box.Overlaps(other.box)) return 0;
                if (left != null && (other.left == null || count >= other.count))
                    return left.Count(other) + right.Count(other);
                if (other.left != null) return Count(other.left) + Count(other.right);
                long hits = 0;
                for (int i = start; i < start + count; ++i)
                    for (int j = other.start; j < other.start + other.count; ++j)
                        if (faces[i].Crosses(other.faces[j])) hits++;
                return hits;
            }
        }

        readonly Face[] faces;
        readonly Node root;
        readonly int vertices;
        internal int Flat { get; private set; }

        internal CrossingTree(Point[] points, int[] indices)
        {
            Job.Check(indices.Length > 0 && indices.Length % 3 == 0, "Empty or invalid mesh");
            vertices = points.Length;
            faces = new Face[indices.Length / 3];
            for (int i = 0; i < faces.Length; ++i)
            {
                int a = indices[i*3], b = indices[i*3+1], c = indices[i*3+2];
                faces[i] = new Face { A = a, B = b, C = c, Center = (points[a] + points[b] + points[c]) / 3 };
            }
            root = new Node(faces, 0, faces.Length);
        }

        internal void Refit(Point[] points)
        {
            Job.Check(vertices == points.Length, "Topology changed");
            Flat = 0;
            foreach (var face in faces)
            {
                face.Update(points);
                if (face.Flat) Flat++;
            }
            root.Refit();
        }

        internal long Count(CrossingTree other) { return root.Count(other.root); }
    }
}

import copy
import itertools
import random
import unittest

from kks_motion_lab.geometry import Triangle, crosses, Tree, intersections
from kks_motion_lab.samples import meshes
from kks_motion_lab.scan import compare, scan


class CrossingTests(unittest.TestCase):
    def setUp(self):
        self.a = [(-8, 0, 0), (8, 0, 0), (0, 6, 0)]
        self.b = [(0, 1, -4), (2, 3, 4), (-2, 3, 4)]

    def hit(self, a, b):
        return crosses(Triangle.make(tuple(a)), Triangle.make(tuple(b)))

    def test_winding_symmetry_and_scale(self):
        for scale in (1e-10, 1.0, 1e10):
            for order in itertools.permutations(range(3)):
                def transform(points):
                    return [[(c + 50) * scale for c in points[i]] for i in order]
                a = transform(self.a)
                b = transform(self.b)[::-1]
                self.assertTrue(self.hit(a, b))
                self.assertTrue(self.hit(b, a))

    def test_touch_and_coplanarity(self):
        self.assertFalse(self.hit(self.a, self.a))
        self.assertFalse(self.hit(self.a, [(1, 1, 0), (1, 2, 0), (2, 1, 0)]))
        self.assertFalse(self.hit(self.a, [(0, 1, 0), (2, 3, 4), (-2, 3, 4)]))
        self.assertFalse(self.hit(self.a, [(0, 1, 0), (2, 3, 0), (-2, 3, 4)]))
        self.assertFalse(self.hit(self.a, [(0, 0, -1), (0, 0, 1), (0, -1, 0)]))

    def test_missed_footprint_and_point_section(self):
        self.assertFalse(self.hit(self.a, [(7, 2, -4), (8, 3, 4), (7, 3, 4)]))
        self.assertTrue(self.hit(self.a, [(0, 1, 0), (2, 3, 4), (-2, 3, -4)]))

    def test_coincident_section_endpoints(self):
        a = [(-1, -1, 0), (1, -1, 0), (0, 1, 0)]
        b = [(-1, 0, -1), (1, 0, -1), (0, 0, 1)]
        self.assertTrue(self.hit(a, b))

    def test_flat_or_collapsed(self):
        for points in ([(0, 1, 0)] * 3, [(0, 1, -2), (0, 1, 0), (0, 1, 2)]):
            self.assertFalse(self.hit(self.a, points))

    def test_refitted_tree_matches_all_pairs_after_large_motion(self):
        rng = random.Random(1729)

        def vertices(n):
            return [tuple(rng.uniform(-1, 1) for _ in range(3)) for _ in range(n * 3)]

        def tree(n):
            faces = [[i, i + 1, i + 2] for i in range(0, n * 3, 3)]
            return Tree(faces, vertices(n), "mesh")

        a, b = tree(31), tree(14)
        for _ in range(5):
            a.refit(vertices(31))
            b.refit(vertices(14))
            actual = list(intersections(a, b))
            expected = {(i, j) for i, x in enumerate(a.triangles)
                        for j, y in enumerate(b.triangles) if crosses(x, y)}
            self.assertEqual(set(actual), expected)
            self.assertEqual(len(actual), len(expected))


class ScanTests(unittest.TestCase):
    def test_known_pairs_and_ids(self):
        result = scan(meshes(), examples=12)
        self.assertEqual([r["pairs"] for r in result["frames"]], [0, 2, 12, 0, 0])
        self.assertEqual(result["firstHit"], 7)
        self.assertEqual(result["peakFrame"], 15)
        self.assertEqual(result["affected"], 2)
        peak = result["frames"][2]
        self.assertEqual(peak["bodyFaces"], 12)
        self.assertEqual(sorted(peak["examples"]), [[i, i] for i in range(12)])

    def test_no_hit_does_not_invent_peak(self):
        doc = meshes()
        doc["frames"] = doc["frames"][:1]
        report = scan(doc)
        self.assertIsNone(report["peakFrame"])
        self.assertIsNone(report["firstHit"])

    def test_missing_or_corrupt_coordinates(self):
        for invalid in (None, float("nan"), float("inf"), 1e90, "3", False):
            doc = meshes()
            doc["frames"][0]["body"][0][1] = invalid
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                scan(doc)

    def test_reject_malformed_indices_and_timeline(self):
        for field in ([-1, 0, 1], [1, 2, 100], [1, 1, 2], [True, 2, 3], [1, 2]):
            doc = meshes()
            doc["faces"]["body"][0] = field
            with self.subTest(field=field), self.assertRaises(ValueError):
                scan(doc)
        for k in (-1, 0, 1.5, True, 2**31):
            doc = meshes()
            doc["frames"][1]["frame"] = k
            with self.subTest(frame=k), self.assertRaises(ValueError):
                scan(doc)
        doc = meshes()
        doc["frames"][1]["body"].pop()
        with self.assertRaisesRegex(ValueError, "vertex count"):
            scan(doc)

    def test_incomplete_coverage(self):
        doc = meshes()
        doc["frames"][2]["garment"][0] = doc["frames"][2]["garment"][1]
        result = scan(doc)
        self.assertTrue(result["incomplete"])
        self.assertEqual(result["frames"][2]["skippedDegenerate"]["garment"], 1)
        with self.assertRaisesRegex(ValueError, "degenerate"):
            compare(meshes(), doc)
        doc["frames"][2]["body"] = [[0, 0, 0]] * 36
        with self.assertRaisesRegex(ValueError, "all body"):
            scan(doc)

    def test_regression_not_hidden_by_total_improvement(self):
        before, after = meshes(), meshes(True)
        original = copy.deepcopy(before)
        result = compare(before, after)
        self.assertEqual(result["improved"], [7, 15])
        self.assertEqual(result["regressed"], [28])
        self.assertEqual(before, original)

    def test_unlike_inputs_cannot_be_compared(self):
        doc = meshes()
        for field in ("clip", "pair", "outfit", "stage", "fps"):
            other = dict(doc, **{field: 60 if field == "fps" else "other"})
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "different"):
                compare(doc, other)
        other = meshes()
        other["frames"].pop()
        with self.assertRaisesRegex(ValueError, "source frames"):
            compare(doc, other)
        other = meshes()
        other["faces"]["body"][0].reverse()
        with self.assertRaisesRegex(ValueError, "topology"):
            compare(doc, other)

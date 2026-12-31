import unittest
from clip_transform import geometry, valid_timing, transform


class TransformTests(unittest.TestCase):
    def test_legacy(self):
        for old in ([15, 0, 0, 0], [15, 0, 0, 0, 1], [15, 0, 0, 0, 1, 1.5]):
            self.assertTrue(valid_timing(old))
            self.assertTrue(transform(old[5:]).isIdentity())
        self.assertEqual(geometry([1.5])[0], 1.5)

    def test_center_and_axes(self):
        m = transform((1, 15, -20, 0.25, -0.1, 90))
        self.assertEqual(m.map(0.0, 0.0), (15, -20))
        self.assertAlmostEqual(m.map(100.0, 0.0)[0], 25)
        self.assertAlmostEqual(m.map(0.0, 100.0)[1], 5)

    def test_alignment_edges(self):
        from alignment import Axis, bounds

        ref = bounds(200, 100, 450, (0.4, 90, -90, 0.2, 0, 90))
        self.assertAlmostEqual(ref.width(), 90)
        self.assertAlmostEqual(ref.height(), 198)
        moving = bounds(100, 100, 450, (0.2, 210, 190, 0, 0, 0))
        for axis, expected in [(0, 90), (1, -90)]:
            guide = Axis(axis, moving, {4: ref})
            self.assertAlmostEqual(guide.move(expected + 4, 1), expected)
            self.assertEqual(guide.active.label, "Center")
        for axis, expected, name in [
            (0, 0, "Left"),
            (0, 180, "Right"),
            (1, -144, "Top"),
            (1, -36, "Bottom"),
        ]:
            guide = Axis(axis, moving, {4: ref})
            self.assertAlmostEqual(guide.move(expected + 3, 1), expected)
            if expected:
                self.assertEqual(guide.active.label, name)

    def test_ranges(self):
        data = [15, 0, 0, 0, 0, 1, -300, 300, -0.85, 0.85, -180]
        self.assertTrue(valid_timing(data))
        self.assertFalse(valid_timing(data[:-1]))
        self.assertFalse(valid_timing(data[:-1] + [float("nan")]))

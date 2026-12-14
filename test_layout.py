import unittest
from itertools import combinations


class LayoutTests(unittest.TestCase):
    def test_floating_squares_have_air_and_fit(self):
        from force_layout import Field

        for n in (1, 2, 4, 6, 8, 15, 30):
            f = Field()
            sizes = {i: 155 + (i % 8) * 4 for i in range(n)}
            f.arrange(sizes)
            self.assertEqual(set(sizes), set(f.nodes))
            if n >= 6:
                self.assertGreater(len({round(b.y / 10) for b in f.nodes.values()}), 3)
            self.check_gap(f)
            for w, h in ((768, 420), (620, 200), (1320, 720)):
                f.fit(w, h)
                for x, y, d in f.rects().values():
                    self.assertTrue(min(x, y, w - x - d, h - y - d) >= 0)

    def test_label_space_in_normal_window(self):
        from force_layout import Field

        for count, min_width in [(8, 106), (30, 53)]:
            f = Field()
            f.arrange({i: 180 for i in range(count)})
            f.fit(788, 420)
            self.assertGreaterEqual(min(d for x, y, d in f.rects().values()), min_width)

    def test_drag_moves_neighbors_without_pulling_held_task_back(self):
        from force_layout import Field

        f = Field()
        f.arrange({i: 180 for i in range(30)})
        f.fit(800, 500)
        x, y, _d = f.rects()[0]
        x1, y1, _ = f.rects()[1]
        f.drag(0, x1 - x, y1 - y)
        self.check_gap(f)
        self.assertAlmostEqual(f.rects()[0][0], x1)
        self.assertAlmostEqual(f.rects()[0][1], y1)
        self.assertNotEqual(f.rects()[1][:2], (x1, y1))

    def test_zoom_at_pointer_and_pan(self):
        from force_layout import Field

        f = Field()
        f.arrange({1: 174, 2: 162})
        f.fit(810, 430)
        x, y, d = f.rects()[2]
        f.zoom_at(x, y, 1.2)
        a, b, c = f.rects()[2]
        self.assertAlmostEqual(a, x)
        self.assertAlmostEqual(b, y)
        self.assertGreater(c, d)
        f.pan(35, -15)
        self.assertAlmostEqual(f.rects()[2][0], x + 35)
        self.assertAlmostEqual(f.rects()[2][1], y - 15)

    def check_gap(self, f):
        for a, b in combinations(f.nodes.values(), 2):
            distance = max(abs(a.x - b.x), abs(a.y - b.y))
            self.assertGreaterEqual(distance - (a.size + b.size) / 2, 15)

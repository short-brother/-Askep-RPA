import unittest

from app.adapt import MIN_SIZE, PAD, AdaptFrame
from app.text import plural


class AdaptTests(unittest.TestCase):
    def frame(self):
        return AdaptFrame([(100, 100), (300, 200)], (1000, 800))

    def test_initial_is_identity(self):
        f = self.frame()
        self.assertEqual(f.rect, (100 - PAD, 100 - PAD, 300 + PAD, 200 + PAD))
        self.assertEqual(f.map(100, 100), (100, 100))
        self.assertEqual(f.map(300, 200), (300, 200))

    def test_move(self):
        f = self.frame(); f.begin(); f.move_by(50, -20)
        self.assertEqual(f.map(100, 100), (150, 80))
        self.assertEqual(f.map(300, 200), (350, 180))
        f.move_by(60, -10)                      # жест рахується від початку, а не накопичується
        self.assertEqual(f.map(100, 100), (160, 90))

    def test_move_is_clamped_to_screen(self):
        f = self.frame(); f.begin(); f.move_by(-5000, 5000)
        l, t, r, b = f.rect
        self.assertEqual(l, 0)
        self.assertEqual(b, 799)

    def test_scale_one_axis_only(self):
        f = self.frame(); f.begin(); f.resize_by("r", 100, 0)   # правий край +100
        x1, y1 = f.map(100, 100)
        x2, y2 = f.map(300, 200)
        self.assertEqual((y1, y2), (100, 200))                   # вертикаль не змінилась
        sx = (268 + 100) / 268                                   # рамка стала ширшою в sx разів
        self.assertEqual(x1, round(66 + 34 * sx))                # лівий край рамки лишився на місці
        self.assertEqual(x2, round(66 + 234 * sx))

    def test_corner_scales_both(self):
        f = self.frame(); f.begin(); f.resize_by("br", 66, 34)
        # рамка 268x168 -> 334x202; точка (300,200) лежить на 234/268 і 134/168 рамки
        self.assertEqual(f.map(300, 200), (round(66 + 234 * 334 / 268), round(66 + 134 * 202 / 168)))

    def test_cannot_flip_or_collapse(self):
        f = self.frame(); f.begin(); f.resize_by("r", -5000, 0)
        l, t, r, b = f.rect
        self.assertEqual(r - l, MIN_SIZE)

    def test_single_point_works(self):
        f = AdaptFrame([(50, 50)], (1000, 800)); f.begin(); f.move_by(10, 10)
        self.assertEqual(f.map(50, 50), (60, 60))

    def test_result_stays_on_screen(self):
        f = self.frame(); f.begin(); f.resize_by("br", 5000, 5000)
        x, y = f.map(300, 200)
        self.assertTrue(0 <= x <= 999 and 0 <= y <= 799)

    def test_plural(self):
        self.assertEqual(plural(1, "квадрат", "квадрати", "квадратів"), "1 квадрат")
        self.assertEqual(plural(3, "квадрат", "квадрати", "квадратів"), "3 квадрати")
        self.assertEqual(plural(12, "квадрат", "квадрати", "квадратів"), "12 квадратів")


if __name__ == "__main__":
    unittest.main()

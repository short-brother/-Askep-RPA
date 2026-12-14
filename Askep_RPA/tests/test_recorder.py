import unittest

from app.engine.recorder import Recorder
from app.models import ACTION_CLICK, ACTION_DRAG, ACTION_KEY, ACTION_PASTE


def rec():
    return Recorder(position=lambda: (500, 600))


def click(r, x, y, dx=0, dy=0):
    r.mouse_press(x, y)
    r.mouse_release(x + dx, y + dy)


class RecorderTests(unittest.TestCase):
    def test_click_and_drag(self):
        r = rec()
        click(r, 10, 20, 2, 3)                 # дрібне зміщення = усе ще клік
        click(r, 100, 100, 150, 0)             # далеко = перенос
        a = r.finish()
        self.assertEqual([x.type for x in a], [ACTION_CLICK, ACTION_DRAG])
        self.assertEqual((a[0].x, a[0].y), (10, 20))
        self.assertEqual((a[1].x, a[1].y, a[1].x2, a[1].y2), (100, 100, 250, 100))

    def test_click_then_text_becomes_one_paste(self):
        r = rec()
        click(r, 300, 400)
        for ch in "Привіт, світ":
            r.char(ch)
        r.named("tab")
        a = r.finish()
        self.assertEqual([x.type for x in a], [ACTION_PASTE, ACTION_KEY])
        self.assertEqual((a[0].text, a[0].x, a[0].y), ("Привіт, світ", 300, 400))
        self.assertEqual(a[1].key, "tab")

    def test_text_without_click_uses_mouse_position(self):
        r = rec()
        r.char("a"); r.char("b")
        a = r.finish()
        self.assertEqual((a[0].text, a[0].x, a[0].y), ("ab", 500, 600))

    def test_text_after_other_action_keeps_previous_click(self):
        r = rec()
        click(r, 1, 1)
        r.named("backspace")
        r.char("x")
        a = r.finish()
        self.assertEqual([x.type for x in a], [ACTION_CLICK, ACTION_KEY, ACTION_PASTE])
        self.assertEqual((a[2].x, a[2].y), (500, 600))

    def test_shortcuts(self):
        r = rec()
        r.modifier("ctrl", True); r.char("A"); r.modifier("ctrl", False)
        r.modifier("ctrl", True); r.modifier("shift", True); r.named("tab")
        r.modifier("shift", False); r.modifier("ctrl", False)
        r.named("F5")
        a = r.finish()
        self.assertEqual([x.key for x in a], ["ctrl+a", "ctrl+shift+tab", "f5"])

    def test_altgr_is_text_and_shift_is_text(self):
        r = rec()
        r.modifier("shift", True); r.char("Q"); r.modifier("shift", False)
        r.modifier("ctrl", True); r.modifier("alt", True); r.char("@")
        a = r.finish()
        self.assertEqual(a[0].type, ACTION_PASTE)
        self.assertEqual(a[0].text, "Q@")

    def test_unknown_named_key_is_skipped(self):
        r = rec()
        r.named("blah")
        self.assertEqual(r.finish(), [])

    def test_recorded_actions_are_runnable(self):
        r = rec()
        click(r, 5, 5); r.char("z"); r.named("enter"); click(r, 1, 1, 90, 90)
        for action in r.finish():
            self.assertEqual(action.problems(), [], action)


if __name__ == "__main__":
    unittest.main()

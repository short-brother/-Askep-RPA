import unittest

from app.engine.keys import (KeyWatcher, VK_RETURN, WM_KEYDOWN, WM_KEYUP)
from app.text import plural_actions


class Data:
    def __init__(self, vk):
        self.vkCode = vk


class Suppressed(Exception):
    pass


class FakeListener:
    def suppress_event(self):
        raise Suppressed()


class PluralTests(unittest.TestCase):
    def test_forms(self):
        expected = {0: "0 дій", 1: "1 дія", 2: "2 дії", 4: "4 дії", 5: "5 дій", 11: "11 дій",
                    12: "12 дій", 14: "14 дій", 21: "21 дія", 22: "22 дії", 25: "25 дій",
                    101: "101 дія", 111: "111 дій", 112: "112 дій"}
        for n, text in expected.items():
            self.assertEqual(plural_actions(n), text, n)


class EnterFilterTests(unittest.TestCase):
    def make(self, armed):
        w = KeyWatcher(on_stop=lambda: None)
        w._listener = FakeListener()
        w._armed = armed
        return w

    def test_enter_is_suppressed_and_signalled_while_waiting(self):
        w = self.make(True)
        with self.assertRaises(Suppressed):          # виняток НЕ ковтається - подія блокується
            w._win_filter(WM_KEYDOWN, Data(VK_RETURN))
        self.assertTrue(w._enter.is_set())
        w._armed = False                              # runner уже перестав чекати
        with self.assertRaises(Suppressed):          # відпускання клавіші теж ховаємо
            w._win_filter(WM_KEYUP, Data(VK_RETURN))
        self.assertEqual(w._win_filter(WM_KEYUP, Data(VK_RETURN)), True)  # другий раз - пропускаємо

    def test_enter_passes_when_not_waiting(self):
        w = self.make(False)
        self.assertTrue(w._win_filter(WM_KEYDOWN, Data(VK_RETURN)))
        self.assertFalse(w._enter.is_set())

    def test_other_keys_pass(self):
        w = self.make(True)
        self.assertTrue(w._win_filter(WM_KEYDOWN, Data(0x41)))


if __name__ == "__main__":
    unittest.main()

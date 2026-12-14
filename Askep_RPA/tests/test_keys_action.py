import tempfile
import unittest
from pathlib import Path

from app.models import ACTION_KEY, ACTION_PASTE, Action, normalize_key
from app.storage import Settings, load_settings, save_settings


class KeyActionTests(unittest.TestCase):
    def test_normalize(self):
        cases = {"Backspace": "backspace", "=": "=", " Enter ": "enter", "Return": "enter",
                 "ctrl+A": "ctrl+a", "Ctrl + Shift + T": "ctrl+shift+t", "F5": "f5", "+": "+",
                 "ctrl++": "ctrl++", "Del": "delete", "Esc": "esc", "a": "a", "-": "-"}
        for raw, expected in cases.items():
            self.assertEqual(normalize_key(raw), expected, raw)
        for bad in ("", "   ", "blah", "ctrl+blah", "f99"):
            self.assertIsNone(normalize_key(bad), bad)

    def test_problems_ignore_coordinates(self):
        self.assertEqual(Action(type=ACTION_KEY, key="=").problems(), [])
        self.assertTrue(Action(type=ACTION_KEY).problems())
        self.assertTrue(Action(type=ACTION_KEY, key="zzz").problems())

    def test_roundtrip_and_type_switch(self):
        a = Action(type=ACTION_KEY, key="backspace")
        self.assertEqual(Action.from_dict(a.to_dict()), a)
        a.set_type(ACTION_PASTE)
        self.assertEqual(a.key, "")

    def test_delay_setting_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "s.json"
            save_settings(Settings(delay_ms=1500, delay_unit="s"), path)
            s = load_settings(path)
            self.assertEqual((s.delay_ms, s.delay_unit, s.delay_seconds), (1500, "s", 1.5))
            path.write_text('{"delay_ms": -5, "delay_unit": "x"}', encoding="utf-8")
            s = load_settings(path)
            self.assertEqual((s.delay_ms, s.delay_unit), (0, "ms"))
            self.assertEqual(Settings().delay_ms, 350)


if __name__ == "__main__":
    unittest.main()


class TemplateScreenTests(unittest.TestCase):
    def test_screen_roundtrip(self):
        from app.models import Template
        t = Template(name="x", screen=(1920, 1080))
        self.assertEqual(Template.from_dict(t.to_dict()).screen, (1920, 1080))
        self.assertIsNone(Template.from_dict({"name": "old"}).screen)
        self.assertIsNone(Template.from_dict({"screen": ["a", 1]}).screen)

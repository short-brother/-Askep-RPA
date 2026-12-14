import tempfile
import unittest
from pathlib import Path

from app import config
from app.models import (ACTION_CLICK, ACTION_DRAG, ACTION_PASTE, Action, Library, Template,
                        flatten_actions, problems_in, slot_numbers)
from app.storage import (Settings, StorageError, load_library, load_settings, save_library,
                         save_settings)


def make_tree():
    lib = Library()
    root = Template(name="K10.2", actions=[Action(x=1, y=2)])
    child1 = Template(name="Листок", actions=[Action(x=3, y=4)])
    child2 = Template(name="Карта", actions=[Action(x=5, y=6)])
    grand = Template(name="Під-карта", actions=[Action(x=7, y=8)])
    lib.attach(root)
    lib.attach(child1, root.id)
    lib.attach(child2, root.id)
    lib.attach(grand, child2.id)
    lib.attach(Template(name="L04.0"))
    return lib, root, child1, child2, grand


class ActionTests(unittest.TestCase):
    def test_slots_and_numbers(self):
        acts = [Action(), Action(type=ACTION_DRAG), Action()]
        self.assertEqual([a.slots for a in acts], [1, 2, 1])
        self.assertEqual(slot_numbers(acts), [1, 2, 4])

    def test_set_type_clears_unused_fields(self):
        a = Action(type=ACTION_DRAG, x=1, y=1, x2=5, y2=5)
        a.set_type(ACTION_PASTE)
        self.assertIsNone(a.x2)
        a.text = "abc"
        a.set_type(ACTION_CLICK)
        self.assertEqual(a.text, "")
        with self.assertRaises(ValueError):
            a.set_type("nope")

    def test_problems(self):
        self.assertTrue(Action().problems())
        self.assertEqual(Action(x=1, y=1).problems(), [])
        self.assertTrue(Action(type=ACTION_PASTE, x=1, y=1).problems())
        self.assertTrue(Action(type=ACTION_DRAG, x=1, y=1).problems())
        self.assertEqual(Action(type=ACTION_DRAG, x=1, y=1, x2=2, y2=2).problems(), [])

    def test_roundtrip_and_bad_data(self):
        a = Action(name="n", type=ACTION_PASTE, text="Привіт", x=10, y=20)
        b = Action.from_dict(a.to_dict())
        self.assertEqual(a, b)
        c = Action.from_dict({"type": "weird", "x": "abc", "y": "7"})
        self.assertEqual((c.type, c.x, c.y), (ACTION_CLICK, None, 7))


class LibraryTests(unittest.TestCase):
    def test_numbering(self):
        lib, root, c1, c2, grand = make_tree()
        num = lib.numbering()
        self.assertEqual(num[root.id], "1")
        self.assertEqual(num[c1.id], "1.1")
        self.assertEqual(num[c2.id], "1.2")
        self.assertEqual(num[grand.id], "1.2.1")
        self.assertEqual(sorted(num.values())[-1], "2")

    def test_parent_and_remove(self):
        lib, root, c1, c2, grand = make_tree()
        self.assertIs(lib.parent_of(grand.id), c2)
        self.assertIsNone(lib.parent_of(root.id))
        self.assertTrue(lib.remove(c2.id))             # разом з нащадками
        self.assertIsNone(lib.find(grand.id))
        self.assertEqual([c.name for c in root.children], ["Листок"])
        self.assertFalse(lib.remove("missing"))

    def test_attach_expands_parent(self):
        lib, root, *_ = make_tree()
        root.expanded = False
        lib.attach(Template(name="x"), root.id)
        self.assertTrue(root.expanded)
        with self.assertRaises(KeyError):
            lib.attach(Template(), "missing")

    def test_flatten_order(self):
        lib, root, c1, c2, grand = make_tree()
        coords = [(a.x, a.y) for a in flatten_actions(root)]
        self.assertEqual(coords, [(1, 2), (3, 4), (5, 6), (7, 8)])

    def test_problems_in_names_the_template(self):
        t = Template(name="Мій", actions=[Action(x=1, y=1), Action(type=ACTION_DRAG)])
        found = problems_in(t)
        self.assertEqual(len(found), 2)
        self.assertIn("дія 2", found[0])           # перенос - це квадрат №2
        self.assertIn("Мій", found[0])


class StorageTests(unittest.TestCase):
    def test_library_roundtrip(self):
        lib, *_ = make_tree()
        lib.screen = (1920, 1080)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "sub" / "t.json"
            save_library(path, lib)
            loaded = load_library(path)
        self.assertEqual(loaded.to_dict(), lib.to_dict())
        self.assertEqual(loaded.screen, (1920, 1080))

    def test_missing_file_is_empty(self):
        self.assertEqual(load_library(Path("/nonexistent/x.json")).templates, [])

    def test_corrupt_file_makes_backup(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.json"
            path.write_text("{ not json", encoding="utf-8")
            with self.assertRaises(StorageError) as ctx:
                load_library(path)
            self.assertIn("не вдалося прочитати", str(ctx.exception))
            self.assertTrue((Path(d) / "t.json.bak").exists())

    def test_tolerant_formats(self):
        import json
        tree = {"name": "Один", "actions": [{"type": "click", "x": 1, "y": 2}]}
        cases = {
            "bom": ("\ufeff" + json.dumps({"templates": [tree]}), 1),
            "list": (json.dumps([tree, tree]), 2),
            "single": (json.dumps(tree), 1),
            "empty": ("", 0),
        }
        with tempfile.TemporaryDirectory() as d:
            for name, (text, count) in cases.items():
                path = Path(d) / f"{name}.json"
                path.write_text(text, encoding="utf-8")
                self.assertEqual(len(load_library(path).templates), count, name)

    def test_settings(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "s.json"
            self.assertEqual(load_settings(path), Settings())
            save_settings(Settings(control_mode=config.MODE_MANUAL, batch_size=5,
                                   library_path="C:/x/t.json"), path)
            s = load_settings(path)
            self.assertEqual((s.control_mode, s.batch_size, s.library_path),
                             (config.MODE_MANUAL, 5, "C:/x/t.json"))
            path.write_text('{"control_mode": "zzz", "batch_size": -4}', encoding="utf-8")
            s = load_settings(path)
            self.assertEqual((s.control_mode, s.batch_size), (config.MODE_EMERGENCY, 1))


if __name__ == "__main__":
    unittest.main()

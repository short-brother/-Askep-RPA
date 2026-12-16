import tempfile
import time
import unittest
from pathlib import Path

from app.engine.recorder import Recorder
from app.models import ACTION_CLICK, ACTION_KEY, ACTION_PASTE, Action
import Uninstall as uninstall


def click(r, x, y):
    r.mouse_press(x, y)
    r.mouse_release(x, y)


class HistoryTests(unittest.TestCase):
    def make(self, text="з буфера"):
        return Recorder(position=lambda: (5, 6), clipboard=lambda: text)

    def test_win_v_then_click_records_pasted_text(self):
        r = self.make()
        click(r, 300, 400)                       # клік по полю
        r.modifier("win", True); r.char("v"); r.modifier("win", False)
        click(r, 50, 60)                         # вибір в історії
        a = r.finish()
        self.assertEqual([x.type for x in a], [ACTION_PASTE])
        self.assertEqual((a[0].text, a[0].x, a[0].y), ("з буфера", 300, 400))

    def test_ctrl_v_after_history_is_not_duplicated(self):
        r = self.make()
        click(r, 1, 2)
        r.modifier("win", True); r.char("v"); r.modifier("win", False)
        click(r, 9, 9)
        r.modifier("ctrl", True); r.char("v"); r.modifier("ctrl", False)
        a = r.finish()
        self.assertEqual([x.type for x in a], [ACTION_PASTE])

    def test_plain_ctrl_v_becomes_paste_with_clipboard_text(self):
        r = self.make("Привіт Мир abc")
        click(r, 70, 80)
        r.modifier("ctrl", True); r.char("v"); r.modifier("ctrl", False)
        a = r.finish()
        self.assertEqual([x.type for x in a], [ACTION_PASTE])
        self.assertEqual((a[0].text, a[0].x, a[0].y), ("Привіт Мир abc", 70, 80))

    def test_ctrl_v_with_empty_clipboard_stays_key(self):
        r = self.make("")
        r.modifier("ctrl", True); r.char("v"); r.modifier("ctrl", False)
        self.assertEqual([(x.type, x.key) for x in r.finish()], [(ACTION_KEY, "ctrl+v")])

    def test_escape_cancels_history(self):
        r = self.make()
        r.modifier("win", True); r.char("v"); r.modifier("win", False)
        r.named("esc")
        click(r, 1, 1)
        self.assertEqual([x.type for x in r.finish()], [ACTION_CLICK])


class DelayTests(unittest.TestCase):
    def test_roundtrip_and_default(self):
        a = Action(type=ACTION_CLICK, x=1, y=1, delay_ms=1200)
        self.assertEqual(Action.from_dict(a.to_dict()).delay_ms, 1200)
        self.assertIsNone(Action.from_dict({"type": "click"}).delay_ms)
        self.assertIsNone(Action.from_dict({"type": "click", "delay_ms": "x"}).delay_ms)

    def test_runner_uses_own_delay(self):
        from tests.test_runner import run
        actions = [Action(type=ACTION_CLICK, x=1, y=1),
                   Action(type=ACTION_CLICK, x=2, y=2, delay_ms=300),
                   Action(type=ACTION_CLICK, x=3, y=3)]
        start = time.monotonic()
        backend, _, _ = run(actions, None, [True], delay=0)
        self.assertEqual(len(backend.calls), 3)
        self.assertGreaterEqual(time.monotonic() - start, 0.28)


class ConfidenceTests(unittest.TestCase):
    def test_roundtrip_and_clamp(self):
        a = Action(type=ACTION_CLICK, x=1, y=1, confidence=0.8)
        self.assertEqual(Action.from_dict(a.to_dict()).confidence, 0.8)
        self.assertIsNone(Action.from_dict({"type": "click"}).confidence)
        self.assertEqual(Action.from_dict({"type": "click", "confidence": 5}).confidence, 1.0)
        self.assertEqual(Action.from_dict({"type": "click", "confidence": 0}).confidence, 0.1)
        self.assertIsNone(Action.from_dict({"type": "click", "confidence": "x"}).confidence)

    def test_runner_passes_confidence(self):
        from app.models import LOCATOR_IMAGE
        from tests.test_runner import FakeBackend, run
        backend = FakeBackend()
        backend.found_after = {"IMG": (1, (5, 5))}
        act = Action(type=ACTION_CLICK, locator=LOCATOR_IMAGE, image="IMG", confidence=0.77)
        run([act], 1, [True], backend=backend)
        self.assertEqual(backend.last_confidence, 0.77)


class UninstallTests(unittest.TestCase):
    def make_dir(self, tmp):
        folder = Path(tmp) / "Askep"
        (folder / "templates").mkdir(parents=True)
        (folder / "templates" / "a.json").write_text("{}")
        (folder / "logs").mkdir()
        (folder / "Askep RPA.exe").write_text("x")
        (folder / "other.txt").write_text("мій файл")
        return folder

    def test_removes_only_known_and_keeps_other_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.make_dir(tmp)
            self.assertTrue(uninstall.looks_like_app_dir(folder))
            failed, backup = uninstall.uninstall(folder, keep_templates=False)
            self.assertEqual(failed, [])
            self.assertFalse((folder / "Askep RPA.exe").exists())
            self.assertFalse((folder / "templates").exists())
            self.assertTrue((folder / "other.txt").exists())

    def test_keep_templates_backs_up(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.make_dir(tmp)
            copy = uninstall.backup_templates(folder, Path(tmp) / "docs")
            self.assertTrue((copy / "a.json").exists())
            uninstall.remove_paths(uninstall.targets(folder, True))
            self.assertTrue((folder / "templates").exists())

    def test_cleanup_script_never_recursive_on_folder(self):
        folder = Path("C:/Apps/Askep")
        text = uninstall.make_cleanup_script([folder / "Uninstall.exe"], folder)
        self.assertIn(f'rmdir "{folder}" 2>nul', text)
        self.assertNotIn("/s", text)


class PasteTests(unittest.TestCase):
    def test_click_then_clipboard_then_ctrl_v(self):
        from app.engine.backend import PyAutoGuiBackend
        calls = []

        class Gui:
            def moveTo(self, *a, **k): calls.append("move")
            def click(self): calls.append("click")
            def hotkey(self, *keys): calls.append(("hotkey",) + keys)

        class Clip:
            text = ""
            def copy(self, t): Clip.text = t
            def paste(self): return Clip.text

        b = PyAutoGuiBackend.__new__(PyAutoGuiBackend)
        b._gui, b._clip = Gui(), Clip()
        b.paste(5, 6, "Привіт")
        self.assertEqual(Clip.text, "Привіт")
        self.assertEqual(calls, ["move", "click", ("hotkey", "ctrl", "v")])


if __name__ == "__main__":
    unittest.main()

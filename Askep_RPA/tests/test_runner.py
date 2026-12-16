import threading
import unittest

from app.engine.backend import Backend, BackendError
from app.engine.runner import Runner
from app.models import (ACTION_CLICK, ACTION_DRAG, ACTION_KEY, ACTION_PASTE, CONTROL_MANUAL,
                        LOCATOR_IMAGE, Action)


class FakeBackend(Backend):
    def __init__(self, fail_at=None):
        self.calls = []
        self.fail_at = fail_at

    def screen_size(self):
        return (1920, 1080)

    def click(self, x, y):
        self._add(("click", x, y))

    def paste(self, x, y, text):
        self._add(("paste", x, y, text))

    def drag(self, x1, y1, x2, y2):
        self._add(("drag", x1, y1, x2, y2))

    def key(self, key):
        self._add(("key", key))

    def locate(self, image_b64, confidence=None):
        self.last_confidence = confidence
        self.locates = getattr(self, "locates", 0) + 1
        found = getattr(self, "found_after", {}).get(image_b64)
        if found is not None and self.locates >= found[0]:
            return found[1]
        return None

    def _add(self, call):
        if self.fail_at is not None and len(self.calls) == self.fail_at:
            raise BackendError("збій")
        self.calls.append(call)


class FakeKeys:
    """Імітує натискання Enter: кожен виклик wait_enter бере наступну команду зі сценарію."""

    def __init__(self, presses):
        self.presses = list(presses)  # True - Enter натиснуто, False - користувач зупинив
        self.waits = 0

    def wait_enter(self, cancel):
        self.waits += 1
        if not self.presses:
            cancel.wait(5)
            return False
        ok = self.presses.pop(0)
        if not ok:
            cancel.set()
        return ok


def acts(n, manual=False):
    return [Action(type=ACTION_CLICK, x=i, y=i,
                   control=CONTROL_MANUAL if manual else "emergency") for i in range(n)]


def run(actions, batch, presses, backend=None, delay=0, interval=0.01):
    backend = backend or FakeBackend()
    keys = FakeKeys(presses)
    events = []
    runner = Runner(backend, keys, lambda kind, data: events.append((kind, data)),
                    step_delay=delay, search_interval=interval)
    runner.start(actions, batch)
    runner.join(5)
    return backend, keys, events


class RunnerTests(unittest.TestCase):
    def kinds(self, events):
        return [k for k, _ in events]

    def test_emergency_mode_runs_everything_after_one_enter(self):
        backend, keys, events = run(acts(4), 1, [True])
        self.assertEqual(len(backend.calls), 4)
        self.assertEqual(keys.waits, 1)
        self.assertEqual(self.kinds(events)[-1], "finished")

    def test_manual_mode_pauses_every_n(self):
        backend, keys, events = run(acts(5, True), 2, [True, True, True])
        self.assertEqual(len(backend.calls), 5)
        # старт покриває першу групу з двох дій; далі Enter перед діями 3 і 5
        self.assertEqual(keys.waits, 3)
        waits = [d for k, d in events if k == "waiting"]
        self.assertEqual([w["done"] for w in waits], [0, 2, 4])
        self.assertEqual(self.kinds(events)[-1], "finished")

    def test_no_pause_after_last_action_even_if_batch_divides(self):
        backend, keys, _ = run(acts(4, True), 2, [True, True])
        self.assertEqual(keys.waits, 2)
        self.assertEqual(len(backend.calls), 4)

    def test_stop_before_start(self):
        backend, _, events = run(acts(3), 1, [False])
        self.assertEqual(backend.calls, [])
        self.assertEqual(self.kinds(events)[-1], "stopped")

    def test_stop_during_control_pause(self):
        backend, _, events = run(acts(6, True), 2, [True, False])
        self.assertEqual(len(backend.calls), 2)
        last = events[-1]
        self.assertEqual(last[0], "stopped")
        self.assertEqual(last[1]["done"], 2)

    def test_stop_between_actions(self):
        backend = FakeBackend()
        keys = FakeKeys([True])
        events = []
        runner = Runner(backend, keys, lambda k, d: events.append(k), step_delay=0.3)
        runner.start(acts(10), 1)
        threading.Timer(0.5, runner.stop).start()
        runner.join(5)
        self.assertLess(len(backend.calls), 10)
        self.assertEqual(events[-1], "stopped")

    def test_error_is_reported(self):
        backend, _, events = run(acts(3), None, [True], FakeBackend(fail_at=1))
        self.assertEqual(len(backend.calls), 1)
        kind, data = events[-1]
        self.assertEqual(kind, "error")
        self.assertIn("збій", data["message"])

    def test_dispatch_by_type(self):
        actions = [
            Action(type=ACTION_CLICK, x=1, y=2),
            Action(type=ACTION_PASTE, x=3, y=4, text="Привіт"),
            Action(type=ACTION_DRAG, x=5, y=6, x2=7, y2=8),
            Action(type=ACTION_KEY, key="Backspace"),
            Action(type=ACTION_KEY, key="Ctrl + A"),
        ]
        backend, _, _ = run(actions, 1, [True])
        self.assertEqual(backend.calls, [("click", 1, 2), ("paste", 3, 4, "Привіт"),
                                         ("drag", 5, 6, 7, 8), ("key", "backspace"),
                                         ("key", "ctrl+a")])

    def test_unknown_key_is_an_error(self):
        backend, _, events = run([Action(type=ACTION_KEY, key="blah")], 1, [True])
        self.assertEqual(events[-1][0], "error")

    def test_modes_can_be_mixed(self):
        actions = acts(5)
        actions[2].control = CONTROL_MANUAL
        actions[3].control = CONTROL_MANUAL
        backend, keys, _ = run(actions, 1, [True, True, True])
        self.assertEqual(len(backend.calls), 5)
        self.assertEqual(keys.waits, 3)     # старт + Enter перед дією 3 + Enter перед дією 4

    def test_image_action_clicks_found_point_after_waiting(self):
        backend = FakeBackend()
        backend.found_after = {"IMG": (3, (100, 200))}
        action = Action(type=ACTION_CLICK, locator=LOCATOR_IMAGE, image="IMG")
        _, _, events = run([action], 1, [True], backend)
        self.assertEqual(backend.calls, [("click", 100, 200)])
        self.assertGreaterEqual(backend.locates, 3)
        self.assertIn("searching", self.kinds(events))
        self.assertEqual(self.kinds(events)[-1], "finished")

    def test_image_action_has_no_delay_but_marker_action_has(self):
        import time
        backend = FakeBackend()
        backend.found_after = {"IMG": (1, (1, 1))}
        image_action = Action(type=ACTION_CLICK, locator=LOCATOR_IMAGE, image="IMG")
        started = time.monotonic()
        run([Action(type=ACTION_CLICK, x=0, y=0), image_action], 1, [True], backend, delay=0.6)
        self.assertLess(time.monotonic() - started, 0.5)       # затримки перед дією-зображенням немає
        started = time.monotonic()
        run(acts(2), 1, [True], FakeBackend(), delay=0.6)
        self.assertGreaterEqual(time.monotonic() - started, 0.55)

    def _skip_script(self, kinds):
        """Підробка consume_skip: повертає kinds по черзі, далі 0."""
        queue = list(kinds)
        return lambda: queue.pop(0) if queue else 0

    def test_space_in_branch_skips_rest_of_branch(self):
        backend = FakeBackend()
        backend.found_after = {"P": (1, (10, 10))}
        c1 = Action(type=ACTION_CLICK, locator=LOCATOR_IMAGE, image="NEVER")
        c2 = Action(type=ACTION_CLICK, x=7, y=7)
        parent = Action(type=ACTION_CLICK, locator=LOCATOR_IMAGE, image="P", branch=True,
                        children=[c1, c2])
        keys = FakeKeys([True])
        keys.consume_skip = self._skip_script([0, 0, 1])   # Space під час очікування c1
        runner = Runner(backend, keys, lambda k, d: None, step_delay=0, search_interval=0.01)
        runner.start([parent, Action(type=ACTION_CLICK, x=5, y=5)], 1)
        runner.join(5)
        self.assertEqual(backend.calls, [("click", 10, 10), ("click", 5, 5)])

    def test_shift_space_skips_only_child(self):
        backend = FakeBackend()
        backend.found_after = {"P": (1, (10, 10))}
        c1 = Action(type=ACTION_CLICK, locator=LOCATOR_IMAGE, image="NEVER")
        c2 = Action(type=ACTION_CLICK, x=7, y=7)
        parent = Action(type=ACTION_CLICK, locator=LOCATOR_IMAGE, image="P", branch=True,
                        children=[c1, c2])
        keys = FakeKeys([True])
        keys.consume_skip = self._skip_script([0, 0, 2])
        runner = Runner(backend, keys, lambda k, d: None, step_delay=0, search_interval=0.01)
        runner.start([parent, Action(type=ACTION_CLICK, x=5, y=5)], 1)
        runner.join(5)
        self.assertEqual(backend.calls, [("click", 10, 10), ("click", 7, 7), ("click", 5, 5)])

    def test_space_without_branch_skips_only_current_action(self):
        backend = FakeBackend()
        keys = FakeKeys([True])
        keys.consume_skip = self._skip_script([1])         # Space одразу: перша дія пропущена
        runner = Runner(backend, keys, lambda k, d: None, step_delay=0, search_interval=0.01)
        runner.start(acts(3), 1)
        runner.join(5)
        self.assertEqual(backend.calls, [("click", 1, 1), ("click", 2, 2)])

    def test_empty_paste_is_an_error(self):
        _, _, events = run([Action(type=ACTION_PASTE, x=1, y=1, text="  ")], 1, [True])
        self.assertEqual(events[-1][0], "error")
        self.assertIn("не має тексту", events[-1][1]["message"])

    def test_f7_skips_waiting_and_branch(self):
        backend = FakeBackend()
        child = Action(type=ACTION_CLICK, x=9, y=9)
        parent = Action(type=ACTION_CLICK, locator=LOCATOR_IMAGE, image="NEVER", branch=True,
                        children=[child])
        keys = FakeKeys([True])
        keys.skip_after = 3
        keys.polls = 0

        def consume():
            keys.polls += 1
            return keys.polls == keys.skip_after
        keys.consume_skip = consume
        events = []
        runner = Runner(backend, keys, lambda k, d: events.append(k), step_delay=0,
                        search_interval=0.01)
        runner.start([parent, Action(type=ACTION_CLICK, x=5, y=5)], 1)
        runner.join(5)
        self.assertEqual(backend.calls, [("click", 5, 5)])     # гілку пропущено, шаблон іде далі
        self.assertIn("skipped", events)
        self.assertEqual(events[-1], "finished")

    def test_branch_runs_when_element_found(self):
        backend = FakeBackend()
        backend.found_after = {"IMG": (1, (10, 20))}
        parent = Action(type=ACTION_CLICK, locator=LOCATOR_IMAGE, image="IMG", branch=True,
                        children=[Action(type=ACTION_CLICK, x=9, y=9)])
        run([parent, Action(type=ACTION_CLICK, x=5, y=5)], 1, [True], backend)
        self.assertEqual(backend.calls, [("click", 10, 20), ("click", 9, 9), ("click", 5, 5)])

    def test_stop_while_searching(self):
        backend = FakeBackend()
        keys = FakeKeys([True])
        events = []
        runner = Runner(backend, keys, lambda k, d: events.append(k), step_delay=0,
                        search_interval=0.05)
        runner.start([Action(type=ACTION_CLICK, locator=LOCATOR_IMAGE, image="NEVER")], 1)
        threading.Timer(0.3, runner.stop).start()
        runner.join(5)
        self.assertEqual(events[-1], "stopped")

    def test_cannot_start_twice(self):
        backend = FakeBackend()
        keys = FakeKeys([])
        runner = Runner(backend, keys, step_delay=0)
        self.assertTrue(runner.start(acts(1), 1))
        self.assertFalse(runner.start(acts(1), 1))
        runner.stop()
        runner.join(5)
        self.assertFalse(runner.running)


if __name__ == "__main__":
    unittest.main()

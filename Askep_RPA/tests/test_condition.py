import unittest

from app.models import (ACTION_CLICK, ACTION_CONDITION, ACTION_DRAG, Action, ACTION_TITLES,
                        condition_group, count_actions, slot_numbers)
from tests.test_runner import FakeBackend, run


def cond(image, group, children=()):
    c = Action(type=ACTION_CLICK)
    c.set_type(ACTION_CONDITION)
    c.group = group
    c.image = image
    c.children = list(children)
    return c


def click(x):
    return Action(type=ACTION_CLICK, x=x, y=x)


class ConditionModelTests(unittest.TestCase):
    def test_set_type_forces_image_and_branch(self):
        a = Action(x=3, y=4)
        a.set_type(ACTION_CONDITION)
        self.assertTrue(a.uses_image and a.branch and a.group)
        self.assertIsNone(a.x)
        with self.assertRaises(ValueError):
            a.set_locator("marker")
        a.set_type(ACTION_CLICK)
        self.assertEqual(a.group, "")

    def test_roundtrip_and_problems(self):
        a = cond("", "g1")
        self.assertTrue(a.problems())
        b = Action.from_dict(cond("img", "g1").to_dict())
        self.assertEqual((b.type, b.group, b.image, b.branch), (ACTION_CONDITION, "g1", "img", True))
        self.assertEqual(b.problems(), [])

    def test_titles_renamed(self):
        self.assertEqual(ACTION_TITLES[ACTION_DRAG], "Перенесення")
        self.assertEqual(ACTION_TITLES[ACTION_CONDITION], "Умова")

    def test_group_shares_number(self):
        a = [click(1), cond("a", "g", [click(2)]), cond("b", "g", [click(3)]), click(4)]
        # клік 1; умова 2 (діти 3); друга умова теж 2 (діти 4); далі 5
        self.assertEqual(slot_numbers(a), [1, 2, 3, 2, 4, 5])
        self.assertEqual(len(condition_group(a, 2)), 2)
        self.assertEqual(count_actions(a), 6)


class ConditionRunTests(unittest.TestCase):
    def test_runs_only_branch_of_visible_element(self):
        actions = [click(1), cond("A", "g", [click(10)]), cond("B", "g", [click(20), click(21)]),
                   click(99)]
        backend = FakeBackend()
        backend.found_after = {"B": (1, (5, 5))}
        backend, _, events = run(actions, None, [True], backend)
        self.assertEqual(backend.calls, [("click", 1, 1), ("click", 20, 20), ("click", 21, 21),
                                         ("click", 99, 99)])
        self.assertEqual(events[-1][0], "finished")
        self.assertEqual(events[-1][1]["done"], events[-1][1]["total"])

    def test_first_member_wins_when_both_visible(self):
        actions = [cond("A", "g", [click(10)]), cond("B", "g", [click(20)])]
        backend = FakeBackend()
        backend.found_after = {"A": (1, (1, 1)), "B": (1, (1, 1))}
        backend, _, _ = run(actions, None, [True], backend)
        self.assertEqual(backend.calls, [("click", 10, 10)])

    def test_waits_until_element_appears(self):
        actions = [cond("A", "g", [click(10)]), cond("B", "g", [click(20)])]
        backend = FakeBackend()
        backend.found_after = {"A": (4, (1, 1))}
        backend, _, _ = run(actions, None, [True], backend)
        self.assertEqual(backend.calls, [("click", 10, 10)])
        self.assertGreaterEqual(backend.locates, 4)


if __name__ == "__main__":
    unittest.main()

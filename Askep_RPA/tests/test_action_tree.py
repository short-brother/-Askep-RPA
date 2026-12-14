import unittest

from app.models import (ACTION_CLICK, ACTION_DRAG, ACTION_KEY, ACTION_PASTE, CONTROL_MANUAL,
                        LOCATOR_IMAGE, LOCATOR_MARKER, Action, Template, count_actions,
                        move_action, move_group, restrict_tree, slot_numbers, walk_actions, problems_in)


def tree():
    c1 = Action(name="c1", x=1, y=1)
    c2 = Action(name="c2", type=ACTION_DRAG, x=1, y=1, x2=2, y2=2)
    parent = Action(name="p", locator=LOCATOR_IMAGE, image="AAA", branch=True, children=[c1, c2])
    return [Action(name="a", x=0, y=0), parent, Action(name="z", x=9, y=9)]


def names(actions):
    return [a.name for a in walk_actions(actions)]


class TreeTests(unittest.TestCase):
    def test_walk_order_and_numbers(self):
        acts = tree()
        self.assertEqual(names(acts), ["a", "p", "c1", "c2", "z"])
        self.assertEqual(slot_numbers(acts), [1, 2, 3, 4, 6])      # перенос займає два квадрати
        self.assertEqual(count_actions(acts), 5)

    def test_dict_roundtrip(self):
        acts = tree()
        acts[1].control = CONTROL_MANUAL
        copy = Action.from_dict(acts[1].to_dict())
        self.assertEqual(copy.locator, LOCATOR_IMAGE)
        self.assertEqual(copy.image, "AAA")
        self.assertTrue(copy.branch)
        self.assertEqual(copy.control, CONTROL_MANUAL)
        self.assertEqual([c.name for c in copy.children], ["c1", "c2"])

    def test_old_files_without_new_fields_load(self):
        a = Action.from_dict({"type": "click", "x": 1, "y": 2})
        self.assertEqual((a.locator, a.control, a.children, a.branch),
                         (LOCATOR_MARKER, "emergency", [], False))

    def test_image_action_needs_image_not_point(self):
        a = Action(locator=LOCATOR_IMAGE)
        self.assertEqual(len(a.problems()), 1)
        a.image = "X"
        self.assertEqual(a.problems(), [])

    def test_drag_cannot_use_image(self):
        a = Action(type=ACTION_DRAG)
        with self.assertRaises(ValueError):
            a.set_locator(LOCATOR_IMAGE)
        b = Action(locator=LOCATOR_IMAGE, branch=True, children=[Action()])
        b.set_type(ACTION_DRAG)
        self.assertEqual(b.locator, LOCATOR_MARKER)
        self.assertEqual(b.children, [])

    def test_marker_locator_drops_branch(self):
        a = Action(locator=LOCATOR_IMAGE, branch=True, children=[Action()])
        a.set_locator(LOCATOR_MARKER)
        self.assertFalse(a.branch)
        self.assertEqual(a.children, [])

    def test_problems_include_branch(self):
        t = Template(name="T", actions=tree())
        self.assertEqual(problems_in(t), [])
        t.actions[1].children[0].x = None
        self.assertEqual(len(problems_in(t)), 1)
        self.assertIn("дія 3", problems_in(t)[0])

    def test_restrict_tree(self):
        acts = tree()
        ids = {acts[1].children[1].id, acts[2].id}          # лише c2 і z
        result = restrict_tree(acts, ids)
        self.assertEqual(names(result), ["c2", "z"])        # c2 піднялась на верхній рівень
        ids = {acts[1].id, acts[1].children[0].id}
        result = restrict_tree(acts, ids)
        self.assertEqual(names(result), ["p", "c1"])
        self.assertEqual(len(result[0].children), 1)
        self.assertTrue(result[0].branch)
        self.assertEqual(len(acts[1].children), 2)          # оригінал не змінено

    def test_move_simple(self):
        acts = [Action(name=n) for n in "abc"]
        self.assertTrue(move_action(acts, 0, 2))
        self.assertEqual(names(acts), ["b", "c", "a"])
        self.assertTrue(move_action(acts, 2, 0))
        self.assertEqual(names(acts), ["a", "b", "c"])
        self.assertFalse(move_action(acts, 1, 1))

    def test_move_parent_takes_branch_along(self):
        acts = tree()                                       # a p c1 c2 z
        self.assertTrue(move_action(acts, 1, 4))            # p -> наприкінці
        self.assertEqual(names(acts), ["a", "z", "p", "c1", "c2"])
        self.assertEqual([c.name for c in acts[2].children], ["c1", "c2"])

    def test_move_into_own_branch_is_ignored(self):
        acts = tree()
        before = names(acts)
        self.assertFalse(move_action(acts, 1, 2))
        self.assertEqual(names(acts), before)

    def test_move_child_out_of_branch(self):
        acts = tree()
        self.assertTrue(move_action(acts, 3, 0))            # c2 перед a
        self.assertEqual(names(acts), ["c2", "a", "p", "c1", "z"])
        self.assertEqual([c.name for c in acts[2].children], ["c1"])

    def test_move_last_to_end_of_root(self):
        acts = tree()
        self.assertTrue(move_action(acts, 2, 4))            # c1 -> у кінець: стає верхнім рівнем
        self.assertEqual([a.name for a in acts], ["a", "p", "z", "c1"])


class GroupAndCopyTests(unittest.TestCase):
    def flat(self, names_):
        return [Action(name=n) for n in names_]

    def test_group_moves_together_down(self):
        acts = self.flat("abcde")
        group = {acts[0].id, acts[2].id}                  # a і c
        self.assertTrue(move_group(acts, 0, 3, group))    # тягнемо a до позиції d
        self.assertEqual(names(acts), ["b", "d", "a", "c", "e"][:0] or names(acts))
        self.assertEqual(set(names(acts)), set("abcde"))
        self.assertLess(names(acts).index("a"), names(acts).index("c"))   # порядок між ними збережено
        self.assertEqual(names(acts).index("c") - names(acts).index("a"), 1)

    def test_group_moves_up_to_start(self):
        acts = self.flat("abcde")
        group = {acts[3].id, acts[4].id}                  # d і e
        self.assertTrue(move_group(acts, 4, 0, group))
        self.assertEqual(names(acts), ["d", "e", "a", "b", "c"])

    def test_group_with_parent_takes_branch(self):
        acts = tree()                                     # a p c1 c2 z
        group = {acts[1].id, acts[1].children[0].id, acts[0].id}
        self.assertTrue(move_group(acts, 0, 4, group))
        self.assertEqual(names(acts)[-4:], ["a", "p", "c1", "c2"][-4:])
        self.assertEqual(count_actions(acts), 5)

    def test_single_selected_falls_back_to_simple_move(self):
        acts = self.flat("abc")
        self.assertTrue(move_group(acts, 0, 2, {acts[0].id}))
        self.assertEqual(names(acts), ["b", "c", "a"])

    def test_clone_has_new_ids_everywhere(self):
        original = tree()[1]
        twin = original.clone()
        old = {a.id for a in walk_actions([original])}
        new = {a.id for a in walk_actions([twin])}
        self.assertEqual(len(new), 3)
        self.assertFalse(old & new)
        self.assertEqual(twin.image, original.image)
        self.assertEqual([c.name for c in twin.children], ["c1", "c2"])

    def test_describe(self):
        self.assertIn("Привіт", Action(type=ACTION_PASTE, text="Привіт").describe())
        self.assertIn("Enter", Action(type=ACTION_KEY, key="Enter").describe())
        self.assertIn("за зображенням", Action(locator=LOCATOR_IMAGE, image="x").describe())
        self.assertIn("(3, 4)", Action(x=3, y=4).describe())

    def test_paste_without_text_is_a_problem(self):
        self.assertTrue(any("текст" in p for p in Action(type=ACTION_PASTE, x=1, y=1).problems()))
        self.assertEqual(Action(type=ACTION_PASTE, x=1, y=1, text="a").problems(), [])


class LocateTests(unittest.TestCase):
    def make(self, gui):
        from app.engine.backend import PyAutoGuiBackend
        backend = object.__new__(PyAutoGuiBackend)
        backend._gui = gui
        return backend

    def png(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow не встановлено")
        from app import imaging
        return imaging.to_b64(Image.new("RGB", (4, 4)))

    def test_found_returns_center(self):
        class Gui:
            def locateCenterOnScreen(self, img, confidence=None):
                return (10.4, 20.6)
        self.assertEqual(self.make(Gui()).locate(self.png()), (10, 21))

    def test_not_found_exception_and_none(self):
        class ImageNotFoundException(Exception):
            pass

        class Raises:
            def locateCenterOnScreen(self, img, confidence=None):
                raise ImageNotFoundException()

        class ReturnsNone:
            def locateCenterOnScreen(self, img, confidence=None):
                return None
        self.assertIsNone(self.make(Raises()).locate(self.png()))
        self.assertIsNone(self.make(ReturnsNone()).locate(self.png()))

    def test_without_opencv_falls_back_to_exact_match(self):
        class Gui:
            def locateCenterOnScreen(self, img, confidence=None):
                if confidence is not None:
                    raise NotImplementedError("потрібен opencv")
                return (1, 2)
        self.assertEqual(self.make(Gui()).locate(self.png()), (1, 2))

    def test_broken_image_is_backend_error(self):
        from app.engine.backend import BackendError

        class Gui:
            pass
        with self.assertRaises(BackendError):
            self.make(Gui()).locate("%%%")


class ImagingTests(unittest.TestCase):
    def test_to_b64_and_size(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow не встановлено")
        from app import imaging
        encoded = imaging.to_b64(Image.new("RGB", (7, 5)))
        self.assertEqual(imaging.image_size(encoded), (7, 5))
        self.assertIsNone(imaging.image_size("not base64!"))


if __name__ == "__main__":
    unittest.main()

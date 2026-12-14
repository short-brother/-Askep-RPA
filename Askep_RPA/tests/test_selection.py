import unittest

from app.models import Action, Library, Template
from app.selection import Selection, own_actions, own_problems


def lib():
    L = Library()
    r = Template(name="R", actions=[Action(x=1, y=1)])
    a = Template(name="A", actions=[Action(x=2, y=2)])
    b = Template(name="B", actions=[Action(x=3, y=3)])
    g = Template(name="G", actions=[Action(x=4, y=4)])
    o = Template(name="O", actions=[Action(x=5, y=5)])
    L.attach(r); L.attach(a, r.id); L.attach(b, r.id); L.attach(g, b.id); L.attach(o)
    return L, r, a, b, g, o


class SelectionTests(unittest.TestCase):
    def test_click_order_matters(self):
        L, r, a, b, g, o = lib()
        s = Selection()
        s.toggle(L, o.id); s.toggle(L, a.id)
        self.assertEqual([t.name for t in s.templates(L)], ["O", "A"])

    def test_mother_selects_all_descendants_in_layout_order(self):
        L, r, a, b, g, o = lib()
        s = Selection(); s.toggle(L, r.id)
        self.assertEqual([t.name for t in s.templates(L)], ["R", "A", "B", "G"])
        self.assertEqual(s.position(g.id), 4)

    def test_existing_selection_keeps_its_place(self):
        L, r, a, b, g, o = lib()
        s = Selection(); s.toggle(L, b.id); s.toggle(L, r.id)
        self.assertEqual([t.name for t in s.templates(L)], ["B", "G", "R", "A"])

    def test_unselect_removes_descendants(self):
        L, r, a, b, g, o = lib()
        s = Selection(); s.toggle(L, r.id); s.toggle(L, b.id)
        self.assertEqual([t.name for t in s.templates(L)], ["R", "A"])
        s.toggle(L, r.id)
        self.assertEqual(s.order, [])

    def test_prune_and_actions(self):
        L, r, a, b, g, o = lib()
        s = Selection(); s.toggle(L, r.id)
        L.remove(b.id); s.prune(L)
        self.assertEqual([(x.x) for x in own_actions(s.templates(L))], [1, 2])
        self.assertEqual(own_problems(s.templates(L)), [])
        a.actions.append(Action())
        self.assertEqual(len(own_problems(s.templates(L))), 1)


if __name__ == "__main__":
    unittest.main()

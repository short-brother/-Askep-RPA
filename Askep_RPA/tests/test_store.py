import json
import tempfile
import unittest
from pathlib import Path

from app.models import Action, Library, Template
from app.store import TemplateStore, safe_filename


def make(name, children=()):
    t = Template(name=name, actions=[Action(type="click", x=1, y=2)])
    t.children.extend(children)
    return t


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name) / "templates"
        self.store = TemplateStore(self.dir)

    def tearDown(self):
        self.tmp.cleanup()

    def names(self, folder=None):
        return sorted(p.name for p in (folder or self.dir).glob("*.json"))

    def test_safe_filename(self):
        self.assertEqual(safe_filename('К10.2: "тест"/1?'), "К10.2 тест 1")
        self.assertEqual(safe_filename("CON"), "CON_")
        self.assertEqual(safe_filename("  ..  "), "Шаблон")

    def test_save_and_load_roundtrip_with_order(self):
        a, b = make("Бета"), make("Альфа", [make("Дитина")])
        self.store.save_all([a, b])
        self.assertEqual(self.names(), ["Альфа.json", "Бета.json"])
        roots, errors = TemplateStore(self.dir).load_all()
        self.assertEqual(errors, [])
        self.assertEqual([r.name for r in roots], ["Бета", "Альфа"])   # порядок збережено
        self.assertEqual(roots[1].children[0].name, "Дитина")

    def test_rename_renames_file(self):
        a = make("Старий")
        self.store.save_all([a])
        a.name = "Новий"
        self.store.save_all([a])
        self.assertEqual(self.names(), ["Новий.json"])

    def test_same_names_get_numbers(self):
        self.store.save_all([make("Той самий"), make("Той самий")])
        self.assertEqual(self.names(), ["Той самий (2).json", "Той самий.json"])
        self.store.save_all(self.store_roots())

    def store_roots(self):
        return TemplateStore(self.dir).load_all()[0]

    def test_legacy_file_is_split_and_backed_up(self):
        self.dir.mkdir(parents=True)
        lib = Library([make("Один"), make("Два")])
        (self.dir / "templates.json").write_text(json.dumps(lib.to_dict()), encoding="utf-8")
        roots, errors = self.store.load_all()
        self.assertEqual([r.name for r in roots], ["Один", "Два"])
        self.assertEqual(self.names(), ["Два.json", "Один.json"])
        self.assertEqual(len(self.names(self.store.backup_dir)), 1)

    def test_unreadable_file_untouched(self):
        self.dir.mkdir(parents=True)
        bad = self.dir / "зламаний.json"
        bad.write_text("{не json", encoding="utf-8")
        roots, errors = self.store.load_all()
        self.assertEqual(roots, [])
        self.assertEqual(len(errors), 1)
        self.store.save_all([make("Ок")])
        self.assertEqual(bad.read_text(encoding="utf-8"), "{не json")

    def test_archive_root_and_restore(self):
        a = make("Видаляється", [make("Дитина")])
        self.store.save_all([a])
        self.store.archive_root(a)
        self.assertEqual(self.names(), [])
        self.assertEqual(self.names(self.store.deleted_dir), ["Видаляється.json"])
        source = self.store.deleted_dir / "Видаляється.json"
        added = self.store.import_file(source, set())
        self.assertEqual(added[0].children[0].name, "Дитина")
        self.store.finish_import(source)
        self.assertFalse(source.exists())

    def test_delete_root_file_is_final(self):
        a = make("Зникне")
        self.store.save_all([a])
        self.store.delete_root_file(a)
        self.assertEqual(self.names(), [])
        self.assertEqual(self.names(self.store.deleted_dir) if self.store.deleted_dir.exists() else [], [])

    def test_archive_subtree_keeps_whole_copy(self):
        child = make("Дитина", [make("Онука")])
        root = make("Мати", [child])
        self.store.save_all([root])
        self.store.archive_subtree(child)
        roots, _ = self.store._read(self.store.deleted_dir / "Дитина.json")
        self.assertEqual(roots[0].children[0].name, "Онука")

    def test_import_renews_ids_on_collision(self):
        a = make("Копія")
        self.store.save_all([a])
        ids = {n.id for n in a.walk()}
        added = self.store.import_file(self.dir / "Копія.json", set(ids))
        self.assertNotEqual(added[0].id, a.id)
        self.assertNotEqual(added[0].actions[0].id, a.actions[0].id)

    def test_import_empty_file_error(self):
        from app.storage import StorageError
        f = Path(self.tmp.name) / "x.json"
        f.write_text("", encoding="utf-8")
        with self.assertRaises(StorageError):
            self.store.import_file(f, set())


if __name__ == "__main__":
    unittest.main()

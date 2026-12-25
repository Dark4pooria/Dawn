import json

from engine.store import Program, Store
from tests.helpers import FolderTest


class StoreTests(FolderTest):
    def setUp(self):
        super().setUp()
        self.file = self.tmp / "data" / "programs.json"

    def test_keeps_the_list_and_the_settings(self):
        store = Store(self.file)
        self.assertEqual((store.programs, store.checked, store.check_on_open), ({}, 0, True))
        p = store.add(Program(name="Björn’s Game", folder="D:\\Games\\B", link="https://github.com/a/b"))
        p.installed = {"version": "v1", "date": "2026-12-01T00:00:00Z", "mark": "x"}
        store.check_on_open, store.checked = False, 5.0
        store.save()
        again = Store(self.file)
        self.assertEqual(again.programs, {p.id: p})
        self.assertEqual((again.checked, again.check_on_open), (5.0, False))

    def test_a_damaged_list_is_replaced_by_the_one_before_it(self):
        store = Store(self.file)
        store.add(Program(name="One", folder="D:\\1", link="l"))
        store.save()
        store.add(Program(name="Two", folder="D:\\2", link="l"))
        store.save()
        for damage in (b"", b"\0" * 500, b"[1]", b'{"programs": 5}'):
            self.file.write_bytes(damage)
            self.assertEqual([p.name for p in Store(self.file).programs.values()], ["One"])

    def test_a_damaged_list_never_overwrites_the_good_copy(self):
        store = Store(self.file)
        for name in ("One", "Two"):
            store.add(Program(name=name, folder="D:\\" + name, link="l"))
            store.save()
        self.file.write_bytes(b"\0" * 50)
        store = Store(self.file)
        store.save()
        self.file.write_bytes(b"\0" * 50)
        self.assertEqual([p.name for p in Store(self.file).programs.values()], ["One"])

    def test_unknown_and_missing_things_in_the_file(self):
        self.file.parent.mkdir()
        self.file.write_text(json.dumps({"programs": [{"id": "a", "name": "N", "folder": "F", "link": "L", "later": 1}, {"name": "no folder"}]}))
        self.assertEqual([p.name for p in Store(self.file).programs.values()], ["N"])

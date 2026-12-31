import tempfile
import unittest
from pathlib import Path
from showstore import ShowStore
from library import read_json, write_json


class ShowStoreTests(unittest.TestCase):
    def test_reopen_and_keep_manual_save(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = ShowStore(root)
            self.assertIsNone(store.last())
            show = {
                "name": "A/B",
                "items": [["photo.png", [15, 0, 0, 0, 0, 1.4], None]],
            }
            store.save(show, 0)
            first = store.last()
            manual = first.with_name("show.fanstudio")
            write_json(manual, show)
            store.save(dict(show, snap=0.25), 0)
            self.assertEqual(read_json(manual), show)
            self.assertEqual(read_json(ShowStore(root).last())["snap"], 0.25)
            store.save(dict(show, name="Second"), 0)
            self.assertNotEqual(store.last().parent, first.parent)
            self.assertTrue(first.is_file())
            self.assertEqual(first.parent.parent, root)

    def test_same_name_different_show(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            store = ShowStore(root)
            store.save({"name": "Demo", "items": []}, -1)
            first = store.last()
            store = ShowStore(root)
            store.save({"name": "Demo", "items": [["foo", [5, 0, 0, 0], None]]}, 0)
            self.assertNotEqual(store.last(), first)
            self.assertEqual(read_json(first)["items"], [])

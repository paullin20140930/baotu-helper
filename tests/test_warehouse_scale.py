"""Six roles, twenty pages each. Never open the real warehouse database."""
import io
import unittest
from unittest.mock import patch
from PIL import Image, ImageDraw

from mhxy.warehouse.store import Store


def populate(store):
    icons = {}
    for kind in range(1, 25):
        image = Image.new("RGB", (44, 44), (181, 174, 208))
        ImageDraw.Draw(image).ellipse((kind, 5, 40, 35), fill="blue")
        buf = io.BytesIO()
        image.save(buf, "PNG")
        icons[kind] = buf.getvalue()
    slots = [(f"角色{i//400}", i//20 % 20 + 1, i % 20, i % 24 + 1) for i in range(2400)]
    with store.db:
        store.db.executemany("INSERT INTO kinds VALUES (?,?,?)",
                             [(k, f"类别{k}", icon) for k, icon in icons.items()])
        store.db.executemany("INSERT INTO slots VALUES (?,?,?,?)", slots)
        store.db.executemany("INSERT INTO slot_images VALUES (?,?,?,?)",
                             [(r, p, s, icons[k]) for r, p, s, k in slots])


class ScaleTests(unittest.TestCase):
    def test_edits_do_not_reclassify_inventory(self):
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        populate(store)
        with patch("mhxy.warehouse.store.shape_feature", side_effect=AssertionError("全库识别")):
            store.rename(1, "月饼")
            store.rename_many([2, 3], "宝石")
            store.correct("角色0", 1, 0, "点心")
        self.assertEqual(len(list(store.inventory(""))), 2400)
        self.assertEqual(len(list(store.inventory("宝石"))), 200)
        self.assertEqual(store.db.execute("SELECT count(*) FROM confirmed").fetchone()[0], 3)

    def test_merged_item_names_and_cached_queries(self):
        from mhxy.warehouse.search import Inventory
        store = Store(":memory:")
        self.addCleanup(store.db.close)
        populate(store)
        store.rename(1, "红宝石")
        store.rename(2, "蓝宝石")
        store.rename_many([1, 2], "宝石")
        index = Inventory()
        index.load(store.db)
        queries = []
        store.db.set_trace_callback(queries.append)
        with patch("mhxy.warehouse.search.suggest_name", side_effect=AssertionError):
            for text, n in [("红宝", 100), ("宝石", 200), ("角色0 蓝", 17), ("jueSe0 lanbao", 17), ("", 2400), ("不存在", 0)]:
                self.assertEqual(sum(len(ids) for _, ids in index.find(text)), n)
        self.assertEqual(queries, [])

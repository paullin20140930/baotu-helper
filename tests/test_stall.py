import os
from pathlib import Path
import unittest
from unittest.mock import Mock

from PIL import Image

from mhxy.market.batch import combine
from mhxy.market.stall import StallPanel, prices, read_grid


class StallTests(unittest.TestCase):
    def test_raw_low_and_grouped_sellers(self):
        scans = {"a": ([("sell", "吸血", 870000), ("sell", "吸血", 855555)], []),
                 "b": ([("sell", "吸血", 858888)], []),
                 "c": ([("sell", "吸血", 890000)], []),
                 "d": ([("buy", "吸血", 600999)], [])}
        short, _, detail = prices(combine(scans)[0], (5, 10, 3))["吸血"]
        self.assertEqual(short, "85.5555万")
        self.assertIn("建议摆摊价  85万", detail)
        self.assertIn("最低摆摊价  855,555（85.5555万）", detail)
        self.assertIn("出售 3 人  85万×2", detail)
        self.assertIn("最高求购  60.0999万", detail)

    def test_instant_sale_does_not_replace_lowest_listing(self):
        entries = [("sell", "吸血", p) for p in (855555, 870000, 890000)]
        entries.append(("buy", "吸血", 850000))
        short, _, detail = prices(entries, (5, 10, 3))["吸血"]
        self.assertEqual(short, "85.5555万")
        self.assertIn("建议秒卖", detail)

    def test_missing_or_sparse(self):
        quotes = prices([("buy", "合纵", 600000), ("sell", "夜战", 1488888)], (5, 10, 3))
        self.assertEqual(quotes["合纵"][0], "—")
        self.assertIn("最高求购  60万", quotes["合纵"][2])
        self.assertIn("最低摆摊价  暂无", quotes["合纵"][2])
        self.assertEqual(quotes["夜战"][0], "148.8888万")
        panel = StallPanel.__new__(StallPanel)
        panel.names = ["夜战", "合纵", "夜战", "冥思"] + [""]*16
        panel.states = [""]*20
        panel.title, panel.detail = Mock(), Mock()
        panel.cells = [Mock() for _ in range(20)]
        panel.selected = None
        panel.update(quotes, "测试")
        panel.hover(2)
        panel.detail.configure.assert_called_with(text=quotes["夜战"][2])
        panel.hover(3)
        panel.detail.configure.assert_called_with(text="冥思 · 暂无报价")
        panel.hover(None)
        self.assertIsNone(panel.selected)

    def test_empty_cells_keep_position(self):
        engine = Mock(side_effect=[([], None), ([["火吸收", .98]], None),
                                   ([["吸血", .2]], None)] + [([], None)]*17)
        grid = read_grid(Image.new("RGB", (250, 200)), engine)
        self.assertEqual(grid, ["", "火属性吸收"] + [""]*18)
        with self.assertRaises(ValueError):
            read_grid(Image.new("RGB", (567, 338)), engine)

    @unittest.skipUnless(os.getenv("MARKET_OCR_TEST") == "1", "需启用真实 OCR")
    def test_real_inventory(self):
        with Image.open(Path(__file__).parent / "fixtures/stall/inventory.jpg") as image:
            grid = read_grid(image.crop((287, 58, 542, 262)))
        self.assertEqual(grid, ("进击法暴 落岩 鬼魂术 法术连击 吸血 "
                                "落岩精通 落岩 吸血 强力 冥思 "
                                "魔之心 隐身 火属性吸收 合纵 水攻精通 "
                                "盾气 魔之心 水属性吸收 夜战 雷属性吸收").split())

    def test_whole_window_with_margin_and_page_tab(self):
        from mhxy.market.stall import inventory_region
        from PIL import ImageOps
        for file, left, top in (("mixed.jpg", 298, 60), ("page_tab.jpg", 294, 57)):
            with Image.open(Path(__file__).parent / "fixtures/stall" / file) as image:
                expected = image.crop((left, top, left+255, top+204))
                for frame in (image, ImageOps.expand(image, (30, 16, 10, 12))):
                    self.assertEqual(inventory_region(frame).tobytes(), expected.tobytes())

    @unittest.skipUnless(os.getenv("MARKET_OCR_TEST") == "1", "需启用真实 OCR")
    def test_uploaded_whole_windows(self):
        from mhxy.ocr import create_engine
        engine = create_engine()
        folder = Path(__file__).parent / "fixtures/stall"
        with Image.open(folder / "mixed.jpg") as image:
            self.assertEqual(read_grid(image, engine), ["", ""] + (
                "飞行 夜战 驱鬼 驱鬼 连击 连击 法术抵抗 水攻 飞行 再生 烈火精通 隐身 雷击 "
                "幸运 偷袭 吸血 吸血 吸血").split())
        with Image.open(folder / "page_tab.jpg") as image:
            self.assertEqual(read_grid(image, engine), (
                "进击法暴 落岩 鬼魂术 法术连击 吸血 落岩精通 落岩 吸血 强力 冥思 "
                "魔之心 隐身 火属性吸收 合纵 水攻精通 盾气 魔之心 水属性吸收 夜战 雷属性吸收").split())


class ListedTests(unittest.TestCase):
    sample = Path(__file__).parent / "fixtures/stall/listed.jpg"

    def test_listed_icons_are_skipped(self):
        from mhxy.market.stall import read_inventory, inventory_region
        with Image.open(self.sample) as image:
            grid = inventory_region(image)
            for frame in (image, grid, grid.resize((510, 408))):
                engine = Mock(return_value=([], None))
                names, states = read_inventory(frame, engine)
                self.assertEqual([i+1 for i, s in enumerate(states) if s == "已上架"],
                                 [8, 9, 10, 11, 13, 14, 15, 18, 19])
                self.assertEqual(states[15], "空格")
                self.assertEqual(states[19], "不可上架")
                self.assertEqual(states.count(""), 9)
                self.assertFalse(any(names))
                self.assertEqual(engine.call_count, 9)

    def test_stall_panel_skips_listed_prices(self):
        panel = StallPanel.__new__(StallPanel)
        panel.names = ["吸血", "", "吸血"]
        panel.states = ["已上架", "", ""]
        panel.title, panel.detail = Mock(), Mock()
        panel.cells = [Mock() for _ in panel.names]
        panel.selected = None
        quotes = prices([("sell", "吸血", 850000)], (5, 10, 3))
        panel.update(quotes, "我的摊位")
        self.assertNotIn("850,000", panel.details[0])
        self.assertEqual(panel.details[1], "")
        self.assertEqual(panel.cells[1].configure.call_args.kwargs["text"], "—")
        self.assertIn("850,000", panel.details[2])

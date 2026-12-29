import os
import unittest
from collections import Counter
from pathlib import Path

from PIL import Image

from mhxy.market.report import advice, report
from mhxy.market.scan import parse, scan
from mhxy.ocr import create_engine


def box(x, y, text, score=.99):
    return [[[x, y], [x+27, y], [x+27, y+14], [x, y+14]], text, score]


class MarketTests(unittest.TestCase):
    def test_prices_and_cutoff(self):
        rows = [("sell", "吸血", p) for p in (830000, 850000, 855555, 868888)]
        rows += [("buy", "吸血", 800000), ("buy", "吸血", 805000)]
        line = list(report(rows))[1]
        for part in ("83万×1、85万×2、86万×1", "中位数 85万", "建议摆摊价 84.5万",
                     "求购 80万×2", "最高求购 80.5万", "建议秒卖", "多赚4万"):
            self.assertIn(part, line)
        self.assertIn("考虑秒卖", list(report(rows, 4))[1])

    def test_decision_boundaries(self):
        for target, best, expected in [
            (500000, 470000, "建议秒卖"), (1000000, 950000, "建议秒卖"),
            (1000000, 900000, "考虑秒卖"), (1000000, 899999, "建议摆摊"),
            (1000000, 1000000, "两价持平"), (1000000, 1100000, "秒卖多赚10万"),
        ]:
            self.assertIn(expected, advice(target, best, 5, 10, 3))

    def test_small_sample(self):
        rows = [("sell", "必杀", 1388888)] * 2 + [("buy", "必杀", 1380000)]
        line = list(report(rows))[1]
        self.assertIn("样本不足", line)
        self.assertNotIn("建议", line)

    def test_no_comparison(self):
        lines = list(report([("buy", "连击", 500000), ("sell", "必杀", 1388888)], 5))
        self.assertIn("未见求购", lines[1])
        self.assertIn("缺摆摊价", lines[2])

    def test_price_color_even_with_confident_ocr(self):
        for color, amount, valid in [
            ("green", 75000, False), ("green", 100000, True),
            ("green", 999999, True), ("green", 1000000, False),
            ("red", 999999, False), ("red", 1000000, True),
            ("red", 9999999, True), ("red", 10000000, False),
            ("gray", 75000, True),
        ]:
            with self.subTest(color=color, amount=amount):
                image = Image.new("RGB", (160, 100), "gray")
                image.paste(color, (97, 70, 124, 84))
                words = [box(58, 45, "矫健"), box(58, 70, "单价"),
                         box(97, 70, str(amount))]
                rows, issues = parse(image, words, None, "buy")
                self.assertEqual(bool(rows), valid)
                self.assertEqual(bool(issues), not valid)

    def test_header_and_quantity(self):
        words = [box(5, 2, "摊主的收购项目"), box(5, 45, "998"),
                 box(58, 45, "连击"), box(58, 70, "单价"), box(97, 70, "500000")]
        self.assertEqual(parse(None, words, None), ([("buy", "连击", 500000)], []))
        self.assertFalse(parse(None, words[1:], None)[0])
        words[-1] = box(97, 70, "50000", .8)
        rows, issues = parse(None, words, None)
        self.assertFalse(rows)
        self.assertEqual(len(issues), 1)


@unittest.skipUnless(os.getenv("MARKET_OCR_TEST") == "1", "需启用真实 OCR")
class ScreenshotTests(unittest.TestCase):
    def test_all_quotes(self):
        engine = create_engine()
        root = Path(__file__).parent / "fixtures" / "market"
        expected = [
            ("sell", 0, {
                498888: "否定信仰",
                798888: "法术抵抗 毒 飞行 法术抵抗 落岩精通 法术抵抗",
                838888: "法术暴击 法术连击 敏捷 法术连击 法术连击 法术波动 魔之心 感知 驱鬼 魔之心"}),
            ("sell", 0, {
                655555: "鬼魂术", 838888: "反击 水属性吸收 神迹 神迹 神迹",
                858888: "法术波动 驱鬼 连击 敏捷 法术暴击 法术波动 毒 驱鬼 飞行",
                1388888: "吸血 必杀 必杀", 1455555: "夜战 夜战"}),
            ("sell", 1, {
                799999: "进击法暴 反击 隐身 盾气 法术抵抗 进击法暴 反击 雷击精通 雷属性吸收 防御 落岩",
                868888: "敏捷 法术暴击 毒 反震 驱鬼 法术连击 魔之心 反震"}),
            ("buy", 0, {
                500000: "连击 冥思 慧根 精神集中", 400000: "隐身 再生 神迹",
                300000: "神佑复生 鬼魂术", 280000: "否定信仰"}),
            ("buy", 1, {
                1400000: "迅敏", 1000000: "连环", 650000: "静岳", 350000: "狂怒 撞击",
                300000: "灵光", 280000: "擅咒 狙刺", 800000: "任意高内丹"}),
        ]
        for i, (kind, count, prices) in enumerate(expected, 1):
            with self.subTest(image=i):
                rows, issues = scan(next((root / kind).glob(f"test_img{i}.*")), engine)
                self.assertEqual(Counter(rows), Counter(
                    (kind, name, price) for price, names in prices.items() for name in names.split()))
                self.assertEqual(len(issues), count)

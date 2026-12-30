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

    def test_user_screenshots(self):
        # Prices are full units, before grouping.
        cases = {
            "16E3": ("buy", {
                300099: "超级金柳露", 450999: "超级净瓶玉露", 150999: "净瓶玉露",
                405999: "摇钱树树苗", 170999: "80级珍珠 90级珍珠",
                225999: "100级珍珠 110级珍珠", 312999: "120级珍珠"}),
            "1AFA": ("buy", {
                300999: "超级金柳露", 85555: "任意强化石", 225999: "100级珍珠 110级珍珠",
                312999: "120级珍珠", 100999: "金如意丹", 249999: "木如意丹",
                110999: "土如意丹", 160999: "水如意丹", 50099: "火如意丹"}),
            "354A": ("sell", {
                498888: "否定信仰", 728888: "神迹 隐身 精神集中 慧根 隐身 连击",
                798888: "雷属性吸收 落岩精通 雷属性吸收",
                838888: "敏捷 法术暴击 招架 驱鬼 驱鬼 法术连击 法术连击 敏捷 敏捷 感知"}),
            "6783": ("sell", {
                798888: "神迹 盾气 神迹 神迹 烈火精通 冥思 法术抵抗",
                809999: "雷击精通 永恒 水攻 落岩精通", 835555: "防御 招架",
                845555: "驱鬼 敏捷", 948888: "魔之心 法术波动 魔之心 魔之心 法术暴击"}),
            "6DA9": ("sell", {
                498888: "否定信仰 否定信仰 否定信仰 否定信仰", 728888: "反击 慧根 慧根 冥思",
                798888: "蓄势待发 水属性吸收 雷属性吸收 遗志 蓄势待发 水属性吸收 进击必杀 落岩 毒 落岩",
                838888: "法术连击 敏捷"}),
            "AC52": ("sell", {1488000: "夜战 偷袭 必杀 吸血 " * 5}),
            "B2A2": ("buy", {
                620000: "法术暴击", 600000: "法术连击 法术波动 进击法暴 进击必杀 遗志 合纵",
                420000: "盾气", 480000: "法术抵抗", 550000: "防御"}),
            "CF54": ("sell", {799999: "盾气", 858888: "雷属性吸收 冥思 再生 慧根 强力 冥思 法术波动"}),
            "D99E": ("sell", {
                498888: "否定信仰 否定信仰", 728888: "精神集中 隐身 强力",
                798888: "法术抵抗 蓄势待发 土属性吸收 土属性吸收 火属性吸收 土属性吸收 烈火精通",
                838888: "法术波动 法术波动 法术波动 招架 反震 法术连击 反震 法术暴击"}),
            "E553": ("buy", {1100000: "夜战", 1050000: "偷袭 必杀 吸血",
                             600000: "遗志 进击必杀 进击法暴 合纵 蓄势待发 防御"}),
        }
        engine = create_engine()
        for prefix, (kind, prices) in cases.items():
            with self.subTest(prefix=prefix):
                folder = Path(__file__).parent / "fixtures/market_regression" / kind
                path, = folder.glob("{" + prefix + "*.jpg")
                rows, issues = scan(path, engine)
                self.assertEqual(Counter(rows), Counter(
                    (kind, name, price) for price, names in prices.items() for name in names.split()))
                if prefix == "16E3":
                    issue, = issues
                    self.assertEqual(issue.fields, ("求购", "", "320999"))
                    self.assertIsNotNone(issue.preview)
                else:
                    self.assertFalse(issues)


class SkillTests(unittest.TestCase):
    def test_correction_preserves_tier_and_price_checks(self):
        from mhxy.market.scan import correct_name
        self.assertEqual(correct_name("髙级士属性吸收"), "高级土属性吸收")
        self.assertEqual(correct_name("士属性吸收"), "土属性吸收")
        self.assertEqual(correct_name("士兵"), "士兵")
        self.assertEqual(correct_name("属性吸收"), "属性吸收")
        for amount in ("798888", "760000"):
            words = [box(58, 45, "士属性吸收", .90), box(58, 70, "单价"), box(97, 70, amount)]
            self.assertEqual(parse(None, words, None, "sell"), ([("sell", "土属性吸收", int(amount))], []))
            words[-1] = box(97, 70, amount, .80)
            rows, issues = parse(None, words, None, "sell")
            self.assertFalse(rows)
            self.assertIn("单价置信度", issues[0])

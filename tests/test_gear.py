from decimal import Decimal
import os
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from mhxy.gear import Archive, BASE, parse, reconcile, scan, values


def item(slot, stats):
    return dict(name="测试" + slot, slot=slot, stats=stats, notes="")


class GearTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Archive(Path(temp.name) / "gear.db")
        self.role = self.db.roles()[0]

    def test_values(self):
        self.assertEqual(values("体质-2\n速度+1.5\n速度+2\n抵抗封印命中率+7%"),
                         {"体质": -2, "速度": Decimal("3.5"), "抵抗封印命中率%": 7})
        for invalid in ("气血+4[+5", "速度", "临时伤害+100"):
            with self.assertRaises(ValueError):
                values(invalid)

    def test_repeated_bonuses(self):
        ring = parse(["枫华戒", "伤害+12", "伤害+9[+24]", "物理暴击等级+6", "6[+24]",
                      "物理暴击等级+7[+24]", "速度+4", "【套装效果】", "速度+14（已生效）"])
        self.assertEqual(values(ring["stats"]), {"伤害":45, "物理暴击等级":61, "速度":4})
        self.assertEqual(reconcile(ring, ring)["stats"], ring["stats"])
        self.assertEqual(parse(["装备", "临时伤害+132", "临时气血+282", "符石：力量+2"])["stats"], "力量+2")

    def test_both_passes_preserve_true_duplicates(self):
        first = parse(["命魂之玉", "伤害+5[+39]", "奇袭法术+1%"])
        second = parse(["命魂之玉", "伤害+5[+39]", "伤害+5[+39]", "气血±37[+252]"])
        self.assertEqual(values(reconcile(first, second)["stats"]), {"伤害":88, "气血":289})

    @unittest.skipUnless(os.environ.get("GEAR_OCR_TEST"), "slow equipment OCR")
    def test_uploaded_tooltips(self):
        from mhxy.ocr import create_engine
        engine = create_engine()
        for name, slot, expected in [
            ("帽子","头盔",{"魔法":80, "伤害":40}),
            ("武器","武器",{"伤害":400}),
            ("戒指","戒指",{"伤害":45,"物理暴击等级":61}),
            ("饰品1","佩饰",{"气血":427,"防御":62}),
            ("饰品2","耳饰",{"伤害":61,"物理暴击等级":30,"法术防御":13}),
            ("玉魄","命魂之玉",{"伤害":88,"防御":90,"气血":289}),
            ("鞋子","鞋子",{"速度":48})]:
            with self.subTest(name=name):
                with Image.open(Path(__file__).resolve().parents[1] / (name + ".png.jpg")) as image:
                    result = scan(image, engine)
                self.assertEqual(result["slot"], slot)
                totals = values(result["stats"])
                for key, value in expected.items():
                    self.assertEqual(totals[key], value, result)

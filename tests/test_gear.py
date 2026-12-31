from decimal import Decimal
import os
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from tests.fixture_paths import GEAR
from mhxy.gear import Archive, BASE, compare, differences, parse, reconcile, scan, values


def item(slot, stats):
    return dict(name="测试" + slot, slot=slot, stats=stats, notes="")


class GearTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Archive(Path(temp.name) / "gear.db")
        self.role = self.db.roles()[0]

    def test_multi_slot_and_relative_comparison(self):
        for slot, stats in [("武器", "伤害+400"), ("戒指", "伤害+45\n物理暴击等级+61"),
                            ("耳饰", "伤害+61\n物理暴击等级+30")]:
            self.db.save(self.role, BASE, item(slot, stats))
        for plan in ("只换戒指", "换两件"):
            self.db.create(self.role, plan)
            self.db.save(self.role, plan, item("戒指", "伤害+80\n物理暴击等级+30"))
        self.db.save(self.role, "换两件", item("耳饰", "伤害+70\n速度+4"))
        result = compare(self.db.load(self.role))
        self.assertEqual(result[BASE][2]["伤害"], 506)
        self.assertEqual(result["换两件"][2]["伤害"], 550)
        self.assertEqual(differences(result, BASE, "只换戒指")["物理暴击等级"], -31)
        self.assertEqual(differences(result, "只换戒指", "换两件")["伤害"], 9)
        self.assertEqual(differences(result, BASE, "换两件")["物理暴击等级"], -61)
        self.assertEqual(differences(result, BASE, "换两件")["速度"], 4)
        self.db.save(self.role, BASE, item("武器", "伤害+430"))
        self.db.remove(self.role, "换两件", "戒指")
        result = compare(self.db.load(self.role))
        self.assertEqual(result["换两件"][2]["伤害"], 545)
        self.assertEqual(result["只换戒指"][2]["伤害"], 571)
        self.db.remove(self.role, "换两件")
        self.assertNotIn("换两件", self.db.load(self.role))

    def test_missing_reference_and_persistence(self):
        self.db.create("另一个角色")
        self.db.create(self.role, "备选")
        self.db.save(self.role, "备选", item("鞋子", "速度+48"), b"photo")
        restored = Archive(self.db.path)
        data = compare(restored.load(self.role))
        self.assertIsNone(differences(data, BASE, "备选"))
        self.assertEqual(restored.picture(self.role, "备选", "鞋子"), b"photo")
        self.assertEqual(restored.load("另一个角色"), {BASE: {}})
        self.assertEqual(restored.load(self.role)[BASE], {})

    def test_separate_weapon_sources(self):
        for lines in [["始中 +809 伤害 +400"], ["+809", "伤害+400"], ["命中", "+809", "伤害+400"]]:
            weapon = parse(["四法青云", *lines, "符石：命中+4"])
            parts = compare({BASE: {"武器": weapon}})[BASE][1]
            self.assertEqual(parts["武器"]["命中"], ["命中+809", "命中+4"])

    def test_editor_shortcuts(self):
        from unittest.mock import Mock, patch
        from mhxy.gear_ui import attribute_editor
        with patch("mhxy.gear_ui.tk.Text") as create:
            editor = attribute_editor(None, "速度+48")
            self.assertTrue(create.call_args.kwargs["undo"])
            editor.edit_reset.assert_called_once()
            handler = editor.bind.call_args.args[1]
            self.assertEqual(handler(Mock(keysym="a", state=4)), "break")
            editor.tag_add.assert_called_once_with("sel", "1.0", "end-1c")
            for key, action in zip("Cvxzy", ["Copy", "Paste", "Cut", "Undo", "Redo"]):
                self.assertEqual(handler(Mock(keysym=key, state=4)), "break")
                editor.event_generate.assert_called_with(f"<<{action}>>")
            handler(Mock(keysym="Z", state=5))
            editor.event_generate.assert_called_with("<<Redo>>")

    def test_sort_fragments(self):
        from mhxy.gear import parse_boxes
        def fragment(x, y, text):
            return ([[x,y],[x+20,y],[x+20,y+12],[x,y+12]], text, .98)
        result = parse_boxes([fragment(90, 20, "敏捷+23"), fragment(5, 35, "速度+48"),
                              fragment(5, 22, "防御+40"), fragment(5, 0, "追星踏月")], 1)
        self.assertEqual(result["stats"].splitlines(), ["防御+40", "敏捷+23", "速度+48"])

    def test_slot_picker(self):
        from unittest.mock import patch
        from mhxy.gear import SLOTS
        from mhxy.gear_ui import slot_picker
        with patch("mhxy.gear_ui.ttk.Combobox") as create:
            for selected in ("", "武器", "腰带", "鞋子"):
                picker = slot_picker(None, selected)
                self.assertEqual(create.call_args.kwargs["values"], SLOTS)
                self.assertEqual(create.call_args.kwargs["state"], "readonly")
                picker.set.assert_called_with(selected or "请选择部位")
            slot_picker(None, "武器", fixed=True)
            self.assertEqual(create.call_args.kwargs["state"], "disabled")

    def test_values(self):
        self.assertEqual(values("体质-2\n速度+1.5\n速度+2\n抵抗封印命中率+7%"),
                         {"体质": -2, "速度": Decimal("3.5"), "抵抗封印命中率%": 7})
        for invalid in ("气血+4[+5", "速度", "临时伤害+100"):
            with self.assertRaises(ValueError):
                values(invalid)

    def test_multiple_stats_per_line(self):
        stats = "速度  +1.5 气血 +10\n气血+15法防 +2  伤害+9[+24] 力量 -1"
        self.db.save(self.role, BASE, item("项链", stats))
        totals = compare(self.db.load(self.role))[BASE][2]
        self.assertEqual(totals, {"速度": Decimal("1.5"), "气血": 25, "法术防御": 2,
                                  "伤害": 33, "力量": -1})
        with self.assertRaisesRegex(ValueError, "第 2 行.*气血"):
            values("速度+1.5\n力量+1 气血10")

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
            ("helmet","头盔",{"魔法":80, "伤害":40}),
            ("weapon","武器",{"伤害":Decimal("401.5"), "力量":2, "命中":813, "法术防御":2}),
            ("ring_alt","戒指",{"伤害":45,"物理暴击等级":61}),
            ("pendant","佩饰",{"气血":427,"防御":62}),
            ("earring_alt","耳饰",{"伤害":61,"物理暴击等级":30,"法术防御":13}),
            ("soul_jade","命魂之玉",{"伤害":88,"防御":90,"气血":289}),
            ("shoes","鞋子",{"速度":52})]:
            with self.subTest(name=name):
                with Image.open(GEAR / (name + ".jpg")) as image:
                    result = scan(image, engine)
                self.assertEqual(result["slot"], slot)
                if slot == "鞋子":
                    self.assertEqual(result["stats"].splitlines(), [
                        "防御+40", "敏捷+23", "速度+48", "敏捷+1", "敏捷+1",
                        "防御+3", "防御+6", "敏捷+2", "速度+4", "防御+3"])
                if slot == "武器":
                    self.assertEqual([v for v in result["stats"].splitlines() if v.startswith("命中")],
                                     ["命中+809", "命中+4"])
                totals = values(result["stats"])
                for key, value in expected.items():
                    self.assertEqual(totals[key], value, result)

    def test_magic_defense_alias_and_conditional_damage(self):
        self.assertEqual(values("法防+2.5\n法术防御+2"), {"法术防御": Decimal("4.5")})
        for line in ["与NPC战斗时提升自身4点伤害", "提升自身4点伤害（未生效）"]:
            self.assertEqual(parse(["八卦坠", "万里横行", line])["stats"], "")

    @unittest.skipUnless(os.environ.get("GEAR_OCR_TEST"), "slow equipment OCR")
    def test_golden_tooltips(self):
        from mhxy.ocr import create_engine
        engine = create_engine()
        for file, name, slot, stats in [
            ("necklace", "八卦坠", "项链", "灵力+128 气血+15 速度+1.5 力量+1 气血+10 法术防御+2 魔力+2 伤害+4"),
            ("armor", "龙骨甲", "衣服", "防御+249 防御+26 速度+1.5 速度+1.5 速度+1.5 气血+15 气血+15 气血+15 法术防御+2.5 耐力+2"),
            ("earring", "翠叶环", "耳饰", "法术防御+13 伤害+7[+24] 伤害+6[+24] 物理暴击等级+6[+24] 速度+4"),
            ("ring", "枫华戒", "戒指", "伤害+12 伤害+9[+24] 物理暴击等级+6[+24] 物理暴击等级+7[+24] 速度+4"),
        ]:
            with self.subTest(file=file), Image.open(GEAR / (file + ".jpg")) as image:
                result = scan(image, engine)
                self.assertEqual((result["name"], result["slot"]), (name, slot))
                self.assertCountEqual(result["stats"].splitlines(), stats.split())

    @unittest.skipUnless(os.environ.get("GEAR_OCR_TEST"), "slow equipment OCR")
    def test_ordered_alternate_tooltips(self):
        from mhxy.ocr import create_engine
        engine = create_engine()
        for file, name, slot, stats in [
            ("armor_alt", "龙骨甲", "衣服", "防御+259 力量+12 体质-4 气血+15 速度+1.5 伤害+1.5 力量+1 速度+1.5 伤害+2 体质+3 力量+5 防御+28"),
            ("shoes_alt", "九州履", "鞋子", "防御+40 敏捷+29 速度+88 体质+1 伤害+1.5 伤害+1.5 力量+1 法术防御+3 防御+6 敏捷+1"),
            ("weapon_alt", "四法青云", "武器", "命中+835 伤害+451 伤害+1.5 力量+1 力量+1 防御+3 力量+1 防御+3 伤害+3.5"),
            ("helmet_alt", "乾坤帽", "头盔", "防御+42 伤害+8 命中+275 速度+1.5 气血+15 速度+1.5 气血+15 速度+1.5 气血+15 气血+15 力量+2 防御+8"),
            ("necklace_alt", "风月宝链", "项链", "灵力+113 气血+15 速度+1.5 气血+15 速度+1.5 气血+20 魔力+2 伤害+4 灵力+5"),
        ]:
            with self.subTest(file=file), Image.open(GEAR / (file + ".jpg")) as image:
                result = scan(image, engine)
                self.assertEqual((result["name"], result["slot"]), (name, slot))
                self.assertEqual(result["stats"].splitlines(), stats.split())
                if slot == "项链":
                    self.assertEqual(values(result["stats"])["灵力"], 118)

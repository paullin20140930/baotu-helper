import unittest
from pathlib import Path
from queue import Queue
from unittest.mock import patch

from tests.fixture_paths import MARKET
from mhxy.market.batch import combine, images, render
from mhxy.market.session import additions, correct, thresholds
from mhxy.market.desktop import run_scan
from mhxy.market.report import summaries


class DesktopTests(unittest.TestCase):
    def test_batch(self):
        folder = MARKET / "buy"
        files = images([folder, folder])
        self.assertEqual(len(files), 2)
        events = Queue()
        with patch("mhxy.market.batch.create_engine"), patch("mhxy.market.batch.scan") as scan:
            scan.side_effect = [
                ([("buy", "连击", 810000)], ["待检查"]),
                ([("buy", "连击", 840000)] + [("sell", "连击", 850000)] * 3, []),
            ]
            run_scan([folder], "auto", events, {})
        self.assertEqual(events.get_nowait()[0], "progress")
        self.assertEqual(events.get_nowait()[0], "progress")
        event, (known, scans, skipped) = events.get_nowait()
        self.assertEqual(skipped, 0)
        paths = list(known)
        result = combine(scans)
        self.assertEqual(event, "done")
        self.assertEqual(paths, files)
        self.assertEqual(result[2]["连击"], (840000, files[1]))
        self.assertEqual(next(summaries(result[0]))[4:], ("84万", "", "", 1, 2))
        self.assertIn("样本不足", render(result))
        self.assertIn("待检查", render(result))

    def test_one_quote_per_stall_per_item(self):
        original = [("sell", "吸血", p) for p in (880000, 850000, 850000)]
        original.append(("sell", "偷袭", 1200000))
        scans = {
            Path("a"): (original, []),
            Path("b"): ([("sell", "吸血", 855555)], []),
            Path("c"): ([("sell", "吸血", 890000)], []),
            Path("d"): ([("buy", "吸血", 800000), ("buy", "吸血", 840000)], []),
        }
        entries, _, sources = combine(scans)
        self.assertEqual(len(original), 4)
        self.assertEqual(len(entries), 5)
        self.assertEqual(sources["吸血"], (840000, Path("d")))
        row = next(r for r in summaries(entries) if r[0] == "吸血")
        self.assertEqual(row[2:], ("85万×2、89万×1", "84万×1", "84万", "85万", "85万", 3, 1))
        self.assertIn("卖家 3 人，求购 1 人", render(combine(scans)))
        correct(scans, Path("a"), 1, False, "sell", "吸血", "910000")
        correct(scans, Path("a"), 2, False, "sell", "吸血", "920000")
        self.assertIn(("sell", "吸血", 880000), combine(scans)[0])

    def test_empty_selection(self):
        events = Queue()
        run_scan([], "auto", events, {})
        self.assertEqual(events.get_nowait()[0], "error")

    def test_edit_and_review(self):
        a, b = Path("a"), Path("b")
        scans = {a: ([("buy", "连击", 950000)], ["价格模糊"]),
                 b: ([("buy", "连击", 840000)], [])}
        correct(scans, a, 0, False, "buy", "连击", "800000")
        self.assertEqual(combine(scans)[2]["连击"], (840000, b))
        with self.assertRaises(ValueError):
            correct(scans, a, 0, True, "buy", "连击", "85万")
        self.assertEqual(len(combine(scans)[1]), 1)
        correct(scans, a, 0, True, "sell", "连击", "850000")
        entries, warnings, _ = combine(scans)
        self.assertFalse(warnings)
        self.assertEqual(len(entries), 3)
        self.assertIn(("sell", "连击", 850000), entries)

    def test_duplicates(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp, "a.jpg"), Path(tmp, "b.jpg")
            a.write_bytes(b"one")
            b.write_bytes(b"one")
            with patch("mhxy.market.session.scan_files", return_value={}) as scan:
                known, _, skipped = additions([a, b], "auto", {}, print)
                self.assertEqual(skipped, 1)
                self.assertEqual(additions([b], "auto", known, print)[2], 1)
                scan.assert_called_once()
                a.write_bytes(b"two")
                with self.assertRaises(ValueError):
                    additions([a], "auto", known, print)

    def test_settings(self):
        rules = thresholds(["2", "8", "0"])
        data = ([("sell", "吸血", 1000000)] * 3 + [("buy", "吸血", 960000)], [], {})
        self.assertIn("建议秒卖", render(data))
        self.assertIn("考虑秒卖", render(data, *rules))
        for invalid in [("10", "5", "0"), ("", "5", "0"), ("0", "10", "-1")]:
            with self.assertRaises(ValueError):
                thresholds(invalid)


class ReviewTests(unittest.TestCase):
    def test_legacy_review_prefills_and_corrects(self):
        from unittest.mock import Mock
        from mhxy.market.desktop import Market
        page = Market.__new__(Market)
        path = Path("example.png")
        page.scans = {path: ([("sell", "连击", 850000)], ["第10格 土属性吸收 760000（名称或价格不确定）"])}
        page.history, page.directory_path, page.known = Mock(), path.parent, {path: b"hash"}
        page.selected = Mock(return_value=(path, 0, True))
        page.dialog = Mock()
        page.modify()
        _, _, fields, submit = page.dialog.call_args.args
        self.assertEqual(fields, ("出售", "土属性吸收", "760000"))
        submit(fields)
        page.history.edit.assert_called_once_with(path.parent, b"hash", page.scans[path])
        self.assertEqual(page.scans[path][0][-1], ("sell", "土属性吸收", 760000))
        self.assertFalse(page.scans[path][1])

    def test_preview_failure_keeps_editable_form(self):
        from unittest.mock import Mock
        from PIL import Image
        from mhxy.market import desktop
        page = desktop.Market.__new__(desktop.Market)
        page.root = Mock()
        with patch.object(desktop.tk, "Toplevel"), patch.object(desktop, "ttk") as widgets, \
                patch.object(desktop.tk, "PhotoImage", side_effect=desktop.tk.TclError("preview")):
            page.dialog("核对", ("类型", "名称", "价格"), ("出售", "土属性吸收", "798888"),
                        Mock(), quote=True, preview=Image.new("RGB", (159, 53)))
            widgets.Combobox.return_value.set.assert_called_once_with("出售")
            widgets.Entry.return_value.insert.assert_any_call(0, "土属性吸收")
            widgets.Entry.return_value.insert.assert_any_call(0, "798888")
            widgets.Button.assert_called_once()

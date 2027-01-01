import hashlib
from io import BytesIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from mhxy import update as u


class UpdateTests(unittest.TestCase):
    @patch("mhxy.update_ui.messagebox.showwarning")
    @patch("mhxy.update_ui.webbrowser.open_new_tab")
    def test_home_guide_opens_repository_readme(self, browser, warning):
        from mhxy.update_ui import open_guide
        url = "https://github.com/paullin20140930/baotu-helper/blob/main/README.md"
        browser.return_value = True
        open_guide(None)
        browser.assert_called_once_with(url)
        warning.assert_not_called()
        browser.return_value = False
        open_guide(None)
        self.assertIn(url, warning.call_args.args[1])

    @patch("mhxy.update_ui.messagebox.showwarning")
    @patch("mhxy.update_ui.webbrowser.open_new_tab", return_value=False)
    def test_maintenance_link_fallback(self, browser, warning):
        from mhxy.update_ui import CHANGELOG_URL, open_guide
        open_guide(None, "维护公告", CHANGELOG_URL)
        browser.assert_called_once_with("https://github.com/paullin20140930/baotu-helper/blob/main/docs/changelog.md")
        self.assertEqual(warning.call_args.args[0], "维护公告")
        self.assertIn(CHANGELOG_URL, warning.call_args.args[1])

    @patch("mhxy.update.time.sleep")
    def test_partial_cleanup_retries_after_done_is_removed(self, sleep):
        marker = self.work / "done"
        marker.touch()
        def remove(path):
            if marker.exists():
                marker.unlink()
                raise PermissionError("DLL locked")
            path.rmdir()
        with patch.object(u.shutil, "rmtree", side_effect=remove):
            u.cleanup_update(self.work)
        self.assertFalse(self.work.exists())

    @patch("mhxy.update.time.sleep")
    def test_cleanup_preserves_unconfirmed_backup(self, sleep):
        (self.work / "backup").mkdir()
        u.cleanup_update(self.work)
        self.assertTrue((self.work / "backup").is_dir())

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.base = self.root / "梦幻 助手"
        self.base.mkdir()
        self.work = self.root / ".mhxy-update-test"
        self.work.mkdir()
        self.data = {"tag_name": "v1.10.0", "assets": [
            {"name": u.ASSET, "digest": "sha256:" + "a"*64, "size": 123}]}

    def test_release(self):
        info = u.release(self.data, "1.9.9")
        self.assertEqual(info["number"], "1.10.0")
        self.assertTrue(info["url"].endswith("/v1.10.0/" + u.ASSET))
        for current in ("1.10.0", "2.0.0"):
            self.assertIsNone(u.release(self.data, current))
        for fields in ({"tag_name": "v1.10.0-beta"}, {"assets": []}, {"draft": True}):
            with self.assertRaises(ValueError):
                u.release(dict(self.data, **fields), "1.0.0")
        self.data["assets"][0]["digest"] = None
        with self.assertRaises(ValueError):
            u.release(self.data, "1.0.0")

    def archive(self, extra=None):
        buf = BytesIO()
        with ZipFile(buf, "w") as z:
            for name in u.REQUIRED:
                z.writestr("MHXY/"+name, "1.10.0" if name == u.VERSION else "new")
            if extra:
                z.writestr(extra, "invalid")
        return buf.getvalue()

    def test_unsafe_or_inconsistent_archive(self):
        for path in ("MHXY/../escape", "MHXY/python/../../escape",
                     "MHXY/mhxy/a:b", "MHXY/python/..\\escape", "MHXY/user.json"):
            with self.assertRaises(ValueError):
                u.unpack(BytesIO(self.archive(path)), self.work, "1.10.0")
        with self.assertRaises(ValueError):
            u.unpack(BytesIO(self.archive()), self.work, "1.9.0")
        self.assertFalse((self.work / "MHXY").exists())

    def old_install(self):
        u.unpack(BytesIO(self.archive()), self.root, "1.10.0")
        (self.root / "MHXY").rename(self.base / "old")
        for item in (self.base / "old").iterdir():
            item.rename(self.base / item.name)
        (self.base / u.VERSION).write_text("1.9.9")
        (self.base / "my-report.txt").write_text("keep")

    def test_prepare_install(self):
        self.old_install()
        raw = self.archive()
        info = dict(url="fixture", size=len(raw), digest=hashlib.sha256(raw).hexdigest(),
                    number="1.10.0")
        for bad in (raw[:-1], raw[:-1]+b"x", raw+b"x"):
            with patch.object(u, "urlopen", return_value=BytesIO(bad)), self.assertRaises(ValueError):
                u.prepare(self.base, info, Mock())
            self.assertEqual((self.base/u.VERSION).read_text(), "1.9.9")
        with patch.object(u, "urlopen", return_value=BytesIO(raw)):
            staged = u.prepare(self.base, info, Mock())
        start = Mock()
        u.swap(self.base, staged, start)
        start.assert_called_once()
        self.assertEqual((self.base/u.VERSION).read_text(), "1.10.0")
        self.assertEqual((self.base/"my-report.txt").read_text(), "keep")

    def test_update_preserves_four_equipped_items(self):
        from mhxy.gear import Archive, BASE
        self.old_install()
        u.unpack(BytesIO(self.archive()), self.work, "1.10.0")
        profile = self.root / "AppData" / "Roaming"
        with patch.dict("os.environ", APPDATA=str(profile)):
            db = Archive()
            self.assertEqual(db.path, profile / "MHXY" / "gear.db")
            role = db.roles()[0]
            for slot, name, stats in [("武器", "四法青云", "命中+809"),
                                      ("项链", "八卦坠", "灵力+128"),
                                      ("鞋子", "追星踏月", "速度+48"),
                                      ("衣服", "龙骨甲", "防御+249")]:
                db.save(role, BASE, dict(slot=slot, name=name, stats=stats, notes="手动核对"),
                        name.encode())
            before = db.load(role)
            self.assertEqual(len(before[BASE]), 4)
            u.swap(self.base, self.work, Mock())
            restored = Archive()
            self.assertEqual(restored.load(role), before)
            for slot, item in before[BASE].items():
                self.assertEqual(restored.picture(role, BASE, slot), item["name"].encode())

    def test_rollback(self):
        self.old_install()
        u.unpack(BytesIO(self.archive()), self.work, "1.10.0")
        with self.assertRaises(RuntimeError):
            u.swap(self.base, self.work, Mock(side_effect=RuntimeError("failed to restart")))
        self.assertEqual((self.base/u.VERSION).read_text(), "1.9.9")
        self.assertTrue((self.base/u.LAUNCHER).exists())
        self.assertFalse(list((self.work/"backup").iterdir()))

    def test_locked_file(self):
        self.old_install()
        u.unpack(BytesIO(self.archive()), self.work, "1.10.0")
        rename = Path.rename
        def locked(path, dest):
            if path == self.base/u.LAUNCHER:
                raise PermissionError("locked")
            return rename(path, dest)
        with patch.object(Path, "rename", locked), self.assertRaises(PermissionError):
            u.swap(self.base, self.work, Mock())
        self.assertEqual((self.base/u.VERSION).read_text(), "1.9.9")
        self.assertTrue((self.base/"python/pythonw.exe").exists())

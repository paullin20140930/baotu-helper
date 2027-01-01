import unittest

from mhxy import update
from tools.release_notes import notes


class ReleaseNotesTests(unittest.TestCase):
    def test_only_requested_version_in_plain_text(self):
        log = "# 公告\n## 1.7.10\n新版\n## 1.7.1\n- **仓库** 查询\n## 1.7.0\n旧版"
        self.assertEqual(notes(log, "1.7.1"), "• 仓库 查询")
        self.assertIn("暂无", notes(log, "1.7.2"))

    def test_long_release_body_reaches_dialog(self):
        body = "更新说明" * 200 + "最后一条"
        data = {"tag_name": "v1.7.57", "body": body, "assets": [
            {"name": update.ASSET, "digest": "sha256:" + "a"*64, "size": 100}]}
        self.assertEqual(update.release(data, "1.7.56")["notes"], body)

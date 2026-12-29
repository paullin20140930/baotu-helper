import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image

from mhxy.baotu import config
from mhxy.baotu.locations import GOLDEN_LOCATIONS, match_from_texts
from mhxy.baotu.scanner import BaotuScanner
from mhxy.baotu.templates import TemplateStore
from mhxy.ocr import extract_texts


class BaotuTests(unittest.TestCase):
    def test_ocr_formats(self):
        self.assertEqual(extract_texts([[[], "吸血", .98], ("860000", .9)]),
                         ["吸血", "860000"])
        self.assertEqual(extract_texts(None), [])

    def test_locations(self):
        for name in GOLDEN_LOCATIONS:
            self.assertEqual(match_from_texts([name]), name)
        self.assertIsNone(match_from_texts(["123"]))

    def test_template_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(config, "TEMPLATE_DIR", folder):
            pixels = np.ones(config.TEMPLATE_SIZE[::-1], dtype=np.float32)
            path = TemplateStore().learn_template("麒麟山", pixels)
            store = TemplateStore()
            self.assertEqual(store.match_by_template(pixels)[0], "麒麟山")
            store.remove_template("麒麟山", path)
            self.assertFalse(TemplateStore().templates)

    @patch.object(config, "SAVE_FAILED_DEBUG", False)
    def test_scan_and_undo_across_bags(self):
        scanner = BaotuScanner.__new__(BaotuScanner)
        scanner.lock = threading.Lock()
        scanner.last_success_time = 0
        scanner.records, scanner.history = [], []
        scanner.row, scanner.col, scanner.batch = 4, 5, 1
        scanner.templates = Mock()
        image = Image.new("RGB", (340, 175))
        scanner._capture_region = Mock(return_value=(image, image))
        scanner.ocr = Mock(return_value=(None, None))
        scanner.scan_once()
        self.assertEqual(scanner.records, [])
        scanner.ocr.return_value = ([[[], "麒麟山", .99]], None)
        scanner.scan_once()
        self.assertEqual(scanner.get_grouped_maps()["麒麟山"][0]["col"], 5)
        self.assertEqual((scanner.row, scanner.col, scanner.batch), (1, 1, 2))
        scanner.undo_last()
        self.assertEqual(scanner.records, [])
        self.assertEqual((scanner.row, scanner.col, scanner.batch), (4, 5, 1))

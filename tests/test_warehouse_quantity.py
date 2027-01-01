from io import BytesIO
from pathlib import Path
import unittest

from PIL import Image

from mhxy.market.grid import locate
from mhxy.warehouse.quantity import quantity


def png(image):
    data = BytesIO()
    image.save(data, "PNG")
    return data.getvalue()


def badges():
    path = Path(__file__).parent / "fixtures/market/buy/test_img4.png.jpg"
    with Image.open(path) as image:
        panel, _, points = locate(image.convert("RGB"))
    return [panel.crop((x-84, y-23, x-40, y+21)) for x, y in points]


class QuantityTests(unittest.TestCase):
    def test_real_game_counter(self):
        self.assertEqual([quantity(png(c)) for c in badges()],
                         [998, 994, 998, 999, 993, 999, 998, 997, 996, 991])

    def test_partial_badge_without_guessing(self):
        item = badges()[0]
        item.paste("gray", (18, 1, 26, 4))
        self.assertIsNone(quantity(png(item)))

    def test_no_image_and_no_counter(self):
        self.assertIsNone(quantity(None))
        self.assertEqual(quantity(png(Image.new("RGB", (44, 44), "gold"))), 1)

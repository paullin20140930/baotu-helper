import unittest

from PIL import Image, ImageDraw
from mhxy.warehouse.recognition import shape_feature, shape_distance, SHAPE_THRESHOLD


def icon(fill='blue', shift=0, badge=False, sword=False):
    image = Image.new('RGB', (40, 40), (181, 174, 208))
    draw = ImageDraw.Draw(image)
    draw.rectangle((18+shift, 5, 20+shift, 34), 'black')
    if sword:
        draw.rectangle((13, 25, 25, 27), fill)
    else:
        draw.polygon([(20+shift, 5), (34+shift, 12), (20+shift, 19)], fill)
    if badge:
        draw.text((1, 0), '99', fill='white')
    return image


class GroupTests(unittest.TestCase):
    def test_outline(self):
        flag = shape_feature(icon())
        other = shape_feature(icon('yellow', 2, True))
        self.assertLess(shape_distance(flag, other), SHAPE_THRESHOLD)
        self.assertGreater(shape_distance(flag, shape_feature(icon(sword=True))), SHAPE_THRESHOLD)

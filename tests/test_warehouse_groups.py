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


class LearningTests(unittest.TestCase):
    def test_manual_merge_and_rescan(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from mhxy.warehouse.store import Store
        images = [icon(), icon(sword=True)] + [Image.new('RGB', (40, 40), (181,174,208))]*18
        with TemporaryDirectory() as directory:
            path = Path(directory)/'items.db'
            store = Store(path)
            store.save('甲', 1, images)
            ids = [r[0] for r in store.db.execute('SELECT id FROM kinds')]
            self.assertEqual(len(ids), 2)
            store.rename_many(ids, '杂物')
            store.correct('甲', 1, 0, '导标旗')
            store.rename(store.db.execute("SELECT id FROM kinds WHERE name='杂物'").fetchone()[0], '剑')
            store.db.close()
            store = Store(path)
            images[0] = icon('yellow', 1, True)
            store.save('乙', 1, images)
            names = store.db.execute('SELECT name FROM slots JOIN kinds ON kind=id ORDER BY role,slot').fetchall()
            self.assertEqual(names, [('导标旗',), ('剑',)]*2)
            store.db.close()


class NamingTests(unittest.TestCase):
    def test_suggest_family_only(self):
        import io
        from pathlib import Path
        from mhxy.warehouse.catalog import suggest_name, sample_icon
        samples = Path(__file__).parent/'fixtures'/'market'
        for image, expected in [(sample_icon(samples/'sell/test_img2.png.jpg'), '魔兽要诀'),
                                (sample_icon(samples/'buy/test_img5.png.jpg'), '召唤兽内丹'),
                                (icon(), '')]:
            stream = io.BytesIO()
            image.save(stream, 'PNG')
            self.assertEqual(suggest_name(stream.getvalue()), expected)

    def test_market_book_and_orb_are_distinct(self):
        from pathlib import Path
        from mhxy.warehouse.catalog import sample_icon
        samples = Path(__file__).parent/'fixtures'/'market'/'buy'
        book, orb = [shape_feature(sample_icon(samples/f'test_img{i}.png.jpg')) for i in (4, 5)]
        self.assertGreater(shape_distance(book, orb), SHAPE_THRESHOLD)

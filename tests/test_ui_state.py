import tempfile
import unittest
from pathlib import Path
from mhxy.ui_state import UIState

class StateTests(unittest.TestCase):
    def test_roundtrip_and_invalid(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'state.json'
            s = UIState(p)
            s.register('star', lambda: True, lambda v: None, lambda v: type(v) is bool)
            s.register('removed', lambda: 'old', lambda v: None, lambda v: True)
            s.save()
            t = UIState(p)
            restored = []
            t.register('star', lambda: False, restored.append, lambda v: type(v) is bool)
            t.register('removed', lambda: 'new', restored.append, lambda v: v == 'new')
            self.assertEqual(restored, [True])
            t.save()
            self.assertEqual(UIState(p).data['removed'], 'new')
    def test_corrupt(self):
        with tempfile.TemporaryDirectory() as folder:
            p = Path(folder) / 'state.json'
            p.write_text('{')
            self.assertEqual(UIState(p).data, {})

if __name__ == '__main__': unittest.main()

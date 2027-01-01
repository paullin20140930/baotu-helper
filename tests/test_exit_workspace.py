"""Safe desktop geometry and reversible minimization for one-click exit."""
import unittest
from unittest.mock import Mock, patch

from mhxy import game


class ExitDropPointTests(unittest.TestCase):
    def test_finds_gap_when_every_old_point_is_blocked(self):
        area = (0, 0, 1000, 800)
        box, source = (300, 200, 700, 600), (600, 240)
        obstacles = [box, (750, 320, 790, 360), (210, 320, 250, 360),
                     (580, 650, 620, 690), (580, 110, 620, 150)]
        for point in ((770,340), (230,340), (600,670), (600,130)):
            self.assertFalse(game._exit_drop_safe(area, point, obstacles))
        dest = game._exit_drop_point(area, box, source, obstacles)
        self.assertIsNotNone(dest)
        self.assertTrue(game._exit_drop_safe(area, dest, obstacles))

    def test_cannot_drop_on_fully_occupied_desktop(self):
        area = (0, 0, 1000, 800)
        self.assertIsNone(game._exit_drop_point(area, area, (200,40), [area]))

    def test_keeps_safe_original_point_when_available(self):
        box = (300, 200, 700, 600)
        self.assertEqual(game._exit_drop_point((0,0,1000,800), box, (600,240), [box]), (770,340))

    def test_respects_desktop_edges_and_window_margin(self):
        area = (-1000, -500, 0, 500)
        rect = (-600,-100,-400,100)
        for point in [(-1000,0),(-5,0),(-605,0),(-400,0)]:
            self.assertFalse(game._exit_drop_safe(area, point, [rect]))
        dest = game._exit_drop_point(area, rect, (-500,-60), [rect])
        self.assertTrue(game._exit_drop_safe(area,dest,[rect]))


class ExitWorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.user, self.log = Mock(), Mock()
        self.iconic = {3}  # user already minimized this one
        self.user.IsIconic.side_effect = lambda h: h.value in self.iconic
        self.user.IsZoomed.side_effect = lambda h: h.value == 4
        def show(h, cmd):
            if cmd == 7:
                self.iconic.add(h.value)
            else:
                self.iconic.discard(h.value)
            return True
        self.user.ShowWindowAsync.side_effect = show
        for name, kwargs in (("window_pid", {"return_value": 11}),
                             ("identity", {"return_value":"game"}),
                             ("caption", {"return_value":"A"})):
            p = patch.object(game, name, **kwargs)
            self.addCleanup(p.stop)
            p.start()
        self.target = ("game",11,"A")
        self.workspace = game._ExitWorkspace(self.user, {1: self.target},
            {1:self.target, 2:self.target, 3:self.target, 4:self.target,
             5:("other",11,"A")}, "game", self.log)

    def test_minimizes_one_at_a_time_and_restores_only_changed_windows(self):
        self.assertTrue(self.workspace.make_room())
        self.assertEqual(self.iconic, {2,3})
        self.assertTrue(self.workspace.make_room())
        self.assertFalse(self.workspace.make_room())
        self.assertEqual(self.iconic, {2,3,4})
        self.workspace.restore()
        self.assertEqual(self.iconic, {3})
        self.assertEqual([(c.args[0].value,c.args[1]) for c in self.user.ShowWindowAsync.call_args_list],
                         [(2,7),(4,7),(2,9),(4,3)])
        self.user.PostMessageW.assert_not_called()

    def test_does_not_minimize_reused_or_changed_windows(self):
        game.window_pid.side_effect = lambda h: 99 if h == 2 else 11
        game.caption.side_effect = lambda h: "B" if h == 4 else "A"
        self.assertFalse(self.workspace.make_room())
        self.user.ShowWindowAsync.assert_not_called()

    def test_does_not_restore_reused_or_manually_restored_window(self):
        self.workspace.make_room()
        self.workspace.make_room()
        self.iconic.remove(4)  # user restored it already
        game.window_pid.side_effect = lambda h: 99 if h == 2 else 11
        self.workspace.restore()
        self.assertEqual(self.user.ShowWindowAsync.call_count, 2)

    def test_restores_even_if_exit_work_raises(self):
        with patch.object(game.ctypes, "windll", create=True) as dll, \
             patch.object(game, "_ExitWorkspace", return_value=self.workspace), \
             patch.object(game, "_split_exit_window") as split, \
             patch.object(game, "_close_window"), \
             patch.object(game, "_exit_status", side_effect=RuntimeError("test failure")):
            dll.user32 = self.user
            split.side_effect = lambda *a: self.workspace.make_room()
            with self.assertRaisesRegex(RuntimeError, "test failure"):
                game.close_clients({1:self.target}, "game")
        self.assertEqual(self.iconic, {3})

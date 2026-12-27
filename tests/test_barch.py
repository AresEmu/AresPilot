'''Barch strategy: one lap of the village with 22 single drops; no siege machines.'''
import _testenv  # noqa: F401 — must precede the app imports (test log folder)
import random
import unittest
from unittest.mock import Mock, patch

import numpy as np

from app.config import Config
from app.core import strategies as st
from app.core.bot import Bot
from app.core.strategies import BarchStrategy

_SIZES = ((1440, 2560), (1080, 1920), (1600, 2560))


def strategy(size = (1440, 2560)):
    cfg = Config()
    frame = np.zeros(size + (3,), np.uint8)
    cfg.set_target_size_from_frame(frame)
    return BarchStrategy(Mock(), Mock(), cfg, None), frame


def lap_position(s, frame, point):
    '''(distance along the visible lap, distance from it) of the closest lap spot.'''
    best = None
    before = 0.0
    for (p, q, length) in s._visible_lap(frame)[0]:
        (dx, dy) = ((q[0] - p[0]) / length, (q[1] - p[1]) / length)
        along = max(0.0, min(length, (point[0] - p[0]) * dx + (point[1] - p[1]) * dy))
        off = np.hypot(point[0] - p[0] - dx * along, point[1] - p[1] - dy * along)
        if best is None or off < best[1]:
            best = (before + along, off)
        before += length
    return best


class LapTests(unittest.TestCase):

    def tearDown(self):
        strategy()  # Config is a singleton: leave it at 16:9

    def test_points_stay_on_the_clickable_strip(self):
        random.seed(2)
        for size in _SIZES:
            (s, frame) = strategy(size)
            (fh, fw) = size
            tile = s._tile_px()
            for _ in range(200):
                points = s._lap_points(frame, 22, random.randint(*st._BARCH_LAP_TROOPS))
                self.assertEqual(len(points), 22)
                for (x, y) in points:
                    limit = st._EDGE_BOTTOM_Y_FRAC['left' if x < s._diamond_center()[0] else 'right']
                    self.assertTrue(fh * st._EDGE_TOP_Y_FRAC - 1 <= y <= fh * limit + 1, (size, x, y))
                    self.assertTrue(0 < x < fw - 1, (size, x, y))
                    self.assertLessEqual(lap_position(s, frame, (x, y))[1], 0.8 * tile + 2)

    def test_lap_closes_with_the_chosen_number_of_troops(self):
        '''Widest hole along the lap: closed up to 22 troops per lap, a short one past it.'''
        random.seed(4)
        (s, frame) = strategy()
        total = sum(piece[2] for piece in s._visible_lap(frame)[0])
        for lap in range(st._BARCH_LAP_TROOPS[0], st._BARCH_LAP_TROOPS[1] + 1):
            spacing = total / lap
            for _ in range(60):
                d = sorted(lap_position(s, frame, p)[0] for p in s._lap_points(frame, 22, lap))
                holes = [b - a for (a, b) in zip(d, d[1:])] + [d[0] + total - d[-1]]
                missing = max(0, lap - 22)
                self.assertLess(max(holes), (1 + missing + 2 * st._BARCH_SPACING_JITTER) * spacing + s._tile_px() * 2)
                if missing:
                    self.assertGreater(max(holes), (1 + missing - 2 * st._BARCH_SPACING_JITTER) * spacing - s._tile_px() * 2)

    def test_every_attack_differs(self):
        random.seed(6)
        (s, frame) = strategy()
        laps = [s._lap_points(frame, 22, 20) for _ in range(60)]
        self.assertEqual(len({tuple(points) for points in laps}), 60)
        # Starts from all four corners.
        corners = s._visible_lap(frame)[1]
        total = sum(piece[2] for piece in s._visible_lap(frame)[0])
        starts = [lap_position(s, frame, points[0])[0] for points in laps]
        near = {min(range(4), key = lambda i: min(abs(d - corners[i]), total - abs(d - corners[i]))) for d in starts}
        self.assertEqual(near, {0, 1, 2, 3})


@patch('app.core.strategies._DEPLOY_SECONDS', (1.0, 1.0))
class BarchRunTests(unittest.TestCase):

    def test_drops_22_troops_then_heroes_and_spells(self):
        (s, frame) = strategy()
        s.vision.bottom_half_region.return_value = (0, 720, 2560, 720)
        s.vision.find_template.side_effect = lambda f, name, **kw: (430, 1320) if name == 'barch.png' else (None, None)
        s.input.window_service.screenshot.return_value = frame
        with patch.object(s, 'deploy_heroes') as heroes, patch.object(s, 'deploy_spells') as spells:
            self.assertTrue(s.execute(frame))
        heroes.assert_called_once()
        spells.assert_called_once()
        self.assertEqual(s.input.click_at.call_count, 1 + 22)  # the card, then one click per troop
        self.assertEqual(s.input.click_at.call_args_list[0].args, (430, 1320))

    def test_missing_troop_is_reported(self):
        (s, frame) = strategy()
        s.status_callback = Mock()
        s.vision.find_template.return_value = (None, None)
        self.assertFalse(s.execute(frame))
        s.status_callback.assert_called_once_with('Troop barch not found!')

    def test_button_runs_this_strategy(self):
        from app.ui.qt._constants import ATTACK_STRATEGIES, BUILDER_BASE_ATTACK_STRATEGIES
        from app.ui.qt.pages.run import RunPage
        self.assertEqual(set(RunPage._STRATEGY_LABELS), set(ATTACK_STRATEGIES))
        method = ATTACK_STRATEGIES['Barch']
        self.assertNotIn(method, BUILDER_BASE_ATTACK_STRATEGIES.values())
        bot = Mock()
        self.assertIsInstance(Bot._get_strategy(bot, method), BarchStrategy)


class NoSiegeTests(unittest.TestCase):

    def test_siege_machines_are_never_looked_for(self):
        (s, frame) = strategy()
        s.vision.bottom_half_region.return_value = (0, 720, 2560, 720)
        s.vision.find_template.return_value = (None, None)
        s.deploy_heroes(frame, 'left')
        names = {c.args[1] for c in s.vision.find_template.call_args_list}
        self.assertEqual(names, {'queen.png', 'warden.png', 'RC.png', 'king.png', 'prince.png', 'dragonduke.png'})


if __name__ == '__main__':
    unittest.main()

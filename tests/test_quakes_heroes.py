'''After the troops: earthquakes along a diagonal, Duke and Queen at its start, the
other heroes one per side, every ability right after the drop.'''
import _testenv  # noqa: F401 — must precede the app imports (test log folder)
import math
import random
import threading
import time
import unittest
from unittest.mock import Mock, patch

import cv2
import numpy as np

from app.config import Config
from app.core import strategies as st
from app.core.strategies import BarchStrategy, EdragStrategy, TroopSpamStrategy

_SIZES = ((1440, 2560), (1080, 1920), (1600, 2560))
_CARDS = {name: (400 + 150 * i, 1320) for i, name in enumerate(('dragonduke', 'queen', 'RC', 'warden', 'king', 'prince'))}


def strategy(size = (1440, 2560), heroes = _CARDS):
    cfg = Config()
    frame = np.zeros(size + (3,), np.uint8)
    cfg.set_target_size_from_frame(frame)
    vision = Mock()
    vision.find_template.side_effect = lambda f, name, **kw: heroes.get(name[:-4], (None, None))
    s = EdragStrategy(Mock(), vision, cfg, None)
    s.input.window_service.screenshot.return_value = frame
    return s, frame


def clickable(s, frame, point):
    (fh, fw) = frame.shape[:2]
    limit = st._EDGE_BOTTOM_Y_FRAC['left' if point[0] < s._diamond_center()[0] else 'right']
    return 0 < point[0] < fw - 1 and fh * st._EDGE_TOP_Y_FRAC - 1 <= point[1] <= fh * limit + 1


class _Case(unittest.TestCase):
    def tearDown(self):
        strategy()  # Config is a singleton: leave it at 16:9


class QuakeTests(_Case):

    def test_line_runs_along_the_diagonal_from_the_corner(self):
        random.seed(1)
        for size in _SIZES:
            (s, frame) = strategy(size)
            tile = s._tile_px()
            for (corner, other) in (('left', 'right'), ('right', 'left')):
                (a, b) = (s._point(corner), s._point(other))
                length = math.dist(a, b)
                for _ in range(50):
                    points = s._quake_points(frame, corner)
                    self.assertEqual(len(points), 11)
                    along = [((x - a[0]) * (b[0] - a[0]) + (y - a[1]) * (b[1] - a[1])) / length for (x, y) in points]
                    off = [abs((x - a[0]) * (b[1] - a[1]) - (y - a[1]) * (b[0] - a[0])) / length for (x, y) in points]
                    self.assertEqual(along, sorted(along))  # from the start corner to the other
                    self.assertLess(max(off), 0.7 * tile + 2)
                    # First and last well inside the village, the others spread between them.
                    self.assertGreaterEqual(along[0], 0.18 * length - 2)
                    self.assertLessEqual(along[-1], 0.82 * length + 2)
                    self.assertGreater(along[-1] - along[0], 0.58 * length)


    def test_every_spell_varies_both_ways(self):
        random.seed(6)
        (s, frame) = strategy()
        runs = [s._quake_points(frame, 'left') for _ in range(300)]
        for i in range(11):
            (xs, ys) = zip(*(points[i] for points in runs))
            self.assertGreater(max(xs) - min(xs), 40, i)
            self.assertGreater(max(ys) - min(ys), 30, i)
            self.assertLess(max(xs.count(x) for x in xs), 40, i)  # not stuck on one spot


class RedLineTests(_Case):

    def test_single_drops_stay_outside_the_no_deploy_line(self):
        '''Red line of a village built up to its edge, measured on a 2560x1440 capture.'''
        random.seed(8)
        (s, frame) = strategy()
        tile = s._tile_px()
        pieces = s._visible_lap(frame)[0]

        def inside(piece, end, tiles):
            (p, q, length) = piece
            (x, y) = q if end else p
            (nx, ny) = ((q[1] - p[1]) / length, -(q[0] - p[0]) / length)  # clockwise lap: outward
            return (x - nx * tiles * tile, y - ny * tiles * tile)

        red = np.array([(294, 698), inside(pieces[0], 1, 0.7), inside(pieces[1], 0, 0.85), (2298, 698),
                        inside(pieces[2], 1, 0.35), inside(pieces[3], 0, 0.5)], np.float32)
        self.assertGreater(cv2.pointPolygonTest(red, (1280.0, 700.0), False), 0)
        for _ in range(300):
            points = s._lap_points(frame, 22, 20) + s._side_spots(frame)
            points += s._corner_spots(frame, 'left', 2) + s._corner_spots(frame, 'right', 2)
            for p in points:
                self.assertLess(cv2.pointPolygonTest(red, (float(p[0]), float(p[1])), True), -4, p)


class HeroSpotTests(_Case):

    def test_corner_box(self):
        random.seed(2)
        for size in _SIZES:
            (s, frame) = strategy(size)
            tile = s._tile_px()
            for corner in ('left', 'right'):
                for _ in range(100):
                    spots = s._corner_spots(frame, corner, 2)
                    self.assertTrue(all(clickable(s, frame, p) for p in spots), (size, corner, spots))
                    self.assertLess(max(math.dist(p, s._point(corner)) for p in spots), 4 * tile)

    def test_one_spot_per_side(self):
        random.seed(3)
        for size in _SIZES:
            (s, frame) = strategy(size)
            (cx, cy) = (s._diamond_center()[0], s._point('left')[1])
            for _ in range(100):
                spots = s._side_spots(frame)
                self.assertTrue(all(clickable(s, frame, p) for p in spots))
                self.assertEqual({(x < cx, y < cy) for (x, y) in spots}, {(a, b) for a in (True, False) for b in (True, False)})


@patch('app.core.strategies._HERO_ABILITY_PAUSE', 0)
class HeroOrderTests(_Case):

    def _clicks(self, heroes):
        (s, frame) = strategy(heroes = heroes)
        s.deploy_heroes(frame, 'left')
        names = {xy: name for name, xy in heroes.items()}
        return [names.get(c.args[:2], 'map') for c in s.input.click_at.call_args_list]

    def test_duke_and_queen_first_then_the_rest(self):
        clicks = self._clicks(_CARDS)
        self.assertEqual(clicks[:6], ['dragonduke', 'map', 'dragonduke', 'queen', 'map', 'queen'])
        rest = [clicks[i:i + 3] for i in range(6, len(clicks), 3)]
        self.assertTrue(all(hero == ability and spot == 'map' for (hero, spot, ability) in rest))
        self.assertEqual({r[0] for r in rest}, {'RC', 'warden', 'king', 'prince'})

    def test_missing_heroes_are_skipped(self):
        for missing in (('dragonduke',), ('queen',), ('dragonduke', 'queen'), ('king', 'prince')):
            heroes = {k: v for k, v in _CARDS.items() if k not in missing}
            clicks = self._clicks(heroes)
            self.assertEqual(len(clicks), 3 * len(heroes))
            self.assertEqual(set(clicks), set(heroes) | {'map'})
        self.assertEqual(self._clicks({}), [])


class PaceTests(_Case):

    def _live(self, frames):
        '''Strategy with an event handler; every capture takes 40 ms, like the real one.'''
        (s, frame) = strategy()
        s.event_handler = Mock()
        s.event_handler.handle.return_value = False
        frames = iter(frames) if frames else None

        def capture():
            time.sleep(0.04)
            return next(frames, frame) if frames else frame
        s.input.window_service.screenshot.side_effect = capture
        return s, frame

    def test_taps_keep_a_steady_pace(self):
        (s, frame) = self._live(None)
        times = []
        s.input.click_at.side_effect = lambda *a: times.append(time.monotonic())
        s._tap_round('barch.png', [(i, i) for i in range(22)], 0.07)
        self.assertEqual(len(times), 22)
        self.assertLess(times[-1] - times[0], 22 * 0.07 + 0.25)  # captures do not add up
        self.assertLess(max(b - a for a, b in zip(times, times[1:])), 0.16)

    def test_taps_swallowed_by_the_reward_are_done_again(self):
        (s, frame) = self._live(None)
        s.event_handler.handle.side_effect = [True] + [False] * 50
        s.vision.find_template.side_effect = lambda *a, **kw: (430, 1320)
        points = [(i, i) for i in range(11)]
        s._tap_round('earthquake.png', points, 0.07)
        taps = [c.args for c in s.input.click_at.call_args_list]
        self.assertEqual(taps[:11], points)
        self.assertTrue(1 <= len(taps) - 11 <= 5)
        self.assertEqual(taps[11:], points[:len(taps) - 11])

    def test_one_more_round_only_when_the_card_is_not_empty(self):
        full = np.zeros((1440, 2560, 3), np.uint8)
        full[1290:1350, 400:460] = (40, 200, 60)
        empty = np.zeros_like(full)
        empty[1290:1350, 400:460] = 120
        for (after, taps) in ((empty, 1 + 5), (full, 1 + 5 + 5)):
            (s, _frame) = self._live([after] * 9)
            s._tap_all(full, 'barch.png', (430, 1320), [(i, i) for i in range(5)], 0.01)
            self.assertEqual(s.input.click_at.call_count, taps)

    def test_abilities_do_not_hold_up_the_next_hero(self):
        (s, frame) = self._live(None)
        names = {xy: name for name, xy in _CARDS.items()}
        (drops, abilities) = ({}, {})

        def click(x, y):
            if (x, y) in names:
                seen = drops if names[(x, y)] not in drops else abilities
                seen[names[(x, y)]] = time.monotonic()
        s.input.click_at.side_effect = click
        started = time.monotonic()
        s.deploy_heroes(frame, 'left')
        self.assertEqual(set(abilities), set(_CARDS))
        self.assertLess(time.monotonic() - started, 3.0)  # six heroes
        for name in _CARDS:
            self.assertTrue(st._HERO_ABILITY_PAUSE <= abilities[name] - drops[name] < 1.0, name)

    def test_stop_interrupts_the_taps(self):
        (s, _frame) = strategy()
        s.stop_event = threading.Event()
        s.stop_event.set()
        with self.assertRaises(InterruptedError):
            s._tap_round('barch.png', [(1, 1)] * 20, 0.07)
        self.assertLessEqual(s.input.click_at.call_count, 1)


class _WindowRun:

    def _run(self, seconds, heroes = _CARDS, kind = BarchStrategy):
        '''Whole deployment with a forced length; captures take 40 ms. Returns the taps' times.'''
        (base, frame) = strategy()
        cards = dict(heroes, barch = (430, 1320), valkyrie = (430, 1320), earthquake = (300, 1320))
        vision = Mock()
        vision.find_template.side_effect = lambda f, name, **kw: cards.get(name[:-4], (None, None))
        args = (Mock(), vision, base.config, None)
        s = kind(*args) if kind is BarchStrategy else kind(*args, 'valkyrie', 0.1)
        s.event_handler = Mock()
        s.event_handler.handle.return_value = False
        s.input.window_service.screenshot.side_effect = lambda: (time.sleep(0.04), frame)[1]
        times = []
        s.input.click_at.side_effect = lambda *a: times.append(time.monotonic())
        with patch.object(st, '_DEPLOY_SECONDS', (seconds, seconds)), patch.object(st, '_DEPLOY_JITTER', 0):
            self.assertTrue(s.execute(frame))
        return times


class DeployWindowTests(_WindowRun, _Case):

    def test_every_attack_draws_its_own_length(self):
        random.seed(3)
        (s, frame) = strategy()
        totals = []
        for _ in range(3000):
            s._plan_pace(frame)
            totals.append(s._pace_total)
        self.assertGreaterEqual(min(totals), 5.5 * 0.875)
        self.assertLessEqual(max(totals), 7.5 * 1.25)
        self.assertLess(min(totals), 4.95)
        self.assertGreater(max(totals), 8.8)
        self.assertGreater(len({round(t, 2) for t in totals}), 300)

    def test_six_heroes_in_the_middle_of_the_window(self):
        times = self._run(7.0)
        self.assertEqual(len(times), 1 + 22 + 1 + 11 + 3 * 6)
        self.assertAlmostEqual(times[-1] - times[0], 7.0, delta = 0.5)

    def test_dragged_troops_keep_their_time(self):
        (s, frame) = strategy()
        with patch.object(st, '_DEPLOY_SECONDS', (5, 5)), patch.object(st, '_DEPLOY_JITTER', 0):
            s._plan_pace(frame, dragged = True)
        self.assertNotIn('troops', s._pace_weights)
        self.assertTrue(2 < s._pace_total < 4)


class DeployWindowEndsTests(_WindowRun, _Case):

    def test_longest(self):
        times = self._run(9.4, heroes = {'warden': (850, 1320)})
        self.assertAlmostEqual(times[-1] - times[0], 9.4, delta = 0.5)

    def test_shortest_with_three_heroes(self):
        times = self._run(4.8, heroes = {k: _CARDS[k] for k in ('dragonduke', 'RC', 'warden')})
        self.assertAlmostEqual(times[-1] - times[0], 4.8, delta = 0.5)


@patch('app.core.strategies._DEPLOY_SECONDS', (1.0, 1.0))
class AttackOrderTests(_Case):

    def test_troops_then_quakes_then_heroes_in_every_strategy(self):
        for kind in ('spam', 'edrag', 'barch'):
            (base, frame) = strategy()
            args = (Mock(), Mock(), base.config, None)
            s = TroopSpamStrategy(*args, 'valkyrie', 5) if kind == 'spam' else EdragStrategy(*args) if kind == 'edrag' else BarchStrategy(*args)
            s.input.window_service.screenshot.return_value = frame
            troop = s.troop_name + '.png'
            s.vision.find_template.side_effect = lambda f, name, **kw: (430, 1320) if name == troop else (None, None)
            order = []
            s.input.drag_path.side_effect = lambda *a, **kw: order.append('troops')
            s.input.click_at.side_effect = lambda *a, **kw: order.append('troops')
            with patch.object(s, 'deploy_spells', side_effect = lambda f, c: order.append(('quakes', c))), \
                    patch.object(s, 'deploy_heroes', side_effect = lambda f, c: order.append(('heroes', c))):
                self.assertTrue(s.execute(frame))
            self.assertEqual(set(order[:-2]), {'troops'}, kind)
            self.assertEqual([o[0] for o in order[-2:]], ['quakes', 'heroes'], kind)
            self.assertEqual(order[-1][1], order[-2][1], kind)  # same corner for both

    def test_starts_only_from_left_or_right(self):
        random.seed(5)
        (s, _frame) = strategy(heroes = {})
        with patch.object(s, 'deploy_spells') as spells, patch.object(s, 'deploy_heroes'):
            for _ in range(60):
                s._finish_attack(None)
        self.assertEqual({c.args[1] for c in spells.call_args_list}, {'left', 'right'})


if __name__ == '__main__':
    unittest.main()

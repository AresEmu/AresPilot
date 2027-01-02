'''"Stop when gold and elixir reach": the run ends at the loot limit or with full storages.'''
import _testenv  # noqa: F401 — must precede the app imports (test log folder)
import os
import tempfile
import unittest
from unittest.mock import Mock, patch
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtWidgets import QApplication
from app.core.bot import Bot
from app.core.upgrader import MODE_MAXER, MODE_OFF
from app.ui.qt.pages import run as run_page
from test_game_launcher import FakeController

M = 1000000


class LimitTests(unittest.TestCase):

    def reached(self, limit, now, before = None, stable = 'same'):
        bot = Bot.__new__(Bot)
        bot._stop_at_loot = limit
        bot.window = Mock()
        bot._update_config_size = Mock()
        bot._status_callback = Mock()
        bot._read_hud_triplet_stable = Mock(return_value = now if stable == 'same' else stable)
        with patch('app.core.bot.read_hud_triplet', return_value = now):
            result = bot._loot_limit_reached(before)
        self.assertEqual(bot._status_callback.called, result)
        self.assertEqual(getattr(bot, '_end_reason', None) is not None, result)
        return result

    def test_off_never_ends_the_run(self):
        self.assertFalse(self.reached(None, (27 * M, 27 * M, 1), (27 * M, 27 * M, 1)))

    def test_both_have_to_reach_the_limit(self):
        self.assertTrue(self.reached(25 * M, (25 * M, 26 * M, 1)))
        self.assertFalse(self.reached(25 * M, (27 * M, 24 * M, 1)))
        self.assertFalse(self.reached(25 * M, (24 * M, 27 * M, 1)))

    def test_full_storages_are_unchanged_after_an_attack(self):
        full = (27 * M, 27 * M, 439655)
        self.assertTrue(self.reached(0, full, full))
        self.assertFalse(self.reached(0, full, (27 * M, 26 * M, 439655)))  # elixir still had room
        self.assertFalse(self.reached(0, full))  # no attack to compare with

    def test_limit_above_the_storages_still_ends_when_full(self):
        full = (27 * M, 27 * M, 439655)
        self.assertTrue(self.reached(40 * M, full, full))

    def test_a_single_misread_does_not_end_the_run(self):
        self.assertFalse(self.reached(25 * M, (72 * M, 71 * M, 1), stable = (7 * M, 7 * M, 1)))
        self.assertFalse(self.reached(25 * M, (26 * M, 26 * M, 1), stable = None))
        self.assertFalse(self.reached(25 * M, None))


class SpendFirstTests(unittest.TestCase):

    def reached(self, loot, costs, limit = 25 * M, mode = MODE_MAXER, before = None, collecting = False):
        '''Auto upgrade starts one upgrade per pass, each paying the next of ``costs``.'''
        bot = Bot.__new__(Bot)
        for name in ('window', '_update_config_size', '_status_callback'):
            setattr(bot, name, Mock())
        bot.stop_event = Mock()
        bot.stop_event.is_set.return_value = False
        (bot._stop_at_loot, bot._auto_upgrade_mode) = (limit, mode)
        (village, costs) = ({'loot': loot}, list(costs))
        passes = [Mock(pick = None, collecting = True)] if collecting else []

        def upgrade(force = False):
            self.assertTrue(force)
            if passes:
                return passes.pop()
            if not costs:
                return Mock(pick = None, collecting = False)
            (gold, elixir, dark) = village['loot']
            cost = costs.pop(0)
            village['loot'] = (gold - cost, elixir - cost, dark)
            return Mock(collecting = False)
        bot._maybe_auto_upgrade = Mock(side_effect = upgrade)
        bot._read_hud_triplet_stable = Mock(side_effect = lambda: village['loot'])
        with patch('app.core.bot.read_hud_triplet', side_effect = lambda _f: village['loot']):
            result = bot._loot_limit_reached(before)
        self.passes = bot._maybe_auto_upgrade.call_count
        self.assertEqual(bot._status_callback.called, result)
        return result

    def test_the_run_goes_on_when_upgrades_take_enough(self):
        self.assertFalse(self.reached((27 * M, 27 * M, 1), [1 * M, 1 * M, 2 * M]))
        self.assertFalse(self.reached((27 * M, 27 * M, 1), [3 * M], collecting = True))
        full = (27 * M, 27 * M, 1)
        self.assertFalse(self.reached(full, [1 * M], limit = 0, before = full))

    def test_ends_when_nothing_more_can_start(self):
        self.assertTrue(self.reached((27 * M, 27 * M, 1), []))
        self.assertEqual(self.passes, 1)
        self.assertTrue(self.reached((27 * M, 27 * M, 1), [1 * M]))
        self.assertTrue(self.reached((27 * M, 27 * M, 1), [1000] * 50))
        self.assertEqual(self.passes, 5)

    def test_no_upgrades_when_off_or_below_the_limit(self):
        self.assertTrue(self.reached((27 * M, 27 * M, 1), [9 * M], mode = MODE_OFF))
        self.assertEqual(self.passes, 0)
        self.assertFalse(self.reached((20 * M, 20 * M, 1), [9 * M]))
        self.assertEqual(self.passes, 0)


class LoopTests(unittest.TestCase):
    '''The real Home Village loop, with the village's loot moved by each attack and wall round.'''

    def run_loop(self, loot, limit, gains = (), walls = None, attack_done = True, max_attacks = 6, **kw):
        bot = Bot.__new__(Bot)
        for name in ('config', 'window', 'vision', 'input', '_update_config_size', '_scroll_point', '_maybe_auto_upgrade',
                     '_maybe_idle', '_return_home', '_home_screen_recovery', '_multi_run_collect_home_village_resources'):
            setattr(bot, name, Mock())
        bot._scroll_point.return_value = (1, 1)
        bot.config.get_point.return_value = (1, 1)
        bot.stop_event = Mock()
        bot.stop_event.is_set.return_value = False
        bot.stop_event.wait.return_value = False
        bot._is_star_bonus_claimed = Mock(return_value = False)
        bot._break_between_attacks = Mock(side_effect = lambda *_a: self.attacks >= max_attacks)
        bot._stop_at_loot = limit
        bot._attacks_done = 0
        bot._loot_prev_resources = None
        bot._end_reason = 'from the account before'
        self.bot = bot
        self.attacks = 0
        village = {'loot': loot}
        gains = iter(gains)

        def attack(*_a):
            self.attacks += 1
            bot._loot_prev_resources = village['loot']
            village['loot'] = tuple(min(27 * M, v + next(gains, 0)) for v in village['loot'][:2]) + (1,)
            bot._attacks_done += attack_done

        def spend(_on):
            # Like the real wall round: takes its own loot snapshot first.
            if walls and min(village['loot'][:2]) >= walls:
                bot._loot_prev_resources = village['loot']
                village['loot'] = (1 * M, 1 * M, 1)

        bot._find_match_and_attack = Mock(side_effect = attack)
        bot._maybe_upgrade_walls = Mock(side_effect = spend)
        bot._read_hud_triplet_stable = Mock(side_effect = lambda: village['loot'])
        with patch('app.core.bot.read_hud_triplet', side_effect = lambda _f: village['loot']):
            bot._run_loop(6, 0, **kw)
        return self.attacks

    def test_stops_at_the_limit(self):
        self.assertEqual(self.run_loop((23 * M, 23 * M, 1), 25 * M, [M] * 20), 2)

    def test_does_not_attack_when_already_over_the_limit(self):
        self.assertEqual(self.run_loop((26 * M, 26 * M, 1), 25 * M), 0)

    def test_full_storages_cost_one_attack(self):
        self.assertEqual(self.run_loop((27 * M, 27 * M, 1), 0), 1)

    def test_walls_spend_before_the_check(self):
        self.assertEqual(self.run_loop((24 * M, 24 * M, 1), 25 * M, [M] * 20, walls = 25 * M), 6)
        self.assertEqual(self.run_loop((20 * M, 20 * M, 1), 0, [M] * 20, walls = 21 * M), 6)

    def test_attack_that_did_not_happen_is_not_full_storages(self):
        self.assertEqual(self.run_loop((5 * M, 5 * M, 1), 0, attack_done = False), 6)

    def test_star_bonus_and_ranked_go_on(self):
        full = (27 * M, 27 * M, 1)
        self.assertEqual(self.run_loop(full, 25 * M, star_bonus = True), 6)
        self.assertEqual(self.run_loop(full, 25 * M, ranked_fill = True), 6)

    def test_off_keeps_attacking(self):
        self.assertEqual(self.run_loop((27 * M, 27 * M, 1), None), 6)
        self.assertIsNone(self.bot._end_reason)


class RunPageTests(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        ini = os.path.join(folder.name, 'ui.ini')
        # Never the user's real settings.
        self.enterContext(patch.object(run_page, 'QSettings', lambda *_a: QSettings(ini, QSettings.Format.IniFormat)))
        self.enterContext(patch.object(run_page, 'check_game_window_aspect_for_start', return_value = True))

    def page(self):
        controller = FakeController()
        controller.start = Mock()
        page = run_page.RunPage(controller, Mock())
        self.addCleanup(page.deleteLater)
        return page, controller

    def test_choice_reaches_the_bot_and_is_remembered(self):
        (page, controller) = self.page()
        self.assertFalse(page._stop_at_loot_m.isEnabled())
        self.assertEqual(page._stop_at_loot_m.text(), 'Full')
        page.start_bot()
        self.assertIsNone(controller.start.call_args.kwargs['stop_at_loot'])
        page._stop_at_loot.setChecked(True)
        self.assertTrue(page._stop_at_loot_m.isEnabled())
        page.start_bot()
        self.assertEqual(controller.start.call_args.kwargs['stop_at_loot'], 0)
        page._stop_at_loot_m.setValue(25)
        page.start_bot()
        self.assertEqual(controller.start.call_args.kwargs['stop_at_loot'], 25 * M)
        (again, _controller) = self.page()
        self.assertTrue(again._stop_at_loot.isChecked())
        self.assertEqual(again._stop_at_loot_m.value(), 25)

    def test_scrolling_the_page_does_not_change_it(self):
        (page, _controller) = self.page()
        page._stop_at_loot.setChecked(True)
        spin = page._stop_at_loot_m
        spin.setValue(25)
        wheel = lambda: QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, -120), Qt.MouseButton.NoButton,
                                    Qt.KeyboardModifier.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
        QApplication.sendEvent(spin, wheel())
        self.assertEqual(spin.value(), 25)
        with patch.object(spin, 'hasFocus', return_value = True):
            QApplication.sendEvent(spin, wheel())
        self.assertEqual(spin.value(), 24)

    def test_last_session_says_why_it_ended(self):
        (page, _controller) = self.page()
        page._on_run_summary({'village': 'home', 'reason': 'storages full'})
        self.assertTrue(page._last_note.text().endswith('storages full'))
        page._on_run_summary({'village': 'home', 'reason': None})
        self.assertNotIn('—', page._last_note.text())

    def test_builder_base_ignores_it(self):
        (page, controller) = self.page()
        page._stop_at_loot.setChecked(True)
        page._check_by_text(page._village_group, 'Builder Base')
        page.start_bot()
        self.assertIsNone(controller.start.call_args.kwargs['stop_at_loot'])


if __name__ == '__main__':
    unittest.main()

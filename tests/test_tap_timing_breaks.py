'''Tap length, reaction time before a click on something seen, breaks between attacks.'''
import _testenv  # noqa: F401 — must precede the app imports (test log folder)
import random
import time
import unittest
from unittest.mock import Mock, patch

from app.core import bot as bot_module
from app.core.battle_rewards import BattleRewards
from app.core.bot import Bot
from app.services import input as input_module
from app.services.input import InputService
from app.services.window import WM_LBUTTONDOWN, WM_LBUTTONUP


class TapTests(unittest.TestCase):

    def setUp(self):
        '''An InputService whose button messages and sleeps land in ``self.events``.'''
        self.events = []
        self.input = InputService.__new__(InputService)
        self.input.stop_event = None
        self.input.window_service = Mock(hwnd = 1)
        self.input.window_service.get_outer_pixel_size.return_value = (2560, 1440)
        self.input.user32 = Mock()
        names = {WM_LBUTTONDOWN: 'down', WM_LBUTTONUP: 'up'}
        self.input.user32.SendMessageW.side_effect = lambda hwnd, msg, *a: self.events.append(names[msg])
        p = patch.object(input_module.time, 'sleep', side_effect = self.events.append)
        p.start()
        self.addCleanup(p.stop)

    def test_button_is_held(self):
        holds = []
        for _ in range(300):
            self.events.clear()
            self.input._inject_click(100, 100)
            (down, hold, up) = self.events
            self.assertEqual((down, up), ('down', 'up'))
            holds.append(hold)
        self.assertTrue(all(0.04 <= h <= 0.13 for h in holds))
        self.assertGreater(max(holds) - min(holds), 0.07)

    def test_click_on_something_seen_waits_first(self):
        for _ in range(100):
            self.events.clear()
            self.input.click(100, 100, pause = 0.3)
            (reaction, down, hold, up, _pause) = self.events
            self.assertEqual((down, up), ('down', 'up'))
            self.assertTrue(0.15 <= reaction <= 0.5)
            self.assertTrue(0.04 <= hold <= 0.13)

    def test_empty_ground_tap_has_no_reaction_time(self):
        self.input.click(100, 100, pause = 0.3, react = False)
        self.assertEqual(self.events[0], 'down')
        self.assertEqual(len(self.events), 4)  # down, hold, up, pause

    def test_troop_placement_taps_add_no_time(self):
        self.input.click_at(100, 100)
        self.assertEqual(self.events, ['down', 'up'])
        self.events.clear()
        self.input.click(100, 100, pause = 0.2, rand = False)
        self.assertEqual(self.events[:2], ['down', 'up'])
        self.assertEqual(len(self.events), 3)  # only its own pause after

    def test_reward_card_waits_and_is_held(self):
        BattleRewards(Mock(), self.input, Mock())._click_right_card(Mock(shape = (1440, 2560, 3)))
        (reaction, down, hold, up) = self.events
        self.assertEqual((down, up), ('down', 'up'))
        self.assertTrue(0.15 <= reaction <= 0.5)
        self.assertTrue(0.04 <= hold <= 0.13)


class BreakTests(unittest.TestCase):

    def bot(self):
        bot = Bot.__new__(Bot)
        bot.stop_event = Mock()
        bot.stop_event.is_set.return_value = False
        bot.stop_event.wait.return_value = False
        return bot

    def test_long_breaks_follow_the_run_length(self):
        unlimited = bot_module._LONG_BREAK_UNLIMITED_SPAN
        for (duration, span, expected) in ((300, 300, {0}), (599, 599, {0}), (600, 600, {0, 1}), (900, 900, {0, 1}), (1799, 1799, {0, 1}),
                                           (1800, 1800, {1, 2}), (3599, 3599, {1, 2}), (3600, 3600, {1, 2, 3}), (36000, 36000, {1, 2, 3}), (0, unlimited, {1, 2, 3})):
            counts = set()
            for _ in range(200):
                now = time.time()
                breaks = Bot._plan_long_breaks(duration)
                counts.add(len(breaks))
                self.assertEqual(breaks, sorted(breaks))
                for (when, seconds) in breaks:
                    self.assertTrue(40 <= seconds <= 120)
                    self.assertTrue(now < when < now + span)
            self.assertEqual(counts, expected, duration)

    def test_short_break_chance_and_length(self):
        random.seed(11)
        bot = self.bot()
        for _ in range(5000):
            self.assertFalse(bot._break_between_attacks([], None))
        waits = [c.args[0] for c in bot.stop_event.wait.call_args_list]
        self.assertTrue(0.065 < len(waits) / 5000 < 0.095)
        self.assertTrue(all(3 <= w <= 10 for w in waits))

    @patch('app.core.bot.random.random', return_value = 0.99)
    def test_long_break_is_taken_once_when_due(self, _random):
        bot = self.bot()
        now = time.time()
        breaks = [(now - 1, 60), (now + 1000, 70)]
        bot._break_between_attacks(breaks, None)
        bot._break_between_attacks(breaks, None)
        bot.stop_event.wait.assert_called_once_with(60)
        self.assertEqual(len(breaks), 1)

    def test_break_is_skipped_when_the_run_would_end_during_it(self):
        bot = self.bot()
        now = time.time()
        self.assertFalse(bot._break_between_attacks([(now - 1, 60)], now + 30))
        bot.stop_event.wait.assert_not_called()

    def test_stop_during_a_break_is_reported(self):
        bot = self.bot()
        bot.stop_event.wait.return_value = True
        self.assertTrue(bot._break_between_attacks([(time.time() - 1, 60)], None))

    def _loop_bot(self):
        bot = self.bot()
        for name in ('config', 'window', 'vision', 'input', '_update_config_size', '_scroll_point', '_maybe_upgrade_walls',
                     '_maybe_auto_upgrade', '_maybe_idle', '_return_home', '_home_screen_recovery', '_find_match_and_attack',
                     '_bb_dismiss_star_bonus', '_maybe_upgrade_bb_walls', '_deploy_bb_baby_dragons',
                     '_bb_end_battle_and_return_home', '_bb_collect_elixir_cart_after_attack'):
            setattr(bot, name, Mock())
        bot._scroll_point.return_value = (1, 1)
        bot.config.get_point.return_value = (1, 1)
        bot._find_match_and_attack.return_value = None
        bot._wait_for_image = Mock(return_value = (1, 1))
        bot._loot_prioritise = 'both'
        bot._break_between_attacks = Mock(side_effect = [False, False, True])
        return bot

    def test_home_village_loop_breaks_after_each_attack_and_stops(self):
        bot = self._loop_bot()
        bot._run_loop(6, 0)
        self.assertEqual(bot._find_match_and_attack.call_count, 3)

    def test_builder_base_loop_breaks_after_each_attack_and_stops(self):
        bot = self._loop_bot()
        bot._run_builder_base_loop(0)
        self.assertEqual(bot._deploy_bb_baby_dragons.call_count, 3)


if __name__ == '__main__':
    unittest.main()

import unittest
from unittest.mock import Mock, patch

import numpy as np

from bot_engine import BotStats, DaoRongBot
from dragon_bag import Bag, read_page, scan_bag


class BagTests(unittest.TestCase):
    def test_invalid_frame_is_not_empty_space(self):
        for frame in (None, np.zeros((720, 1280, 3), np.uint8), np.zeros((12, 30, 3))):
            self.assertIsNone(read_page(frame))

    def test_stop_before_next_tap_even_if_autostop_disabled(self):
        for free in (0, 1, 2, 3, 14):
            bot = DaoRongBot.__new__(DaoRongBot)
            bot.config = {}
            bot.stats = BotStats()
            bot.bag = Bag(72-free, 72)
            bot.should_stop = Mock(return_value=False)
            bot._pause_event = Mock()
            bot._pause_event.is_set.return_value = False
            bot._trigger_alert_and_pause = Mock()
            for _ in range(max(0, free-2)):
                self.assertTrue(bot._can_request_breed())
                bot.stats.requests += 1
            self.assertFalse(bot._can_request_breed())
            bot._trigger_alert_and_pause.assert_called_once()

    @patch("dragon_bag.sleep")
    @patch("dragon_bag.read_page", side_effect=lambda frame: frame)
    def test_locked_page_and_stale_frame(self, _, delay):
        frames = []
        slots = ["used"] * 58 + ["free"] * 14 + ["locked"] * 12
        for n in range(7):
            frames.extend([(n+1, slots[n*12:n*12+12])] * 3)
        adb = Mock()
        adb.capture_screen.side_effect = frames
        self.assertEqual(scan_bag(adb, "test", close=True), Bag(58, 72))
        self.assertEqual([c.args[1:] for c in adb.tap.call_args_list],
                         [(1025, 615)] * 6 + [(1175, 144)])

    @patch("dragon_bag.sleep")
    @patch("dragon_bag.read_page", return_value=(1, ["free"] * 12))
    def test_stuck_page_aborts_without_extra_taps(self, _, delay):
        adb = Mock()
        with self.assertRaises(ValueError):
            scan_bag(adb, "test")
        adb.tap.assert_called_once_with("test", 1025, 615, jitter_px=0)

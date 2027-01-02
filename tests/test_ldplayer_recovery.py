import queue
from pathlib import Path
import subprocess
import threading
import unittest
from unittest.mock import Mock, patch

import numpy as np

from adb_controller import AdbController, AdbInputUncertain
from bot_engine import BotState, BotStats, DaoRongBot
from main import DaoRongStudioV10
from vision import AdbFrameUnavailable, VisionEngine, WindowRect


class DisplayRecovery(unittest.TestCase):
    def setUp(self):
        b = self.bot = object.__new__(DaoRongBot)
        b.config = {"bot_mode": "breed_only"}
        b.stats = BotStats()
        b.log, b.on_stats, b.vision = Mock(), Mock(), Mock()
        b._stop_event = Mock()
        b._stop_event.is_set.return_value = False
        b._stop_event.wait.return_value = False
        b._pause_event = threading.Event()
        b._pending_dust = None
        b._cached_result_frame = object()
        b._cached_result_btns = {"btn_sell.png": (4, 8)}
        b._pre_identified = object()
        b.on_alert = None

    def frozen(self):
        b = self.bot
        b._need_restart = b._need_rescan = False
        b._wd_last_change_ts = b._wd_last_check = -1000
        b._wd_last_frame = np.random.default_rng(15).integers(0, 255, (90,160,3), dtype=np.uint8)
        b.vision.watchdog_thumbnail.return_value = b._wd_last_frame
        b.vision.capture_window.return_value = (b._wd_last_frame, None)
        b._watchdog_check_and_relaunch = Mock(return_value=False)
        return b

    def test_thaw_rescans_without_relaunch(self):
        b = self.frozen()
        b.vision.capture_window.side_effect = [(b._wd_last_frame, None), (255-b._wd_last_frame, None)]
        b._check_watchdog(BotState.SELECT_PARENTS)
        self.assertTrue(b._need_rescan)
        self.assertEqual(b.stats.recoveries, 1)
        b._watchdog_check_and_relaunch.assert_not_called()

    def test_persistent_freeze_is_bounded(self):
        b = self.frozen()
        b._check_watchdog(BotState.OPEN_BREED)
        self.assertEqual(b.vision.capture_window.call_count, 3)
        self.assertTrue(b.is_paused)

    def test_no_relaunch_while_processing(self):
        b = self.frozen()
        b._check_watchdog(BotState.WAIT_BREED_RESULT)
        b.vision.watchdog_thumbnail.assert_not_called()
        b._check_watchdog(BotState.CLASSIFY_AND_ACT)
        self.assertTrue(b.is_paused)
        b._watchdog_check_and_relaunch.assert_not_called()

    def test_transient_loss_discards_click_coordinates_and_rescans(self):
        self.bot.vision.capture_window.side_effect = [AdbFrameUnavailable(), object()]
        self.bot._recover_display(BotState.WAIT_BREED_RESULT)
        self.assertFalse(self.bot.is_paused)
        self.assertTrue(self.bot._need_rescan)
        self.assertEqual(self.bot._cached_result_btns, {})
        self.assertIsNone(self.bot._cached_result_frame)
        self.assertIsNone(self.bot._pre_identified)
        self.assertEqual(self.bot.stats.recoveries, 1)

    def test_permanent_outage_has_bounded_retries(self):
        self.bot.vision.capture_window.side_effect = AdbFrameUnavailable()
        self.bot._recover_display(BotState.OPEN_BREED)
        self.assertEqual([c.args[0] for c in self.bot._stop_event.wait.call_args_list], [2, 4, 8, 16, 30])
        self.assertTrue(self.bot.is_paused)

    def test_stop_cancels_backoff(self):
        self.bot._stop_event.wait.return_value = True
        self.bot._recover_display(BotState.OPEN_BREED)
        self.bot.vision.capture_window.assert_not_called()

    def test_uncertain_result_pauses_without_replaying(self):
        for state in (BotState.DUST_MATERIALS, BotState.CLASSIFY_AND_ACT):
            self.bot._pause_event.clear()
            self.bot._recover_display(state)
            self.assertTrue(self.bot.is_paused)
        self.bot.vision.capture_window.assert_not_called()

    def test_breed_only_never_enters_dust(self):
        self.assertEqual(self.bot._step_dust_materials(), BotState.OPEN_BREED)
        self.assertTrue(self.bot.is_paused)


class AdbTransport(unittest.TestCase):
    @patch("vision.mss", None)
    def test_eco_sample_is_used_only_for_liveness(self):
        adb = Mock()
        adb.capture_screen.return_value = np.zeros((720,1280,3), np.uint8)
        v = VisionEngine(adb=adb, adb_serial="test")
        v.economy_mode = True
        with patch("vision.time.monotonic", return_value=12) as now:
            v.capture_window()
            self.assertEqual(v.watchdog_thumbnail().shape, (90,160,3))
            self.assertEqual(adb.capture_screen.call_count, 1)
            v.capture_window()
            now.return_value = 15
            v.watchdog_thumbnail()
            self.assertEqual(adb.capture_screen.call_count, 3)

    @patch("vision.mss", None)
    def test_eco_retained_pixel_budget(self):
        v = VisionEngine()
        v.economy_mode = True
        for i in range(10):
            image = np.zeros((720,1280,3), np.uint8)
            v._cache_image(v._template_cache, i, (0, image))
            v._cache_scaled(i, image)
        self.assertEqual(list(v._template_cache), [7,8,9])
        self.assertEqual(list(v._scaled_cache), [7,8,9])
        v.clear_cache()
        self.assertFalse(v._scaled_cache or v._template_cache)

    def test_missing_ack_does_not_send_a_second_tap(self):
        adb = AdbController()
        adb.find_adb_executable = Mock(return_value="adb.exe")
        adb._run = Mock()
        pipe, replies = Mock(), Mock()
        pipe.poll.return_value = None
        replies.empty.return_value = True
        replies.get.side_effect = queue.Empty()
        adb._shell_pipes["device"] = (pipe, replies, threading.Lock())
        with self.assertRaises(AdbInputUncertain):
            adb.tap("device", 22, 33)
        self.assertEqual(pipe.stdin.write.call_count, 1)
        adb._run.assert_not_called()
        self.assertNotIn("device", adb._shell_pipes)

    def test_swipe_timeout_is_not_replayed(self):
        adb = AdbController()
        adb._run = Mock(side_effect=subprocess.TimeoutExpired("adb", 9))
        with self.assertRaises(AdbInputUncertain):
            adb.swipe("device", 2, 3, 10, 11)
        self.assertEqual(adb._run.call_count, 1)

    def test_economy_search_returns_full_frame_coordinates(self):
        engine = VisionEngine(adb=Mock(), adb_serial="offline", auto_scale=False)
        engine.economy_mode = True
        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        sample = np.random.default_rng(1).integers(0, 256, (24, 40, 3), dtype=np.uint8)
        image[360:384, 555:595] = sample
        with patch.object(engine, "_load_template", return_value=sample):
            result = engine.find_template(Path("ui/btn_keep.png"), screen_bgr=image, rect=WindowRect(0, 0, 1280, 720))
        self.assertTrue(result.found)
        self.assertEqual((result.x, result.y), (575, 372))

    @patch("main.available_ram_gib", return_value=1.0)
    @patch("main.messagebox.askyesno", return_value=False)
    def test_memory_warning_does_not_block_one_device(self, confirm, ram):
        self.assertTrue(DaoRongStudioV10._confirm_memory(None, 1))
        self.assertFalse(DaoRongStudioV10._confirm_memory(None, 2))
        confirm.assert_called_once()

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

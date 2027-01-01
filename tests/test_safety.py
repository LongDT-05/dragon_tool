import unittest
from unittest.mock import Mock, patch

import numpy as np

from bot_engine import DaoRongBot, dust_limit
from vision import VisionEngine, MatchResult
from pathlib import Path
from ocr_engine import DragonTextMatcher


class SafetyTests(unittest.TestCase):
    def test_rarity_specific_limits(self):
        cfg = {"dust_max_star": 24, "dust_max_star_by_rarity": {"Hiếm": 17}}
        self.assertEqual(dust_limit(cfg, "Hiếm"), 17)
        self.assertEqual(dust_limit(cfg, "Nguyên Liệu"), 24)

    def test_yellow_suffix_requires_agreement(self):
        matcher = DragonTextMatcher()
        matcher._ocr = Mock(return_value=([["(17sao)", .99]], None))
        crop = np.zeros((30, 150, 3), dtype=np.uint8)
        self.assertFalse(matcher.verify_result_stars(crop, 17))
        matcher._ocr.assert_not_called()
        crop[4:24, 100:140] = (0, 255, 255)
        self.assertFalse(matcher.verify_result_stars(crop, 1))
        self.assertTrue(matcher.verify_result_stars(crop, 17))

    def test_dust_click_cancels_after_multiscale_search(self):
        bot = object.__new__(DaoRongBot)
        bot.wait_if_paused = Mock(return_value=True)
        bot._conf = Mock(return_value=.8)
        bot._ui = lambda name: Path(__file__)
        bot.input = Mock()
        bot.vision = VisionEngine("AUTO")
        bot.vision.adb = Mock()
        bot.vision.adb_serial = "test"
        interrupted = []
        def hit(*args, **kwargs):
            self.assertTrue(kwargs["compare_scales"])
            interrupted.append(True)
            return MatchResult(found=True)
        bot.vision.find_template = hit
        self.assertIsNone(bot._click_ui("btn_dust.png", timeout=.2, cancel_check=lambda: bool(interrupted)))
        self.assertTrue(interrupted)
        bot.input.click.assert_not_called()

    def test_adb_does_not_open_desktop_capture(self):
        with patch("vision.mss") as backend:
            vision = VisionEngine("AUTO", adb=Mock(), adb_serial="test")
            self.assertIsNone(vision._sct)
            backend.MSS.assert_not_called()
            backend.mss.assert_not_called()

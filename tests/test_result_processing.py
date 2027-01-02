import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

sys.modules.setdefault("pyautogui", None)
if sys.platform != "win32":
    sys.modules.setdefault("pygetwindow", None)

from bot_engine import BotState, BotStats, DaoRongBot
from ocr_engine import DragonTextMatcher
from vision import AdbFrameUnavailable, MatchResult, WindowRect


ROOT = Path(__file__).resolve().parents[1]
DRAGON = "Rồng Lửa Đỏ"


class FixtureMatcher(DragonTextMatcher):
    @property
    def is_available(self):
        return self.available


class ResultProcessingTests(unittest.TestCase):
    def run_slow_wait(self, result_at=None, failures=0):
        bot = self.make_bot()
        if failures:
            bot.vision.capture_window.side_effect = (
                [AdbFrameUnavailable()] * failures + [bot._cached_result_frame])
        bot.config.update(keep_all_results=True, economy_mode=True)
        bot._set_state = Mock()
        bot.wait_if_paused = Mock(return_value=True)
        bot.vision.is_adb_mode = True
        bot.calibrator = Mock()
        bot.calibrator.get_roi.return_value = None
        bot.stats.requests = 1
        bot._breed_counted_for_cycle = False
        elapsed = 0.0
        if result_at is not None:
            bot.vision.find_template.side_effect = lambda path, **kw: MatchResult(
                found=elapsed >= result_at and path.name == "btn_keep.png", x=400, y=450)

        def advance(delay, stop):
            nonlocal elapsed
            elapsed += delay
            return True

        bot.input.sleep_interruptible.side_effect = advance
        with patch("bot_engine.time.monotonic", side_effect=lambda: elapsed):
            state = bot._step_wait_breed_result()
        return bot, state, elapsed

    def test_adb_loss_keeps_the_same_pending_request(self):
        bot, state, elapsed = self.run_slow_wait(3, failures=2)
        self.assertEqual((state, elapsed), (BotState.CLASSIFY_AND_ACT, 3))
        self.assertEqual((bot.stats.requests, bot.stats.breeds), (1, 1))
        self.assertEqual(bot.stats.recoveries, 1)
        bot.input.click.assert_not_called()

    def test_persistent_loss_pauses_without_opening_a_new_turn(self):
        bot, state, elapsed = self.run_slow_wait(failures=6)
        self.assertEqual((state, elapsed), (BotState.WAIT_BREED_RESULT, 27))
        bot._trigger_alert_and_pause.assert_called_once()
        bot.input.click.assert_not_called()

    def test_late_keep_is_detected_during_backoff(self):
        bot, state, elapsed = self.run_slow_wait(42.2)
        self.assertEqual(state, BotState.CLASSIFY_AND_ACT)
        self.assertEqual(elapsed, 43)
        self.assertEqual(bot.stats.breeds, 1)
        self.assertEqual(bot._cached_result_btns, {"btn_keep.png": (400, 450)})
        bot._trigger_alert_and_pause.assert_not_called()

    def test_slow_adb_result_reduces_captures_and_pauses_without_replay(self):
        bot, state, elapsed = self.run_slow_wait()
        self.assertEqual(state, BotState.WAIT_BREED_RESULT)
        self.assertEqual(elapsed, 45)
        self.assertEqual(bot.vision.capture_window.call_count, 63)
        self.assertTrue(bot._need_rescan)
        bot._trigger_alert_and_pause.assert_called_once()
        bot.input.click.assert_not_called()
        self.assertEqual(bot.stats.requests, 1)

    def test_last_turn_waits_for_verified_keep_before_pausing(self):
        bot = self.make_bot()
        bot.config.update(keep_all_results=True, auto_stop={"enabled": True, "max_breeds": 1})
        bot.stats.breeds = 1
        bot._verify_result_completed = Mock(side_effect=[False, True])
        self.assertEqual(bot._step_classify_and_act(), BotState.WAIT_BREED_RESULT)
        bot._check_auto_stop_conditions.assert_not_called()
        self.assertEqual(bot.stats.kept, 0)
        self.assertEqual(bot._step_classify_and_act(), BotState.SELECT_PARENTS)
        bot._check_auto_stop_conditions.assert_called_once()
        self.assertEqual(bot.stats.kept, 1)

    def test_keep_only_polls_only_keep_button_and_can_stop(self):
        bot = self.make_bot()
        bot.config.update(keep_all_results=True, economy_mode=True)
        bot._set_state = Mock()
        bot.wait_if_paused = Mock(return_value=True)
        bot.vision.is_adb_mode = True
        bot.calibrator = Mock()
        bot.calibrator.get_roi.return_value = None
        bot.input.sleep_interruptible.return_value = False
        self.assertEqual(bot._step_wait_breed_result(), BotState.OPEN_BREED)
        self.assertEqual([c.args[0].name for c in bot.vision.find_template.call_args_list], ["btn_keep.png"])
        bot.input.sleep_interruptible.assert_called_once_with(0.25, bot.should_stop)

    def make_bot(self):
        bot = DaoRongBot.__new__(DaoRongBot)
        bot.config = {"dragon_text_rules": {}, "save_rare_snapshots": False}
        bot.stats = BotStats()
        bot.account_label = "test"
        bot._mode_key = "test"
        bot._spd = 1.0
        bot._cached_result_frame = (np.zeros((800, 1200, 3), np.uint8), WindowRect(0, 0, 1200, 800))
        bot._cached_result_btns = {}
        bot._pending_bless_keep = False
        bot._pause_event = Mock()
        bot._pause_event.is_set.return_value = False
        bot._keep_retry_count = 0
        bot._check_bag_full = Mock(return_value=False)
        bot._has_custom_result_templates = Mock(return_value=False)
        bot._check_auto_stop_conditions = Mock()
        bot._trigger_alert_and_pause = Mock()
        bot._click_ui = Mock(return_value=MatchResult(found=True))
        bot._ui = lambda name: ROOT / "templates" / "ui" / name
        bot.should_stop = Mock(return_value=False)
        bot._drag_cfg = bot._timing = bot._conf = lambda key, default: default
        bot.vision = Mock()
        bot.vision.capture_window.return_value = bot._cached_result_frame
        bot.vision.crop_roi.return_value = (np.ones((30, 150, 3), np.uint8), 0, 0)
        bot.vision.find_template.side_effect = lambda path, **opts: MatchResult(found=path.name == "btn_start_breed.png")
        bot.input = Mock()
        bot.input.sleep_interruptible.return_value = True
        bot.name_cache = SimpleNamespace(count=0, learn=Mock())
        bot.text_matcher = FixtureMatcher([{"name": DRAGON, "rarity": "Phổ biến"}])
        bot.text_matcher.available = True
        bot.text_matcher.read_name_crop = Mock(return_value="")
        bot.ocr_dict = Mock()
        bot.ocr_dict.lookup.return_value = None
        bot.pair_stats = Mock()
        bot.notifier = Mock()
        bot._read_resource_ratio = Mock(return_value=None)
        bot.log = bot.log_tech = bot.on_stats = Mock()
        return bot

    def test_keep_all_overrides_preidentified_sale_and_bless_rules(self):
        bot = self.make_bot()
        bot.config.update(keep_all_results=True, bot_mode="breed_and_dust",
                          unknown_dragon_action="sell", dragon_text_rules={"bless": [DRAGON]})
        bot._pre_identified = ("sell", DRAGON, "", 12, 1.0, None)
        self.assertTrue(bot.is_breed_only)
        self.assertEqual(bot._step_classify_and_act(), BotState.SELECT_PARENTS)
        self.assertEqual([c.args[0] for c in bot._click_ui.call_args_list], ["btn_keep.png"])
        self.assertEqual(bot.stats.kept, 1)
        bot.text_matcher.read_name_crop.assert_not_called()

    def test_unknown_sell_cannot_bypass_missing_stars(self):
        bot = self.make_bot()
        bot.config["unknown_dragon_action"] = "sell"
        bot.config["dragon_text_rules"] = {"sell": [f"{DRAGON} (>= 23 sao)"]}
        bot.text_matcher.read_name_crop.return_value = DRAGON

        self.assertEqual(bot._step_classify_and_act(), BotState.SELECT_PARENTS)
        self.assertEqual(bot.stats.sold, 0)
        self.assertEqual(bot.stats.kept, 1)
        self.assertEqual(bot._click_ui.call_args.args[0], "btn_keep.png")
        bot.text_matcher.read_name_crop.assert_called_once()

    def test_adapted_name_preserves_stars_for_matching(self):
        bot = self.make_bot()
        bot.config["dragon_text_rules"] = {"sell": [f"{DRAGON} (>= 23 sao)"]}
        bot.text_matcher.read_name_crop.return_value = f"{DRAGON} 24★"
        bot.ocr_dict.lookup.return_value = DRAGON
        bot.text_matcher.verify_result_stars = Mock(return_value=True)

        self.assertEqual(bot._step_classify_and_act(), BotState.SELECT_PARENTS)
        self.assertEqual(bot.stats.sold, 1)
        self.assertEqual([c.args[0] for c in bot._click_ui.call_args_list], ["btn_sell.png", "btn_sell_confirm.png"])
        bot.text_matcher.read_name_crop.assert_called_once()

    def test_suffix_disagreement_keeps_dragon(self):
        bot = self.make_bot()
        bot.config["dragon_text_rules"] = {"sell": [f"{DRAGON} (>= 23 sao)"]}
        bot.text_matcher.read_name_crop.return_value = f"{DRAGON} 24★"
        bot.text_matcher.verify_result_stars = Mock(return_value=False)

        self.assertEqual(bot._step_classify_and_act(), BotState.SELECT_PARENTS)
        self.assertEqual(bot.stats.sold, 0)
        self.assertEqual(bot.stats.kept, 1)
        self.assertEqual(bot._click_ui.call_args.args[0], "btn_keep.png")

    def test_unknown_sell_does_not_override_a_possible_keep_rule(self):
        bot = self.make_bot()
        bot.config["unknown_dragon_action"] = "sell"
        bot.config["dragon_text_rules"] = {"keep": [f"{DRAGON} (>= 23 sao)"]}
        bot.text_matcher.read_name_crop.return_value = DRAGON

        self.assertEqual(bot._step_classify_and_act(), BotState.SELECT_PARENTS)
        self.assertEqual(bot.stats.sold, 0)
        self.assertEqual(bot.stats.kept, 1)
        self.assertEqual(bot._click_ui.call_args.args[0], "btn_keep.png")

    def test_confirmation_click_without_screen_change_is_not_success(self):
        bot = self.make_bot()
        bot.config["unknown_dragon_action"] = "sell"
        bot.vision.find_template.side_effect = lambda path, **opts: MatchResult(found=path.name == "btn_sell_confirm.png")

        self.assertEqual(bot._step_classify_and_act(), BotState.WAIT_BREED_RESULT)
        self.assertEqual(bot.stats.sold, 0)
        bot.pair_stats.record_breed.assert_not_called()
        bot._trigger_alert_and_pause.assert_called_once()

    def test_resume_after_bless_without_keep_does_not_bless_twice(self):
        bot = self.make_bot()
        bot.config["unknown_dragon_action"] = "bless"
        bot._click_ui.side_effect = lambda name, **opts: MatchResult(found=name == "btn_bless.png")

        self.assertEqual(bot._step_classify_and_act(), BotState.WAIT_BREED_RESULT)
        self.assertEqual(bot.stats.blessed, 0)
        bot.pair_stats.record_breed.assert_not_called()
        self.assertTrue(bot._pending_bless_keep)

        bot._click_ui.reset_mock()
        bot._click_ui.side_effect = lambda name, **opts: MatchResult(found=name == "btn_keep_after_bless.png")
        self.assertEqual(bot._step_classify_and_act(), BotState.SELECT_PARENTS)
        self.assertEqual(bot.stats.blessed, 1)
        self.assertFalse(bot._pending_bless_keep)
        self.assertEqual([c.args[0] for c in bot._click_ui.call_args_list], ["btn_keep_after_bless.png"])
        bot.pair_stats.record_breed.assert_called_once()


if __name__ == "__main__":
    unittest.main()

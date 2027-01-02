import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from bot_engine import BotStats, DaoRongBot
from session_health import inspect_display, limit_reason


class SessionTests(unittest.TestCase):
    config = {"auto_stop": {"enabled": True, "max_minutes": 2, "max_breeds": 1}}

    def test_unacknowledged_request_blocks_reentry(self):
        bot = DaoRongBot.__new__(DaoRongBot)
        bot.stats = BotStats(requests=1)
        bot.config = self.config
        bot._trigger_alert_and_pause = Mock()
        bot.input = Mock()
        bot._step_select_parents()
        bot._trigger_alert_and_pause.assert_called_once()
        bot.input.click.assert_not_called()

    def test_boundary(self):
        self.assertFalse(limit_reason(self.config, 10, 0, 0, 129))
        self.assertTrue(limit_reason(self.config, 10, 0, 0, 130))
        self.assertTrue(limit_reason(self.config, 10, 0, 1, 11))
        self.assertFalse(limit_reason({}, 10, 3, 3, 999))

    @patch("session_health.VisionEngine")
    def test_probe(self, engine):
        adb = Mock()
        vision = engine.return_value
        vision.capture_window.return_value = (object(), Mock(width=1280, height=720))
        vision.find_template.side_effect = lambda path, **kw: Mock(found=path.stem in ("btn_keep", "btn_sell"))
        report = inspect_display(adb, "test", Path("."))
        self.assertEqual(vision.capture_window.call_count, 3)
        self.assertFalse(hasattr(engine.call_args.kwargs["adb"], "tap"))
        self.assertEqual(report.buttons, ("keep", "sell"))
        self.assertEqual(adb.mock_calls, [])

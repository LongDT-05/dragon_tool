import unittest
from unittest.mock import Mock

import numpy as np

from bot_engine import dust_limit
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

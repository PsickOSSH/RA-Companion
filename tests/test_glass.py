"""Glass bubble effect: the picture of the shine and its color. Run: python -m unittest discover -s tests"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
import settings_io  # noqa: E402
import themes  # noqa: E402


class GlassTests(unittest.TestCase):
    def test_the_shine_is_in_two_corners(self):
        data, size = themes.shine_bytes(), themes.SHINE_SIZE
        alpha = lambda x, y: data[4 * (y * size + x) + 3]          # y from the bottom
        near, far = 16, size - 17                                  # a point of the rim of each corner
        self.assertGreater(alpha(near, far), 2 * alpha(near, near))       # top left against bottom left
        self.assertGreater(alpha(far, near), 2 * alpha(far, far))         # bottom right against top right
        self.assertEqual(alpha(size // 2, size // 2) // 8, 0)             # the middle stays clear
        self.assertEqual(alpha(0, 0), 0)                                  # round corners

    def test_the_middle_of_a_card_is_plain(self):
        size, limit = themes.SHINE_SIZE, themes.CARD_SHINE_DEPTH
        data = themes.shine_bytes(limit)
        # where the content of a desktop card starts: 14 px of margin in corners of 22 px (widgets.py), in picture pixels
        start = round(14 * themes.SHINE_RADIUS / 22)
        inner = range(start, size - start)
        self.assertEqual({data[4 * (y * size + x) + 3] for x in inner for y in inner}, {0})
        self.assertGreater(data[4 * ((size - 3) * size + size // 2) + 3], 0)       # the rim stays

    def test_the_shine_is_darker_on_a_light_skin(self):
        self.assertEqual(themes.shine_tint(themes.hex_to_rgba("#0f1420")), (1.0, 1.0, 1.0, 1.0))
        self.assertLess(themes.shine_tint(themes.hex_to_rgba("#eef1f6"))[0], 0.5)

    def test_the_effect_is_an_option_off_by_default(self):
        self.assertIs(config.default_cfg()["glass"], False)
        self.assertEqual(settings_io.valid({"glass": True}), {"glass": True})
        self.assertEqual(settings_io.valid({"glass": "yes"}), {})


if __name__ == "__main__":
    unittest.main()

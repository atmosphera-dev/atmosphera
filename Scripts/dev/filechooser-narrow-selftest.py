#!/usr/bin/env python3
"""Private-pointer coordinate contract used by the small-output chooser walk."""
import unittest

from filechooser_narrow import pointer_point


class PointerPointTest(unittest.TestCase):
    def test_native_output_is_unchanged(self):
        self.assertEqual(pointer_point(400, 376, {"width": 1280, "height": 800}), [400, 376])

    def test_small_output_reaches_same_screen_position(self):
        self.assertEqual(pointer_point(400, 376, {"width": 800, "height": 600}), [640, 501])

    def test_origin_and_last_pixel_remain_in_native_bounds(self):
        output = {"width": 800, "height": 600}
        self.assertEqual(pointer_point(0, 0, output), [0, 0])
        x, y = pointer_point(799, 599, output)
        self.assertLess(x, 1280)
        self.assertLess(y, 800)


if __name__ == "__main__":
    unittest.main()

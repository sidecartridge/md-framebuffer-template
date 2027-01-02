"""tools/png_to_dualfield.py: the colour files of AGT's pcs, and the pairs picked from them."""
import os
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools"))
import png_to_dualfield as dual  # noqa: E402


def colours(folder, words):
    path = os.path.join(folder, "c")
    reduction = bytearray(64 * 64 * 64)
    reduction[63] = 1              # pure red: the lowest six bits
    reduction[63 << 12] = 2        # pure blue: the highest
    for end, data in ((".ccp", struct.pack(">16H", *words)),
                      (".ccs", bytes([0x00, 0x12, 0x34]) + bytes(253)), (".ccr", reduction)):
        with open(path + end, "wb") as f:
            f.write(data)
    return dual.Colours(path)


class DualFieldColours(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        # Black, the STE's finest red step, a grey and the next, white, black.
        self.colours = colours(folder.name, [0x000, 0x800, 0x333, 0x444, 0xFFF] + [0] * 11)

    def test_an_ste_keeps_its_lowest_bit_in_bit_3_and_an_st_drops_it(self):
        self.assertEqual(self.colours.ste[1], [17, 0, 0])
        self.assertEqual(self.colours.st[1], [0, 0, 0])
        self.assertEqual(self.colours.ste[4], [255, 255, 255])
        self.assertEqual(self.colours.st[4], [255, 255, 255])

    def test_an_ste_takes_the_pair_pcs_gave_the_colour(self):
        self.assertEqual(self.colours.ste_pair((255, 0, 0)), (1, 2))
        self.assertEqual(self.colours.ste_pair((0, 0, 255)), (3, 4))

    def test_an_st_s_pairs_are_close_and_start_with_the_darker_one(self):
        pairs = self.colours.st_pairs()
        self.assertIn((2, 3), pairs)
        self.assertNotIn((3, 2), pairs)
        self.assertNotIn((0, 4), pairs)
        for dark, bright in pairs:
            gap = dual.brightness(self.colours.st[bright]) - dual.brightness(self.colours.st[dark])
            self.assertTrue(0 <= gap <= dual.ST_LIMIT)

    def test_a_colour_between_two_gets_both_of_them(self):
        nearest = dual.Nearest(self.colours.st, self.colours.st_pairs())
        self.assertEqual(nearest((129, 129, 129)), (2, 3))
        self.assertEqual(nearest((255, 255, 255)), (4, 4))
        self.assertEqual(nearest((109, 109, 109)), (2, 2))


if __name__ == "__main__":
    unittest.main()

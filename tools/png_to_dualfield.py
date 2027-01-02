#!/usr/bin/env python3
"""Convert true colour PNGs into a C header for the dual field mode, in which
an ST or an STE shows two pictures of 16 colours on alternate frames and the
eye mixes them (fb_publish_field() in fb.h). docs/dual-field.md has every step.

The 16 colours, and the pairs of them that mix best, come from pcs, the
PhotoChrome tool of AGT, the Atari Game Tools by Douglas Little and its
contributors. pcs is not part of this repository.

  png_to_dualfield.py COLOURS --out scene.h [--name scene] PICTURE.png ...

COLOURS is the name given to pcs -ccout: COLOURS.ccp, .ccs and .ccr. Use the
PNGs pcs chose the colours from, or others that need the same ones. The header
holds NAME_palette, 16 STE colour words that serve an ST too, and for each
picture NAME_PICTURE_W, _H and NAME_PICTURE[2][W * H]: for an ST [0] and an STE
[1], the two palette entries of each pixel, the darker one in the high nibble.

An STE takes AGT's pairs. An ST drops the lowest bit of each colour, so its
pairs are picked again for the colours that are left.

Needs Pillow.
"""
import argparse
import os
import re
import struct

ST_LIMIT = 56  # of 255: brightness between the two colours of a pair on an ST


def light(rgb):
    return [(c / 255) ** 2.2 for c in rgb]


def brightness(rgb):
    return .299 * rgb[0] + .587 * rgb[1] + .114 * rgb[2]


def lab(linear):
    """Oklab: equal distances look equally different."""
    r, g, b = linear
    x = (.4122214708 * r + .5363325363 * g + .0514459929 * b) ** (1 / 3)
    y = (.2119034982 * r + .6806995451 * g + .1073969566 * b) ** (1 / 3)
    z = (.0883024619 * r + .2817188376 * g + .6299787005 * b) ** (1 / 3)
    return (.2104542553 * x + .793617785 * y - .0040720468 * z,
            1.9779984951 * x - 2.428592205 * y + .4505937099 * z,
            .0259040371 * x + .7827717662 * y - .808675766 * z)


class Colours:
    """What pcs calculated: the palette, and the pair for each colour."""

    def __init__(self, path):
        def read(end):
            with open(path + end, "rb") as f:
                return f.read()
        self.words = struct.unpack(">16H", read(".ccp"))
        self.pairs, self.reduction = read(".ccs"), read(".ccr")
        # An STE keeps a channel's lowest bit in bit 3.
        steps = [[(w >> s & 7) << 1 | w >> s + 3 & 1 for s in (8, 4, 0)] for w in self.words]
        self.ste = [[c * 255 / 15 for c in colour] for colour in steps]
        self.st = [[(c >> 1) * 255 / 7 for c in colour] for colour in steps]

    def ste_pair(self, rgb):
        r, g, b = (c >> 2 for c in rgb)
        pair = self.pairs[self.reduction[b << 12 | g << 6 | r]]
        return pair >> 4, pair & 15

    def st_pairs(self):
        """Every pair an ST may use, the darker colour first."""
        order = sorted(range(16), key=lambda i: brightness(self.st[i]))
        return [(a, b) for n, a in enumerate(order) for b in order[n:]
                if brightness(self.st[b]) - brightness(self.st[a]) <= ST_LIMIT]


class Nearest:
    """The pair whose mix is nearest to a colour, close pairs preferred."""

    def __init__(self, palette, pairs):
        self.known = {}
        self.mixes = []
        for a, b in pairs:
            mix = lab([(x + y) / 2 for x, y in zip(light(palette[a]), light(palette[b]))])
            gap = abs(brightness(palette[a]) - brightness(palette[b])) / 2550
            self.mixes.append((mix, gap * gap, (a, b)))

    def __call__(self, rgb):
        rgb = tuple(rgb)
        if rgb not in self.known:
            x, y, z = lab(light(rgb))
            self.known[rgb] = min(
                ((m[0] - x) ** 2 + (m[1] - y) ** 2 + (m[2] - z) ** 2 + gap, pair)
                for m, gap, pair in self.mixes)[1]
        return self.known[rgb]


def table(pairs):
    """C rows of bytes, two palette entries in each."""
    return "".join("        %s,\n" % ", ".join("0x%X%X" % p for p in pairs[i:i + 12])
                   for i in range(0, len(pairs), 12))


def palette(name, colours):
    rows = "".join("    %s,\n" % ", ".join("0x%04X" % w for w in colours.words[i:i + 8])
                   for i in (0, 8))
    return ("/* STE colours; an ST ignores their lowest bits (3, 7 and 11). */\n"
            "static const uint16_t %s_palette[16] = {\n%s};\n" % (name, rows))


def symbol(path):
    return re.sub(r"\W", "_", os.path.splitext(os.path.basename(path))[0])


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("colours")
    parser.add_argument("pictures", nargs="+")
    parser.add_argument("--out", required=True)
    parser.add_argument("--name")
    args = parser.parse_args()
    from PIL import Image

    colours = Colours(args.colours)
    name = args.name or symbol(args.out)
    on_st = Nearest(colours.st, colours.st_pairs())
    text = ("/* Made by tools/png_to_dualfield.py: do not edit. The colours were calculated\n"
            " * with pcs, the PhotoChrome tool of AGT, the Atari Game Tools by Douglas\n"
            " * Little and its contributors. */\n#pragma once\n\n#include <stdint.h>\n\n")
    text += palette(name, colours)
    for path in args.pictures:
        image = Image.open(path).convert("RGB")
        data = image.tobytes()
        pixels = [tuple(data[i:i + 3]) for i in range(0, len(data), 3)]
        what = name + "_" + symbol(path)
        text += "\n#define %s_W %d\n#define %s_H %d\n" % (
            what.upper(), image.width, what.upper(), image.height)
        text += ("static const uint8_t %s[2][%d] = {\n    {\n        /* an ST */\n%s    },\n"
                 "    {\n        /* an STE */\n%s    },\n};\n" % (
                     what, len(pixels), table([on_st(p) for p in pixels]),
                     table([colours.ste_pair(p) for p in pixels])))
    with open(args.out, "w") as f:
        f.write(text)


if __name__ == "__main__":
    main()

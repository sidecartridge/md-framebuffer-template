#!/usr/bin/env python3
"""Make the colours of the dual field demo (rp/src/demo_dualfield.c).

An app's own pictures go through png_to_dualfield.py. This demo draws its
scene as it runs, so it needs the pair of colours of each shade instead.

  1. dualfield_sunset.py frames DIR     the sunset in true colour, nine PNGs
  2. in DIR, with AGT's pcs, as docs/dual-field.md says:
     pcs -cd ste -ccincap 8192 -ccmode 3 -ccfields 2 -ccrounds 5 -ccout sunset \\
         -ccsat 1.0 -ccpopctrl 0.5 -ccapc 0.75 -ccdpc 0.75 -ccdcs 0.0001 \\
         -ccdls 0.1 -ccl 0=0:0:0 m?.png
  3. dualfield_sunset.py header DIR rp/src/include/dualfield_sunset.h

Needs Pillow and numpy.
"""
import os
import sys

import numpy as np
from PIL import Image

from png_to_dualfield import Colours, Nearest, brightness, palette, table

W, H, HORIZON, SUN_X, SUN_R = 320, 200, 120, 200, 20
SKY, SEA, SHINE = 256, 64, 16  # shades: the sky; the sea, by the sun's reflection
MOMENTS = [(62, 0), (75, 120), (88, 240), (96, 330), (106, 420), (116, 490), (128, 560),
           (140, 660), (150, 750)]  # the sun's height and the tick

RAMP = np.array([[0, 8, 8, 36], [.22, 40, 18, 84], [.45, 128, 34, 108], [.64, 206, 66, 72],
                 [.80, 244, 128, 48], [.93, 255, 190, 84], [1, 255, 226, 140]])


def ramp(v):
    return np.stack([np.interp(v, RAMP[:, 0], RAMP[:, k]) for k in (1, 2, 3)], -1)


def true_colours():
    """Every shade the demo draws: the sky, the sea by the reflection, the sun."""
    sky = ramp(np.arange(SKY) / (SKY - 1))
    v = np.arange(SEA) / (SEA - 1) * .77 - .15
    sea = ramp(v) * .42 + np.array([10, 16, 40]) * (1 + np.minimum(v, 0) * 2.5)[:, None]
    part = (np.arange(SHINE) / (SHINE - 1))[None, :, None]
    sea = sea[:, None] * (1 - part) + np.array([255, 176, 84]) * part
    shades = np.concatenate([sky, sea.reshape(-1, 3), [[255, 240, 190]]])
    return shades.round().clip(0, 255).astype(np.uint8)


def scene(sun_y, t):
    """The shade of every pixel, as draw_scene() in demo_dualfield.c has it."""
    sin = np.rint(127 * np.sin(np.arange(256) * 2 * np.pi / 256)).astype(int)
    bell = np.rint(255 * np.exp(-(np.arange(64) / 24.) ** 2)).astype(int)
    y, x = np.mgrid[0:H, 0:W]
    dusk = max(sun_y - 88, 0) * 2
    near = (x - SUN_X) ** 2 + (y - sun_y) ** 2
    d = np.sqrt((near >> 4) * 16.)
    glow = np.rint(230 * np.exp(-np.maximum(d - SUN_R, 0) / 24)).astype(int)
    glow[near >= 32768] = 0
    v = np.maximum(np.rint((y / HORIZON) ** 1.15 * 199).astype(int) - dusk, 0)
    sky = np.minimum(v + ((242 - v) * glow >> 8), SKY - 1)
    sky[near <= SUN_R * (SUN_R + 1)] = SKY + SEA * SHINE

    depth = np.maximum(y - HORIZON, 0)
    bend = sin[(x * 2 + y * 12 + t) & 255]
    wave = sin[(np.rint(np.sqrt(depth) * 204).astype(int) - t * 2 + (bend >> 1)) & 255]
    sea = np.clip((60 * 256 - depth * 120 - dusk * 84 + wave * 16) >> 8, 0, SEA - 1)
    centre = SUN_X + (sin[(y * 28 + t * 3) & 255] >> 4)
    at = np.abs(x - centre) * ((24 << 8) // (9 + depth // 2)) >> 8
    stripe = 158 + (sin[(y * 77 + bend + t * 4) & 255] * 3 >> 2)
    shine = np.where(at < 64, bell[np.minimum(at, 63)] * stripe >> 8, 0) * max(256 - dusk * 2, 0)
    shine = np.minimum(shine >> 12, SHINE - 1)
    return np.where(y < HORIZON, sky, SKY + sea * SHINE + shine)


def header(folder, out):
    colours = Colours(os.path.join(folder, "sunset"))
    shades = [tuple(int(c) for c in shade) for shade in true_colours()]
    same = [(i, i) for i in range(16)]
    tables = [("an ST, dual field", Nearest(colours.st, colours.st_pairs())),
              ("an ST, 16 colours", Nearest(colours.st, same)),
              ("an STE, dual field", colours.ste_pair),
              ("an STE, 16 colours", Nearest(colours.ste, same))]
    with open(out, "w") as f:
        f.write("/* Made by tools/dualfield_sunset.py: do not edit. The palette, and an STE's\n"
                " * pairs, were calculated with pcs, the PhotoChrome tool of AGT, the Atari Game\n"
                " * Tools by Douglas Little and its contributors. */\n"
                "#pragma once\n\n#include <stdint.h>\n\n")
        for name, value in (("SKY", SKY), ("SEA", SEA), ("SHINE", SHINE), ("ALL", len(shades))):
            f.write("#define SUNSET_%s %d\n" % (name, value))
        f.write("#define SUNSET_BRIGHTEST %d\n\n" % max(
            range(16), key=lambda i: brightness(colours.ste[i])))
        f.write(palette("sunset", colours))
        f.write("\n/* Each shade's two colours, the darker one in the high nibble: the sky, the sea\n"
                " * (by the sun's reflection), the sun. */\n"
                "static const uint8_t sunset_pairs[2][2][SUNSET_ALL] = {\n")
        for k, (what, pair) in enumerate(tables):
            f.write("    %s{\n        /* %s */\n%s    }%s,\n" % (
                "{" if k % 2 == 0 else " ", what, table([pair(c) for c in shades]),
                "}" if k % 2 else ""))
        f.write("};\n")


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "frames":
        os.makedirs(sys.argv[2], exist_ok=True)
        for i, moment in enumerate(MOMENTS):
            Image.fromarray(true_colours()[scene(*moment)]).save(
                os.path.join(sys.argv[2], "m%d.png" % i))
    elif len(sys.argv) == 4 and sys.argv[1] == "header":
        header(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)


main()

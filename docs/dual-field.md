# Dual field: more than 16 colours on an ST or an STE

The ST shows two pictures of 16 colours on alternate frames, and the eye mixes them. A pixel that is
dark orange in one and yellow in the other looks like the colour between them.

**The dual field mode is the idea of AGT, the Atari Game Tools, by Douglas Little and its contributors.**
So is the way to choose the colours below, and the tool that does it, `pcs`. This template has its own
code for showing the two fields. Credit AGT in what you make with it.

> **Warning: dual field flickers, 25 times a second.** Flicker can cause seizures in people with
> photosensitive epilepsy. Warn people before it starts, and let them choose. An emulator, or a screen that
> does not run at 50 Hz, can show the fields more slowly, which is worse.

## Why the palette matters

Sixteen colours that look good alone mix badly. You need sixteen that mix well in pairs, where the two
colours of a pair are close in brightness: the closer they are, the less the pixel flickers. That is a
search through millions of palettes, and `pcs` does it. It gives one palette for both fields, and for
every true colour the pair that comes nearest.

Each pixel then shows the darker colour of its pair in one field and the brighter one in the other, and
the pixels beside it do the opposite. The screen as a whole keeps its brightness, and what stays is a
fine shimmer.

## 1. Draw in true colour

Save the pictures as 24-bit PNGs, at the size the ST shows them (a full screen is 320x200). Draw smooth
shades, without dithering. Everything on screen at the same time shares the 16 colours, so collect it all:
backgrounds, text, and a few moments of anything that changes its colours.

## 2. Choose the colours with `pcs`

`pcs` is the PhotoChrome converter by AGT's author. Get it for Windows, macOS or Linux from
[its page](http://www.leonik.net/dml/sec_pcs.py). It is not included here.
In the folder with the pictures:

```sh
pcs -cd ste -ccincap 8192 -ccmode 3 -ccfields 2 -ccrounds 5 -ccout colours \
    -ccsat 1.0 -ccpopctrl 0.5 -ccapc 0.75 -ccdpc 0.75 -ccdcs 0.0001 -ccdls 0.1 \
    -ccl 0=0:0:0 *.png
```

Use a folder that holds only those pictures: `pcs` writes its own PNGs there, and a second run would take
them in.

This is how AGT's own demos do it. It takes a minute or more and writes `colours.ccp` (the palette),
`colours.ccs` (the pairs) and `colours.ccr` (the pair for every colour). Keep the three files:
other pictures or options give other colours.

| Option | What it does |
| --- | --- |
| `-ccmode 3` | One palette for several pictures. The other modes convert a single one. |
| `-cd ste` | Choose among the STE's 4096 colours. Use it for an ST too: see the next step. |
| `-ccl 0=0:0:0` | Keep entry 0 black. It is the border. Add `-ccl 15=f:f:f` for white text. |
| `-ccrounds 5` | More rounds search longer. |
| `-ccdls 0.1` | How much a difference in brightness inside a pair counts against it. |

`swatch_pairs.png` shows the colours you got. The demo's colours come from version
6.43.test, of September 2022, which came with AGT; we have not tried a newer one.

## 3. Make the header

```sh
python3 tools/png_to_dualfield.py path/to/colours --out rp/src/include/scene.h castle.png forest.png
```

It needs Pillow. The header holds the palette, `scene_palette`, and each picture, `scene_castle`, with a byte
for each pixel: the two palette entries of its pair. There is one version for an ST and one for an STE,
because an ST cannot show the STE's finest steps and needs other pairs. A full screen takes 128 KB of
flash for the two: delete the one you do not need.

## 4. Show it

```c
#include "audio.h"
#include "fb.h"
#include "fb_chunked.h"
#include "scene.h"
#include "st_session.h"

static void draw_castle(int field) {
  const int ste = (st_session_machine() & 0xF0u) == ST_MACHINE_STE ? 1 : 0;
  const uint8_t *pair = scene_castle[ste];
  for (int y = 0; y < SCENE_CASTLE_H; y++) {
    uint8_t *dst = fb_chunked_buffer + y * FB_CHUNKED_W;
    for (int x = 0; x < SCENE_CASTLE_W; x++, pair++) {
      /* The darker entry or the brighter one, by turns. */
      dst[x] = (*pair >> (((x + y + field) & 1) ? 0 : 4)) & 15u;
    }
  }
}

/* Every frame: */
draw_castle(0);
fb_publish_field(FB_FIELD_A, scene_palette);
audio_render_frame();
draw_castle(1);
fb_publish_field(FB_FIELD_B, scene_palette);
```

Text and anything in a single colour need no pair: draw them the same in both fields, and they do not
flicker. `fb_publish()` goes back to ordinary frames, which use the palette of `palette_set()`.

The `audio_render_frame()` between the fields is next to the one of your main loop: in the 25 fps profile a
pair takes 80 ms, longer than the sound can wait.

## Games and scenes that move

- **Sprites and tiles:** give their pictures to `pcs` together with the background, convert them in step 3,
  and choose the entry by the pixel's place on the screen, not in the sprite. Otherwise the pattern moves
  with it.
- **Scenes drawn by code:** work out a shade for each pixel, and look its pair up in a table.
  `rp/src/demo_dualfield.c` (menu entry 8) does that, and `tools/dualfield_sunset.py` makes its table.
- **Time:** a pair takes two frames, so the picture moves at most 25 times a second, 12.5 in the 25 fps
  profile. Draw both fields for the same moment. On a plain ST with sound the copy barely fits a frame,
  and a pair can take four: then it moves half as fast, with the same flicker. Without sound, or on an
  STE, there is room.

## Limits

- For an ST or an STE, their Mega models included. Nobody has tried it on a TT or a Falcon.
- It uses 64 KB more of the ST's RAM, `$5F000`-`$6ECFF`.
- So far it has run only in an emulator, as an ST and an STE. Judge the flicker on a real machine and a real
  screen.

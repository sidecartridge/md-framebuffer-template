/**
 * File: demo_dualfield.c
 * Description: Dual field demo: a sunset over the sea in about 50 colours.
 *
 * The mode is the idea of AGT, the Atari Game Tools, by Douglas Little and
 * its contributors: two pictures of 16 colours on alternate frames, which
 * the eye mixes (fb_publish_field()). Every shade of the scene has a pair of
 * palette entries whose mix comes nearest to it: one pixel shows the darker
 * one in field A and the brighter one in field B, its neighbours the other
 * way round, so the picture as a whole keeps its brightness. The palette and
 * the pairs come from AGT's colour tool (tools/dualfield_sunset.py), which
 * picks the 16 colours for how well they mix, not for how they look alone.
 *
 * It flickers all the same: a warning comes first, and the demo starts only
 * when SPACE is pressed. SPACE then goes from dual field to 16 colours and
 * back, to compare. ESC leaves.
 */

#include <math.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>

#include "demo.h"
#include "dualfield_sunset.h"
#include "fb.h"
#include "fb_blit.h"
#include "fb_chunked.h"
#include "fb_font.h"
#include "palette.h"
#include "pico/platform.h"
#include "pico/time.h"
#include "st_session.h"

/* The hot loops stay at -O3 in a MinSizeRel build too. */
#pragma GCC optimize("O3")

extern const struct FB_FONT font8x8;

#define SC_SPACE 0x39u

/* Entry 0 is black: it is the border, too. */
#define COL_BLACK 0u
#define COL_TEXT SUNSET_BRIGHTEST

#define HORIZON 120
#define SUN_X 200
#define SUN_R 20
#define SUN_SHADE (SUNSET_ALL - 1)
#define GLOW_REACH 32768 /* the glow's radius in pixels, squared */

/* The sun goes down and comes up again in this many ticks of 20 ms. */
#define DAY_TICKS 1500u
#define SUN_HIGH 62
#define SUN_LOW 150

#define HINT_TICKS 150u

typedef enum { VIEW_WARNING, VIEW_DUAL, VIEW_SIXTEEN } view_t;
static view_t s_view;
static uint32_t s_start_us;
static uint32_t s_hint_from; /* tick of the last change of view */
static uint32_t s_draw_us, s_convert_us; /* the readout, the same in both fields */

static int8_t s_sin[256];                         /* -127..127 */
static uint8_t s_bell[64];                        /* 255..0 */
static uint8_t s_root[FB_CHUNKED_H - HORIZON];    /* a phase for each sea row */
static uint8_t s_height[HORIZON];                 /* each sky row's shade */
static uint8_t s_glow[GLOW_REACH / 16];           /* by distance squared / 16 */
static uint8_t s_pairs[SUNSET_ALL];               /* for this ST and this view */
static uint16_t s_palette[2][PALETTE_ENTRIES];    /* fields A and B */

static uint32_t ticks(void) { return (time_us_32() - s_start_us) / 20000u; }

static void build_tables(void) {
  for (int i = 0; i < 256; i++) {
    s_sin[i] = (int8_t)lrintf(127.0f * sinf((float)i * 6.2831853f / 256.0f));
  }
  for (int i = 0; i < 64; i++) {
    const float d = (float)i / 24.0f;
    s_bell[i] = (uint8_t)lrintf(255.0f * expf(-d * d));
  }
  for (int i = 0; i < FB_CHUNKED_H - HORIZON; i++) {
    s_root[i] = (uint8_t)lrintf(sqrtf((float)i) * 204.0f); /* closer waves */
  }
  for (int i = 0; i < HORIZON; i++) {
    s_height[i] =
        (uint8_t)lrintf(powf((float)i / (float)HORIZON, 1.15f) * 199.0f);
  }
  for (int i = 0; i < GLOW_REACH / 16; i++) {
    const float d = sqrtf((float)i * 16.0f) - (float)SUN_R;
    s_glow[i] = (uint8_t)lrintf(230.0f * expf(d > 0.0f ? d / -24.0f : 0.0f));
  }
  memcpy(s_palette[0], sunset_palette, sizeof(s_palette[0]));
  memcpy(s_palette[1], sunset_palette, sizeof(s_palette[1]));
#ifdef EMUMD
  /* Both fields have the same palette; the emulator's test has to tell them
   * apart, so there one blue differs by a step. */
  s_palette[1][COL_TEXT] ^= 0x001u;
#endif
}

static inline int clamp(int v, int top) { return v < 0 ? 0 : (v > top ? top : v); }

/* A row of shades in the colours of one field: the darker one of each pair
 * (the high nibble) where turn is 0, and on every other pixel after it. */
#define DARK_OR_BRIGHT(pair, turn) (((pair) >> ((turn) != 0 ? 0 : 4)) & 15u)

/* A sky row: brighter towards the horizon and around the sun. */
static void __not_in_flash_func(sky_row)(int y, int sun_y, int dusk, int turn) {
  uint8_t *dst = fb_chunked_buffer + y * FB_CHUNKED_W;
  const int sky = clamp(s_height[y] - dusk, SUNSET_SKY - 1);
  const int dy2 = (y - sun_y) * (y - sun_y);
  for (int x = 0; x < FB_CHUNKED_W; x++) {
    const int near = (x - SUN_X) * (x - SUN_X) + dy2;
    int shade = sky;
    if (near <= SUN_R * (SUN_R + 1)) {
      shade = SUN_SHADE;
    } else if (near < GLOW_REACH) {
      shade += ((242 - sky) * s_glow[near >> 4]) >> 8;
    }
    dst[x] = DARK_OR_BRIGHT(s_pairs[shade], (x + turn) & 1);
  }
}

/* A sea row: waves, and the sun's reflection, wider near the viewer. */
static void __not_in_flash_func(sea_row)(int y, uint32_t t, int dusk, int turn) {
  uint8_t *dst = fb_chunked_buffer + y * FB_CHUNKED_W;
  const int depth = y - HORIZON;
  const int base = 60 * 256 - depth * 120 - dusk * 84; /* 8.8 shades */
  const int shining = clamp(256 - dusk * 2, 256);
  const uint32_t ripple = (uint32_t)y * 12u + t;
  const uint32_t wave = s_root[depth] - t * 2u;
  const uint32_t stripe = (uint32_t)y * 77u + t * 4u;
  const int centre = SUN_X + (s_sin[((uint32_t)y * 28u + t * 3u) & 255u] >> 4);
  const int narrow = (24 << 8) / (9 + depth / 2);
  for (int x = 0; x < FB_CHUNKED_W; x++) {
    const int bend = s_sin[((uint32_t)x * 2u + ripple) & 255u];
    const int w = s_sin[(wave + (uint32_t)(bend >> 1)) & 255u];
    const int sea = clamp((base + w * 16) >> 8, SUNSET_SEA - 1);
    const int off = x < centre ? centre - x : x - centre;
    const int at = (off * narrow) >> 8;
    int shine = 0;
    if (at < 64) {
      const int lit = 158 + ((s_sin[(stripe + (uint32_t)bend) & 255u] * 3) >> 2);
      shine = clamp((((s_bell[at] * lit) >> 8) * shining) >> 12, SUNSET_SHINE - 1);
    }
    dst[x] = DARK_OR_BRIGHT(
        s_pairs[SUNSET_SKY + sea * SUNSET_SHINE + shine], (x + turn) & 1);
  }
}

/* The scene at tick t. In field B every pixel takes its other turn. */
static void __not_in_flash_func(draw_scene)(uint32_t t, int field) {
  /* A triangle: down in half a day, up in the other. */
  uint32_t part = t % DAY_TICKS;
  if (part > DAY_TICKS / 2u) {
    part = DAY_TICKS - part;
  }
  const int sun_y =
      SUN_HIGH + (int)(part * (SUN_LOW - SUN_HIGH) / (DAY_TICKS / 2u));
  const int dusk = clamp((sun_y - 88) * 2, 255); /* shades the sky loses */

  for (int y = 0; y < HORIZON; y++) {
    sky_row(y, sun_y, dusk, y + field);
  }
  for (int y = HORIZON; y < FB_CHUNKED_H; y++) {
    sea_row(y, t, dusk, y + field);
  }
}

static void print_at(int x, int y, const char *text) {
  font_move((unsigned)x, (unsigned)y);
  font_print(text);
}

static void print_number(uint32_t n) {
  char buf[11];
  char *p = buf + sizeof(buf);
  *--p = '\0';
  do {
    *--p = (char)('0' + n % 10u);
    n /= 10u;
  } while (n != 0u);
  font_print(p);
}

/* What is on screen, for a few seconds after a change; the readout ('D'). */
static void draw_labels(uint32_t t) {
  font_set_font(&font8x8);
  font_set_color(COL_TEXT);
  font_align(FONT_ALIGN_LEFT);
  if (t - s_hint_from < HINT_TICKS) {
    fb_fill_rect(0, 0, FB_CHUNKED_W, 12, COL_BLACK);
    print_at(6, 2, s_view == VIEW_DUAL ? "DUAL FIELD    SPACE=16 colours"
                                       : "16 COLOURS    SPACE=dual field");
  }
  if (g_show_timing) {
    fb_fill_rect(0, FB_CHUNKED_H - 12, 210, 12, COL_BLACK);
    print_at(6, FB_CHUNKED_H - 10, "DRAW ");
    print_number(s_draw_us);
    font_print(" C2P ");
    print_number(s_convert_us);
    font_print(" US");
  }
}

static void render_warning(void) {
  fb_chunked_clear(COL_BLACK);
  font_set_font(&font8x8);
  font_set_color(COL_TEXT);
  font_align(FONT_ALIGN_CENTER);
  const int x = FB_CHUNKED_W / 2;
  print_at(x, 30, "DUAL FIELD");
  print_at(x, 56, "WARNING: this demo flickers");
  print_at(x, 68, "25 times a second.");
  print_at(x, 86, "Flicker can cause seizures in");
  print_at(x, 98, "people with photosensitive");
  print_at(x, 110, "epilepsy.");
  print_at(x, 128, "An emulator may flicker more");
  print_at(x, 140, "slowly, which is worse.");
  print_at(x, 160, "SPACE=start    ESC=menu");
  fb_publish();
}

static void set_view(view_t view) {
  s_view = view;
  s_hint_from = ticks();
  /* An STE has finer colours, and its own pairs. */
  const int ste = (st_session_machine() & 0xF0u) == ST_MACHINE_STE ? 1 : 0;
  memcpy(s_pairs, sunset_pairs[ste][view == VIEW_DUAL ? 0 : 1], sizeof(s_pairs));
}

static void dualfield_init(void) {
  build_tables();
  s_start_us = time_us_32();
  s_draw_us = 0;
  s_view = VIEW_WARNING;
  palette_set(s_palette[0]);
}

static void dualfield_render_frame(void) {
  if (s_view == VIEW_WARNING) {
    render_warning();
    return;
  }
  /* Both fields of a pair show the same moment. */
  const uint32_t t = ticks();
  uint32_t t0 = time_us_32();
  draw_scene(t, 0);
  s_draw_us = time_us_32() - t0;
  s_convert_us = fb_last_convert_us();
  draw_labels(t);
  if (s_view == VIEW_SIXTEEN) {
    fb_publish();
    return;
  }
  fb_publish_field(FB_FIELD_A, s_palette[0]);
  draw_scene(t, 1);
  draw_labels(t);
  fb_publish_field(FB_FIELD_B, s_palette[1]);
}

static void dualfield_handle_key(const ikbd_key_event_t *k) {
  if (!k->is_press || k->scancode != SC_SPACE) {
    return;
  }
  if (s_view == VIEW_WARNING) {
    s_start_us = time_us_32();
  }
  set_view(s_view == VIEW_DUAL ? VIEW_SIXTEEN : VIEW_DUAL);
}

static void dualfield_teardown(void) { palette_init(); }

const demo_module_t demo_dualfield = {
    .name = "dualfield",
    .init = dualfield_init,
    .render_frame = dualfield_render_frame,
    .handle_key = dualfield_handle_key,
    .teardown = dualfield_teardown,
};

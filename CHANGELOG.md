# Changelog

<!-- Each new version starts with two lines for its users: what they gain or
     notice, in plain words. Highlights, no names of files or functions. -->

## v1.2.0 (unreleased)

Your app also works on a TT and a Falcon, and runs at 50 Hz on an ST or an STE from any country.
You can try it in an emulated Atari, without hardware, and its files stay in a folder of its own on the SD card.

### Before you update an app

- **Your app needs a folder name of its own on the SD card.** The build stops if the default
  `FOLDER` in `rp/src/aconfig.c` is still `/test` or a template's. An installed app keeps the
  folder it has stored, and a new name does not move the old one's files.
- If you keep your own `aconfig.c`, copy `forceDevFolder()` and its call (see "Settings"). If you
  keep your own `rp/src/CMakeLists.txt`, include `app_folder.cmake` as the template's does.

### On the Atari

- An ST or an STE (their Mega models too) whose TOS starts at 60 Hz, such as the US ones, runs
  at 50 Hz while the app does and gets 60 Hz back on the way out to GEM. At 60 Hz the YM lost a
  sixth of the sound and the full-screen copy did not fit in a frame. Not tried yet on a display
  that only takes 60 Hz; `VIDEO_FORCE_50HZ = 0` in `userfw.s` leaves the frequency alone.
- With TOS 1.00 to 1.04 the app no longer follows a cookie jar address an earlier program left
  behind: after a reset it could crash the start. The jar is read from TOS 1.06 up, the first
  with one.
- Leaving to GEM on an ST with 512 KB: what the app had saved of TOS's lay on top of its own
  variables there, so the way out put back garbage and the desktop never came.
  What it saves of TOS's now has a place of its own, `UFW_TOS_PALETTE` and `UFW_SAVE` in
  `userfw.s` (`$77F96`-`$77FD7`): an app that keeps data of its own there must move one of them.
- A key pressed or the mouse moved while the app started could leave the keyboard, the mouse and the
  joysticks dead until the next reset. They come back within a frame or two now.
- Leaving to GEM gives TOS its colours back, and the app no longer leaves the keyboard set to
  report the shift keys with every key (`_conterm`).
- SELECT held while switching on is looked at before anything else, the clock and the settings
  included, and a pressed button is read ten more times, so a glitch does not open Booster.

### TT and Falcon

- A TT or a Falcon that starts in one of its own video modes is switched to ST low while the app
  runs, and gets its mode and its colours back on the way out to GEM. With a mono monitor the app
  still returns to GEM with a message, as on an ST: it cannot show low res.
- Their screens keep their own frequency, about 60 Hz on VGA: what an app moves once a frame moves
  a fifth faster than on an ST. The sound does not follow the frame rate.
- The DMA sound chip plays on every machine that has one, as its `_SND` cookie reports: a TT
  and a Falcon as well as an STE and a Mega STE. Before, a TT played through the YM. The ST reports
  the chip to the RP with its other features (`CART_ST_FEATURE_DMA_SOUND`, `st_session_features()`).
- A TT's internal speaker is off while the app runs, and back as TOS had it on the way out to GEM.
- The demo menu's readout (the `D` key) also says which output plays the sound: `SND DMA` or
  `SND YM`.

By Neil Rackett, who tried his version on a real TT and a real Mega STE. Giving the mode back came
later and has only run in an emulated TT and Falcon. Nothing of this has run on a real Falcon yet.

### Settings

- The global settings' defaults are read within their table, and every stored setting is looked
  at, not only as many as there are defaults. Among an app's own settings, one it has no default
  for is still not kept, and a save drops it, as before.
- A stored key is read within its bounds.
- With the development UUID the app always uses its own default folder on the SD card. All the apps
  in development share that UUID and its settings, so one could use the folder another had stored.
  With the app's own UUID nothing changes.
- The template's folder is `/md-framebuffer-template`, and not `/test`, which the apps made from it
  copied and so shared. The demo menu plays `DEMO.YMS` from there; it read it from the card's root.
- Leaving for Booster (`st_session_return_to_booster()`) no longer writes the global settings, which
  are Booster's: it saves the app's own mode and jumps, as md-microfirmware-template does. Only the
  factory reset, SELECT held for 10 seconds, still erases them. Not tried yet on a real machine.

### Tools

- The firmware runs in an emulated Atari, with EmuMD, by Neil Rackett: see `emu/README.md`.
  `tools/dev/emu_tests.py` tests it there on an ST, an STE, a Mega STE, a TT and a Falcon.
- `tools/dev/stackdepth.py` gives one answer for one build. Before, it could report less stack
  than the build needs: measure again any figure a decision rests on.
- CI installs `stcmd` from atarist-toolkit-docker v1.5.0.
- `rp/build.sh` no longer deletes git's `index.lock` files before a build: one may belong to a git
  command still running in the repository. If a lock is in the way, git stops the build and names
  the file. An app made from this template has its own copy of the script: take the line out there too.

### Release

- A release of an app outside SidecarTridge's account no longer fails at the upload to its server:
  that step is skipped there, and without the AWS keys or with the development UUID.
- `desc/app.json` is valid JSON: a comma too many carried over into the descriptor every
  build makes from it.
- `make tag` checks the settings version first. It runs the new `make check-release`, which
  stops with an error unless `ACONFIG_VERSION_NUMBER` in `rp/src/include/aconfig.h` equals
  `RELEASE_ACONFIG_VERSION` in the `Makefile` (1), so a value used only while developing never
  reaches a release. An app that raises the version, to start its stored settings again from
  the defaults, raises both.
- `CLAUDE.md` says where the release UUID lives: the `APP_UUID` secret of the GitHub repository,
  used by CI on pull requests and on the tag, with the development UUID as the fallback and for
  local builds.

## v1.1.0 (2026-09-30)

### Sound

- The sound never tears and never repeats. The ST plays one VBL of samples per slice of
  the audio buffer and tells the RP which slice it plays; the RP writes only the slices
  ahead, from a timer interrupt, so a slow frame no longer holds the sound back. Before,
  the ST replayed a stale 20 ms of sound about four times a second even at 50 frames a
  second, and the last sample or two of every frame came from the next one.
- An app may take up to 80 ms between two calls to `audio_render_frame()`; a sample
  reaches the speaker at most 120 ms after its fill callback made it
  (`AUDIO_FIFO_SLICES`). When nothing is ready the last sample is held, never stale
  sound, and `audioUnderruns` counts it.

### Two profiles: 50 fps, or 25 fps with rich sound

- Apps choose at compile time between 50 frames a second with the sound as before (the YM at
  5,585 Hz, the DMA chip at 12,517 Hz), the default, and 25 frames a second with four times the
  YM's rate and twice the DMA chip's (21,943 Hz and 25,033 Hz): `APP_PROFILE=PROFILE_25FPS` when
  building (`rp/src/include/profile.h`). Story games with rich sound get the second; the ST
  keeps about 5 ms of each 25 fps frame free on a plain ST, and a mouse moved fast costs no
  frame there. The ST code is the same for both; `fb_publish()` paces the app at the profile's
  rate, and `.YMS` files and the built-in jingle keep their 5,585 Hz (the RP resamples them).
- The audio buffer in the cartridge window grows to 4 KB, the DMA ring in the ST's RAM to 4 KB
  (`$6F000`): `APP_FREE` starts at `$FA5180` (about 12.4 KB).
- The ST's stopwatch (`TIME_STUDY` in `userfw.s`, off by default) replaces the slack report:
  MFP Timer-A at 4 µs a tick, reported at points of the ST's loop on one timeline;
  `tools/dev/swd.py stopwatch` prints them.

### STE DMA sound

- On an STE or a Mega STE the sound plays through the DMA sound chip: 8-bit at 12,517 Hz, no
  interrupt per sample. The ST copies each VBL's samples into a ring in its RAM (below the
  screen pages); Timer-B stays off, which gives the ST 1.6 ms of every frame back: a mouse moved
  fast no longer costs frames there. A plain ST or Mega ST plays through the YM as before, from
  the same firmware.
- Apps give 8-bit PCM at any rate (`audio_play_pcm_loop()`, `audio_set_pcm_callback()`) or YM
  pairs as before; either plays on both outputs, converted on the RP. `audio_prefer_ym()` keeps
  an STE on the YM; `tools/wav_to_ym4.py --mode pcm` writes PCM headers.

### Games

- Two small games, on the public APIs only, as the reference for starting a game: Arena (the
  joystick: grab gems, shoot enemies, three lives) and Zap (the mouse: the left button zaps
  enemies, the right one takes gems; the HUD lights L and R while they are held). They are
  entries 6 and 7 of the demo menu, and `examples/mini_game` builds a firmware that boots
  straight into one. They draw again only what moved, and compute their tune and sound
  effects as they play.
- `tools/png_to_bitmap.py` turns an indexed PNG (16 colours, one of them transparent) into
  `FB_BITMAP`s for `fb_blit()` / `fb_blit_key()`, a whole image or cut into tiles, with its
  palette for `palette_set()`. Plain Python, no Pillow.
- The demo menu is centred on the screen.

### Blitter

- On an STE or a Mega STE the blitter copies each frame to the screen instead of the 68000,
  which gives the ST about 1.4 ms of every frame back (measured on a Mega STE). Where the YM plays the sound (a plain
  ST, a Mega ST fitted with a blitter) the 68000 still copies: the blitter holds the CPU off,
  and the YM's samples come late and sound rough. `fb_set_copy_mode()` picks either; the
  blitter on a Mega ST gives an app without sound about 3 ms more.
- The ST reports whether it has a blitter (`st_session_features()`).

### Mouse and joysticks

- Apps get the mouse and both joysticks next to the keyboard, decoded on the RP: pick an
  input mode with `ikbd_set_input_mode()` (keyboard only, the default; mouse; mouse and
  joystick 1; two joysticks) and read `ikbd_read_mouse()` / `ikbd_read_joystick()` once a
  frame. Clicks and fire presses shorter than a frame are never missed. The mode survives an
  ST reset and a keyboard unplugged and plugged back in; keys held when it went away are
  released.
- The RP now sends the IKBD its commands: the ST passes on whatever the RP puts in the
  cartridge window (`ikbd_send_commands()` for other settings). At boot the ST no longer
  switches the mouse and joysticks off itself.
- Bytes lost between the keyboard and the app are detected (the ST reports how many it read
  every frame) and never turn mouse data into keys.
- A new menu entry, the input test, shows the mouse, both joysticks, the keys and the
  counters of the input path.
- Every IKBD byte costs the ST an interrupt. With the full-screen blit and the sound, a mouse
  moved fast makes the frame rate dip to 30-40 a second; the sound stays clean.
  The ST's stopwatch (`TIME_STUDY` in `userfw.s`) measures how much of each frame the ST has left.
- The release of keypad Enter is no longer dropped.

### For developers

- `tools/dev/`: build, flash and verify the RP from the host through a Raspberry Pi Debug Probe,
  capture its debug console, read its counters and heap while it runs, grab the framebuffer as a
  PNG (what the ST shows, one frame or two consecutive ones), press SELECT, and explain a crash
  or halt it for a postmortem. In debug builds a mailbox lets the host type on the ST's keyboard
  and send the app commands (`devhooks.h`), and `swd.py ikbd-log` records the keyboard's byte
  stream. `tools/dev/README.md` describes them.
- Host tests: `make -C tests/host test` checks the pure logic on the host, and CI runs it on
  every pull request: the blits' clipping, the framebuffer layout from the chunky buffer to
  the ST's screen, the agreement of the ST's and the RP's copies of every shared constant, the
  sample converter, the audio slices, the DMA sound output and the IKBD decoder.
- The cartridge window's layout lives in one m68k include, `inc/sidecart_layout.s`, which
  `main.s` and `userfw.s` share; `userfw.s` no longer repeats its addresses.

## v1.0.0beta (2026-06-04)

First release of md-framebuffer-template.

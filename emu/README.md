# The firmware in Hatari (EmuMD)

[EmuMD](https://github.com/neilrackett/emumd), by [Neil Rackett](https://neilrackett.com/atarist),
builds this firmware's own C code for the computer as a
`.mdfw` and runs it in its fork of Hatari, with a Multi-device on the cartridge port: the ST boots
the firmware's cartridge image, and a folder stands in for the microSD card. Use it for an app's
logic, its screens and its input, on every machine Hatari emulates, before the device.

It times nothing (the emulated Multi-device is infinitely fast) and has no PIO, DMA, XIP stream or
Thumb code. Timing, the bus, the sound as heard and sign-off stay on the device, with the tools in
`tools/dev/`.

## Set-up

macOS: `brew install cmake sdl2 libpng pkg-config`. The firmware build does not fetch EmuMD; ask for it:

```sh
git submodule update --init --checkout emu/emumd
tools/dev/build_hatari_fork.sh                    # EmuMD's Hatari, once
mkdir -p emu/tos emu/sd
ln -s "<your TOS 1.62 UK image>" emu/tos/tos162uk.img
```

`emu/tos/` and `emu/sd/` (the emulated card) are not committed.

## Build and run

```sh
tools/dev/mdfw.sh build                           # build/framebuffer-template.mdfw
tools/dev/mdfw.sh run                             # a window: an STE with TOS 1.62
tools/dev/mdfw.sh run --machine st --tos <image>  # a plain ST
```

After changing `target/atarist/`, rebuild it first (`target/atarist/build.sh`): the plugin takes the
cartridge image from `rp/src/include/target_firmware.h`.

## Test

```sh
export TOS_DIR="<the folder with your TOS images>"   # named as in emu.py's MACHINES
tools/dev/emu_tests.py build                      # after target/atarist/build.sh, if that changed
tools/dev/emu_tests.py run                        # every test, on four machines
tools/dev/emu_tests.py run --machine st-512k --test leave
```

`emu_tests.py` holds this app's tests: the picture on the screen, the dual field, the way out to GEM,
typing while the app starts, the question before leaving for Booster, a stale cookie jar on an
old TOS, and the app's own folder on the card. They run the Hatari that `build_hatari_fork.sh` built; `EMUMD_HATARI` names
another one. Replace them with your app's; `emu.py` is shared with
md-microfirmware-template, so keep it as it is.

## What stands in for the RP2040

- `fb_workers.c`: the framebuffer's Thumb workers as the C they stand for.
- `template_extra.c`: `commemul_latest()` and `commemul_getOverruns()` on EmuMD's ROM3 ring, and
  `select_poll()`, never pressed.
- `include/hardware/interp.h`: the interpolator, as far as the demos use it.

Addresses are 64 bits here: a cast that cuts one fails the build, so keep what derives from the
cartridge window or flash in `uintptr_t`. In the firmware, `EMUMD` selects the host's way where the
device's cannot work: the core 1 dispatcher (`fb_chunked.c`) and the copy of the cartridge image
(`memfunc.h`).

#!/usr/bin/env python3
"""Test this firmware in an emulated Atari, with EmuMD by Neil Rackett.

    emu_tests.py check                      # only parse the sources, no build
    emu_tests.py build [--jobs 2]           # the plugin, from a copy of rp/src
    emu_tests.py run [--machine st ...]     # the tests
    emu_tests.py selftest                   # the picture check on its own

emu.py has what any app shares, and what EmuMD cannot test. This file is the
app's own: replace its tests with yours, and keep emu.py as it is.

- picture: a still screen, every pixel and colour of a screenshot against the
  framebuffer and the palette the cartridge serves;
- leave: 50 Hz while the app runs, and on the way out to GEM TOS's vectors,
  screen and frequency as they were, with the ST still running;
- cookies: a TOS with no cookie jar, and what an old program left in its place.
"""
import os
import sys
import time

from emu import MACHINES, find_pixels, main, read_png

DEFAULT_MACHINES = ["st", "st-512k", "ste", "megaste"]

PORT = []  # the sources are written for both: see emu/README.md

INI = """; Written by tools/dev/emu_tests.py.
[firmware]
name = framebuffer-template
template = sidecartridge
uuid = {uuid}
version = {version}
output = build/plugin.mdfw

[sources]
files =
    window.c
    src/*.c
    src/settings/settings.c
    {repo}/emu/*.c

[compile]
include =
    src
    src/include
    src/settings
    {repo}/emu/include
defines =
    _DEBUG=1
    PICO_FLASH_ASSUME_CORE0_SAFE=1
cflags = -O2 -include {work}/prefix.h -Werror=pointer-to-int-cast -Werror=int-to-pointer-cast
"""

# The cartridge window (target/atarist/src/inc/sidecart_layout.s).
PALETTE, FRAMEBUFFER = 0x4040, 0x8300
CHUNK, CHUNKS, ROW, HEIGHT = 48, 666, 160, 200

# userfw's state (UFW_* in target/atarist/src/userfw.s).
VBL_COUNT = (0x77F90, 2)
TOS_PALETTE, SAVE, VBL_SAVE, PHYSBASE_SAVE = 0x77F96, 0x77FB8, 0x77FE0, 0x77FE8

# The vectors userfw takes, in the order of its save area; $70 is kept apart.
VECTORS = (0x68, 0x110, 0x114, 0x118, 0x120, 0x134)
SYNC, SHIFTER_PALETTE, V_BAS_AD = 0xFF820A, 0xFF8240, 0x44E

ESC, KEY_5 = 0x01, 0x06

# TOS has a cookie jar from 1.06 up; an older one leaves COOKIES as it finds it.
COOKIES, OLD_JAR = 0x5A0, 0x40000
MACHINE = (0x77F80, 2)  # UFW_MACHINE: what userfw told the RP, 0 for an ST


def words(data):
    return [data[i] << 8 | data[i + 1] for i in range(0, len(data), 2)]


def rgb(word, ste):
    """A palette word as Hatari draws it; an ST has 3 bits a colour."""
    levels = [(word >> shift & 7) << 1 | (word >> shift >> 3 & 1 if ste else 0)
              for shift in (8, 4, 0)]
    return bytes(level * 17 for level in levels)


def framebuffer_rows(window, ste):
    """The framebuffer as the ST shows it, in RGB: the cartridge has its
    48-byte chunks in reverse order, then the last 32 bytes (cart_shared.h)."""
    data = window[FRAMEBUFFER:FRAMEBUFFER + ROW * HEIGHT]
    picture = b"".join(data[i * CHUNK:(i + 1) * CHUNK] for i in reversed(range(CHUNKS)))
    picture += data[CHUNKS * CHUNK:]
    colours = [rgb(word, ste) for word in words(window[PALETTE:PALETTE + 32])]
    rows = []
    for y in range(HEIGHT):
        planes = words(picture[y * ROW:(y + 1) * ROW])
        row = bytearray()
        for group in range(0, len(planes), 4):
            for bit in range(15, -1, -1):
                row += colours[sum((planes[group + p] >> bit & 1) << p for p in range(4))]
        rows.append(bytes(row))
    return rows


def app_runs(emulator, report, boot):
    """Waits until userfw counts frames."""
    end = time.time() + boot
    while time.time() < end:
        before = emulator.peek(*VBL_COUNT)
        time.sleep(0.5)
        counts = [emulator.peek(*VBL_COUNT) for _ in range(3)]
        if len({before, *counts}) > 2:
            return report.add(True, "the app runs")
    return report.add(False, "the app runs", "its frame counter stands still")


def press(emulator, code):
    emulator.send("hatari-event keypress 0x%02x" % code)


def test_picture(emulator, report, machine, boot):
    if not app_runs(emulator, report, boot):
        return
    press(emulator, KEY_5)  # the input test: nothing moves until something is pressed
    time.sleep(3)
    ste = MACHINES[machine][2] >> 16 == 1
    place = None
    for _ in range(10):
        before = emulator.cartridge()
        shot = emulator.screenshot("input-test")
        if before[FRAMEBUFFER:] == emulator.cartridge()[FRAMEBUFFER:]:
            place = find_pixels(read_png(shot), framebuffer_rows(before, ste), 3)
            break
        time.sleep(0.5)
    report.add(place is not None, "the screen shows the framebuffer, pixel by pixel",
               "scale %dx%d at %d,%d" % place if place else "see input-test.png")
    report.add(emulator.alive(VBL_COUNT), "the ST is running")


def saved(emulator):
    """What userfw keeps of TOS while it runs: {vector: value} and the screen."""
    area = emulator.peek(SAVE, 32)
    kept = {vector: int.from_bytes(area[i * 4:i * 4 + 4], "big")
            for i, vector in enumerate(VECTORS)}
    kept[0x70] = emulator.long(VBL_SAVE)
    return kept, area[29], emulator.long(PHYSBASE_SAVE)


def test_leave(emulator, report, machine, boot):
    if not app_runs(emulator, report, boot):
        return
    kept, sync, screen = saved(emulator)
    report.add(emulator.peek(SYNC, 1)[0] & 2 == 2, "50 Hz while the app runs")
    press(emulator, ESC)
    time.sleep(3)
    now = {vector: emulator.long(vector) for vector in kept}
    for vector in sorted(kept):
        report.add(now[vector] == kept[vector], "vector $%03X is TOS's again" % vector,
                   "$%08X, kept $%08X" % (now[vector], kept[vector]))
    base = emulator.long(V_BAS_AD)
    report.add(base == screen, "TOS's screen is back", "$%06X, kept $%06X" % (base, screen))
    got = emulator.peek(SYNC, 1)[0]
    report.add(got & 2 == sync & 2, "TOS's frequency is back", "$%02X, kept $%02X" % (got, sync))
    report.add(emulator.alive(), "the ST is running")
    time.sleep(10)
    report.look.append(emulator.screenshot("gem"))


def test_cookies(emulator, report, machine, boot):
    """An address an earlier program left in COOKIES: the app must start, on an
    ST, whatever it points to."""
    if MACHINES[machine][3] >= 0x0106 or not app_runs(emulator, report, boot):
        return
    jar = b"_MCH" + (0x00010010).to_bytes(4, "big") + bytes(8)
    for name, pointer in (("an odd address", 0x12345), ("a Mega STE's jar", OLD_JAR)):
        emulator.poke(OLD_JAR, jar)
        emulator.poke(COOKIES, pointer.to_bytes(4, "big"))
        emulator.poke(MACHINE[0], b"\xff\xff")
        emulator.send("hatari-shortcut warmreset")
        time.sleep(2)
        report.add(app_runs(emulator, report, boot), name + ": the app starts after a reset")
        left = emulator.long(COOKIES) == pointer and emulator.peek(OLD_JAR, len(jar)) == jar
        report.add(left, name + ": it was there after the reset", "or this proves nothing")
        got = int.from_bytes(emulator.peek(*MACHINE), "big")
        report.add(got == 0, name + ": the machine is an ST", "$%04X" % got)
        emulator.poke(COOKIES, bytes(4))  # a clean start for the next case
        emulator.send("hatari-shortcut coldreset")
        time.sleep(2)
        if not app_runs(emulator, report, boot):
            return


TESTS = {"picture": test_picture, "leave": test_leave, "cookies": test_cookies}


if __name__ == "__main__":
    sys.exit(main(__doc__.split("\n\n")[0], PORT, INI, TESTS, DEFAULT_MACHINES))

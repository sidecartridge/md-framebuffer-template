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
  palette, screen and frequency as they were, with the ST still running;
- fields: in the dual field demo, every frame is one field in its own palette,
  also when a pair is late, after an ST reset and on the way back to the menu;
- keys: keys typed while the app starts do not leave the keyboard dead;
- booster: B in the menu asks first, leaves only when Return says so, and leaves
  Booster's global settings as they were, byte by byte;
- cookies: a TOS with no cookie jar, and what an old program left in its place;
- folder: the app uses its own folder on the card, whatever another one stored.
"""
import os
import struct
import sys
import time

# The Hatari of tools/dev/build_hatari_fork.sh, unless another one is named.
os.environ.setdefault("EMUMD_CACHE", os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "builds", "emumd-cache"))

from emu import MACHINES, Emulator, find_pixels, main, read_png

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

# userfw's start, and the last frame its loop has copied (UFW_LAST_FRAME in
# target/atarist/src/userfw.s): a loop that hangs stops it, while the VBL
# interrupt's own counter would go on.
USERFW = 0xFA0800
LAST_FRAME = (0x77FF0, 2)
# The IKBD bytes it has read (UFW_IKBD_COUNT), and the starts test_keys makes.
IKBD_COUNT, STARTS = (0x77FFA, 2), 4

VECTORS = (0x68, 0x70, 0x110, 0x114, 0x118, 0x120, 0x134)  # the ones userfw takes
SYNC, V_BAS_AD, CONTERM = 0xFF820A, 0x44E, 0x484
SHIFTER_PALETTE = (0xFF8240, 32)
# userfw's Setscreen call, the last thing it does: move.l UFW_PHYSBASE_SAVE,
# -(sp), twice. By then it has put everything else back.
SETSCREEN = bytes.fromhex("2f3900077fe82f3900077fe8")
TOS_HERTZ = {"st": 60, "st-512k": 60, "ste": 60, "megaste": 60}  # US images

ESC, KEY_5, KEY_8, SPACE, SHIFT = 0x01, 0x06, 0x09, 0x39, 0x2A
KEY_B, RETURN, UP = 0x30, 0x1C, 0x48

# The menu's "Leave for Booster?" window (draw_ask_booster in demo_menu.c).
ASK_X, ASK_Y, ASK_W, ASK_H = 40, 78, 240, 48
# What EmuMD logs at the jump to Booster, which it does not have; the global
# settings in its flash file (GLOBAL_CONFIG_FLASH in memmap_rp.ld); and the code
# the ST waits and cold-resets in, from its own RAM (UFW_RESET_STUB in userfw.s).
JUMP = b"the firmware jumped to the Booster"
GLOBAL_SETTINGS, SECTOR = 0x1FF000, 4096
RESET_STUB, RESET_STUB_SIZE = 0x77F00, 28

# The dual field (UFW_FIELD_* in userfw.s): all four pages and the DMA ring,
# the entries of the two pairs, whether a pair is on screen, and the VBLs a
# frame takes at least (UFW_VBLS_A_FRAME).
FIELD_RAM, FIELD_RAM_SIZE = 0x5F000, 0x21000
FIELD_ENTRIES, FIELD_SIZE, FIELD_ON, FIELD_NEXT = 0x77D00, 64, (0x77E00, 2), 0x77E02
VBLS_A_FRAME = 0x77F8A
FIELD_TAKEN, VBL_COUNT = 0x77E06, 0x77F90  # UFW_FIELD_TAKEN, UFW_VBL_COUNT
FLICKER_LIMIT = 64  # of 255: brightness between the two fields of a pixel

# TOS has a cookie jar from 1.06 up; an older one leaves COOKIES as it finds it.
COOKIES, OLD_JAR = 0x5A0, 0x40000
MACHINE = (0x77F80, 2)  # UFW_MACHINE: what userfw told the RP, 0 for an ST

# The app's folder (aconfig.c's default), and another app's. EmuMD gives the app
# the first settings sector (CONFIG_FLASH in memmap_rp.ld); the number is
# ACONFIG_MAGIC_NUMBER and ACONFIG_VERSION_NUMBER in aconfig.h.
OWN_FOLDER, OTHER_FOLDER = "md-framebuffer-template", b"emutest"
FLASH_SIZE, APP_SETTINGS, SETTINGS_MAGIC = 2 << 20, 0x1E0000, 0x1234 << 16 | 1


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
    return planar_rows(picture, window[PALETTE:PALETTE + 32], ste)


def planar_rows(picture, palette, ste):
    """An ST low resolution picture in RGB rows."""
    colours = [rgb(word, ste) for word in words(palette)]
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
    """Waits until userfw copies frames."""
    end = time.time() + boot
    while time.time() < end:
        before = emulator.peek(*LAST_FRAME)
        time.sleep(0.5)
        counts = [emulator.peek(*LAST_FRAME) for _ in range(3)]
        if len({before, *counts}) > 2:
            return report.add(True, "the app runs")
    return report.add(False, "the app runs", "it copies no frames")


def read(path):
    with open(path, "rb") as handle:
        return handle.read()


def press(emulator, code):
    emulator.send("hatari-event keypress 0x%02x" % code)


def test_picture(emulator, report, machine, boot):
    """The app starts, takes a key and the ST shows what it drew. Must fail:
    emu.py's selftest, with one wrong pixel and with two palette entries
    swapped; and the menu, which never stands still."""
    if not app_runs(emulator, report, boot):
        return
    still_picture(emulator, report, MACHINES[machine][2] >> 16 == 1)


def still_picture(emulator, report, ste):
    press(emulator, KEY_5)  # the input test: nothing moves until something is pressed
    time.sleep(3)
    place = None
    for _ in range(10):
        before = emulator.cartridge()
        shot = emulator.screenshot("input-test")
        if before[FRAMEBUFFER:] == emulator.cartridge()[FRAMEBUFFER:]:
            rows = framebuffer_rows(before, ste)
            colours = {row[x:x + 3] for row in rows for x in range(0, len(row), 3)}
            report.add(len(colours) > 4, "the input test came up, and stands still",
                       "%d colours" % len(colours))
            place = find_pixels(read_png(shot), rows, 3)
            break
        time.sleep(0.5)
    report.add(place is not None, "the screen shows the framebuffer, pixel by pixel",
               "scale %dx%d at %d,%d" % place if place else "see input-test.png")
    report.add(emulator.alive(LAST_FRAME), "the ST goes on copying frames")


def test_leave(emulator, report, machine, boot):
    """The way out to GEM. TOS's vectors are read when userfw
    starts, before it takes them, not from userfw's own copy, which could be the damaged one.
    Must fail: v1.1.0 on st-512k, where userfw saved TOS's vectors over its own
    variables, put back garbage, and the desktop never came."""
    if not app_runs(emulator, report, boot):
        return
    # Not CA_INIT's address: an older TOS jumps there with its flag bits in the PC.
    path = emulator.peek_when(USERFW, 0, 0x600)
    colours = emulator.peek_when(USERFW + 6, *SHIFTER_PALETTE)  # its second instruction
    emulator.send("hatari-shortcut warmreset")
    low = read(emulator.result(path, 0x600, boot))
    palette = read(emulator.result(colours, 32, boot))
    tos = {vector: int.from_bytes(low[vector:vector + 4], "big") for vector in VECTORS}
    screen = int.from_bytes(low[V_BAS_AD:V_BAS_AD + 4], "big")
    if not app_runs(emulator, report, boot):
        return
    report.add(emulator.peek(SYNC, 1)[0] & 2 == 2, "50 Hz while the app runs")
    window = emulator.cartridge()
    if not report.add(window.count(SETSCREEN) == 1, "userfw's Setscreen call is found"):
        return
    at_exit = emulator.peek_when(0xFA0000 + window.index(SETSCREEN), *SHIFTER_PALETTE)
    press(emulator, ESC)
    report.add(read(emulator.result(at_exit, 32)) == palette, "TOS's palette is back")
    time.sleep(3)
    for vector in VECTORS:
        now = emulator.long(vector)
        report.add(now == tos[vector], "vector $%03X is TOS's again" % vector,
                   "$%08X, was $%08X" % (now, tos[vector]))
    base = emulator.long(V_BAS_AD)
    shown = emulator.peek(0xFF8201, 1)[0] << 16 | emulator.peek(0xFF8203, 1)[0] << 8
    report.add(base == shown == screen, "TOS's screen is back",
               "$%06X, shown $%06X, was $%06X" % (base, shown, screen))
    got = emulator.peek(SYNC, 1)[0]
    hertz = 50 if got & 2 else 60
    report.add(hertz == TOS_HERTZ[machine], "TOS's frequency is back", "%d Hz" % hertz)
    report.add(not emulator.peek(CONTERM, 1)[0] & 8, "the keyboard is as TOS leaves it (_conterm)")
    report.add(emulator.alive(), "the ST is running")
    time.sleep(10)
    report.look.append(emulator.screenshot("gem"))


def frame_shown(emulator, name):
    """At the start of a VBL interrupt: a screenshot of the frame that has just
    been shown, the shifter's palette, still that frame's, and the ST's RAM."""
    files = [os.path.join(emulator.work, name + end) for end in (".ram", ".pal", ".png")]
    for path in files:
        if os.path.exists(path):
            os.remove(path)
    script = os.path.join(emulator.work, name + ".ini")
    with open(script, "w") as handle:
        handle.write("savebin %s $%x %d\nsavebin %s $%x 32\nscreenshot %s\n" % (
            files[0], FIELD_RAM, FIELD_RAM_SIZE, files[1], SHIFTER_PALETTE[0], files[2]))
    emulator.send("hatari-debug breakpoint pc = $%x :once :trace :file %s" % (
        emulator.long(0x70), script))
    return [emulator.result(path, size)
            for path, size in zip(files, (FIELD_RAM_SIZE, 32, 100))]


def held(palette, ste):
    """What the shifter keeps of a palette: an ST has no fourth bit."""
    return [word & (0xFFF if ste else 0x777) for word in words(palette)]


def brightness(colour):
    return (299 * colour[0] + 587 * colour[1] + 114 * colour[2]) / 1000


def check_fields(emulator, report, ste, name, frames=8):
    """Each frame must be one page of a pair in that entry's palette."""
    seen, pictures, wrong, flicker, compared = set(), set(), 0, 0, 0
    for number in range(frames):
        ram, palette, shot = frame_shown(emulator, "field-%d" % number)
        ram, palette, screen = read(ram), read(palette), read_png(shot)
        found = None
        fields = []
        for entry in range(4):
            at = FIELD_ENTRIES + entry * FIELD_SIZE - FIELD_RAM
            page = int.from_bytes(ram[at + 32:at + 36], "big") - FIELD_RAM
            picture = ram[page:page + ROW * HEIGHT]
            rows = planar_rows(picture, ram[at:at + 32], ste)
            fields.append(rows)
            if held(ram[at:at + 32], ste) == held(palette, ste) and find_pixels(screen, rows, 3):
                found = entry
                pictures.add(picture)
        if found is None:
            wrong += 1
            continue
        seen.add(found & 1)
        pair = found & 2
        at = FIELD_NEXT - FIELD_RAM
        if int.from_bytes(ram[at:at + 2], "big") // FIELD_SIZE & 2 != pair:
            continue  # the last of its pair: field A's page is being filled again
        compared += 1
        flicker = max([flicker] + [
            abs(brightness(a[x:x + 3]) - brightness(b[x:x + 3]))
            for a, b in zip(fields[pair], fields[pair + 1]) for x in range(0, len(a), 3)
            if a[x:x + 3] != b[x:x + 3]])
    report.add(wrong == 0, name + ": every frame is one field in its own palette",
               "%d of %d are not" % (wrong, frames) if wrong else "")
    report.add(seen == {0, 1} and len(pictures) > 2, name + ": both fields show, and they move",
               "fields %s, %d pictures" % (sorted(seen), len(pictures)))
    report.add(compared and flicker <= FLICKER_LIMIT, name + ": the two fields are close in brightness",
               "%.0f of 255 at most, in %d frames" % (flicker, compared))


def fields_rate(emulator, seconds=4):
    """The share of the VBLs that took a new field."""
    def both():  # the two counters, read at once
        ram = emulator.peek(VBL_COUNT, LAST_FRAME[0] + 2 - VBL_COUNT)
        return words(ram)[0], words(ram)[-1]
    first = both()
    time.sleep(seconds)
    last = both()
    vbls, fields = (last[i] - first[i] & 0xFFFF for i in (0, 1))
    return fields / max(vbls, 1)


def fields_on(emulator, want, timeout=5):
    end = time.time() + timeout
    while time.time() < end:
        if (emulator.peek(*FIELD_ON) != bytes(2)) == want:
            return True
        time.sleep(0.1)
    return False


def test_fields(emulator, report, machine, boot):
    """The dual field demo. Must fail: userfw with the palette and the address
    of the same field in one VBL, as if the shifter took both at once."""
    ste = MACHINES[machine][2] >> 16 == 1
    if not app_runs(emulator, report, boot):
        return
    # Every frame drawn, at the ST's speed: fast forward skips most of them.
    emulator.send("hatari-option --fast-forward off")
    emulator.send("hatari-option --frameskips 0")
    press(emulator, KEY_8)
    report.add(not fields_on(emulator, True, 3), "the warning waits for a key")
    report.look.append(emulator.screenshot("warning"))
    press(emulator, SPACE)
    if not report.add(fields_on(emulator, True), "SPACE starts the fields"):
        return
    rate = fields_rate(emulator)
    if MACHINES[machine][2] >> 16 == 0:  # with Timer-B the copy barely fits a VBL
        print("  new fields in %.0f%% of the VBLs: measure it on a real ST" % (100 * rate))
    else:
        report.add(rate > 0.9, "a new field almost every VBL", "%.0f%% of them" % (100 * rate))
    check_fields(emulator, report, ste, "on time")
    for late in (2, 3):  # field B then comes when field A's turn has passed
        emulator.poke(VBLS_A_FRAME, late.to_bytes(2, "big"))
        check_fields(emulator, report, ste, "a frame every %d VBLs" % late)
    emulator.poke(VBLS_A_FRAME, (1).to_bytes(2, "big"))

    press(emulator, SPACE)
    report.add(fields_on(emulator, False), "SPACE again: 16 colours")
    report.look.append(emulator.screenshot("sixteen"))
    # As an app that publishes field A and then an ordinary frame leaves it.
    path = os.path.join(emulator.work, "lone.bin")  # no poke(): userfw may
    with open(path, "wb") as handle:                 # change it before the check
        handle.write((1).to_bytes(2, "big"))
    emulator.send("hatari-debug loadbin %s $%x" % (path, FIELD_TAKEN))
    time.sleep(0.5)
    pages = {emulator.peek(0xFF8203, 1) for _ in range(20)}
    report.add(len(pages) == 2, "a field A alone does not stop the picture", "%d pages shown" % len(pages))
    press(emulator, SPACE)
    report.add(fields_on(emulator, True), "and the fields again")
    emulator.send("hatari-shortcut warmreset")
    time.sleep(2)
    if not app_runs(emulator, report, boot):
        return
    report.add(fields_on(emulator, False), "an ST reset goes back to the menu")
    press(emulator, KEY_8)
    time.sleep(1)
    press(emulator, SPACE)
    report.add(fields_on(emulator, True), "the fields start after the reset")
    press(emulator, ESC)
    report.add(fields_on(emulator, False), "ESC leaves them")
    time.sleep(1)
    still_picture(emulator, report, ste)


def test_keys(emulator, report, machine, boot):
    """Typing through the start of the app. Must fail: userfw_vbl
    without its check of the ACIA, where a byte that came while the IKBD settled
    blocked every later one."""
    if not app_runs(emulator, report, boot):
        return
    emulator.send("hatari-option --fast-forward off")
    press(emulator, SHIFT)
    report.add(key_arrives(emulator), "a key arrives")
    for _ in range(40):  # and back to back while it runs
        press(emulator, SHIFT)
    report.add(key_arrives(emulator), "a key arrives after many")
    dead = 0
    for _ in range(STARTS):
        emulator.send("hatari-shortcut warmreset")
        # Until userfw copies frames, however slow the emulator: its counter
        # may still be the last run's for a moment, so 3 seconds at least.
        start, before = time.time(), None
        while time.time() < start + boot:
            for _ in range(20):  # back to back: the gap to hit is 80 ms
                press(emulator, SHIFT)
            now = emulator.peek(*LAST_FRAME)
            if time.time() > start + 3 and before not in (None, now):
                break
            before = now
        if not app_runs(emulator, report, boot):
            return
        dead += not key_arrives(emulator)
    report.add(dead == 0, "a key arrives after each start with keys typed",
               "%d of %d starts left the keyboard dead" % (dead, STARTS) if dead else "")


def key_arrives(emulator):
    """Whether userfw reads the two bytes of a key (IKBD_COUNT)."""
    before = emulator.peek(*IKBD_COUNT)
    press(emulator, SHIFT)
    time.sleep(0.5)
    return emulator.peek(*IKBD_COUNT) != before


def asks(emulator, want):
    """Waits until the window is in the framebuffer, or is not: its dotted
    border, and nothing but the background between it and the text."""
    for _ in range(20):
        window = emulator.cartridge()
        rows = framebuffer_rows(window, False)
        white, ground = (rgb(words(window[PALETTE:PALETTE + 32])[i], False) for i in (0, 15))
        def pixels(y):
            return [rows[y][x * 3:x * 3 + 3] for x in range(ASK_X, ASK_X + ASK_W)]
        dots = [white if (ASK_X + x + ASK_Y) % 2 else ground for x in range(ASK_W)]
        inside = all(pixels(ASK_Y + y)[2:-2] == [ground] * (ASK_W - 4) for y in range(1, 10))
        if (pixels(ASK_Y) == dots and inside) == want:
            return True
        time.sleep(0.2)
    return False


def menu_panel(emulator):
    """The menu's list, which stands still while the picture behind it turns."""
    rows = framebuffer_rows(emulator.cartridge(), False)
    return [row[48 * 3:272 * 3] for row in rows[38:162]]


def global_settings(emulator):
    """Booster's settings in the firmware's flash. EmuMD writes its file when
    the device loses its power: at a cold reset."""
    if os.path.exists(emulator.flash):
        os.remove(emulator.flash)
    emulator.send("hatari-shortcut coldreset")
    return read(emulator.result(emulator.flash, GLOBAL_SETTINGS + SECTOR))[GLOBAL_SETTINGS:][:SECTOR]


def test_booster(emulator, report, machine, boot):
    """B in the menu. Must fail: the menu that left for Booster at once, and a
    way out that writes the global settings. The jump itself needs a device."""
    if not app_runs(emulator, report, boot):
        return
    settings = global_settings(emulator)
    time.sleep(2)
    if not app_runs(emulator, report, boot):
        return
    log = os.path.join(emulator.work, "hatari.log")
    report.add(asks(emulator, False), "the menu shows no question")
    panel = menu_panel(emulator)
    emulator.send("hatari-event keydown 0x%02x" % SHIFT)
    emulator.send("hatari-event keydown 0x%02x" % KEY_B)
    if not report.add(asks(emulator, True), "B asks"):
        return
    time.sleep(1)
    report.add(asks(emulator, True), "B and another key held down answer nothing")
    for key in (KEY_B, SHIFT):
        emulator.send("hatari-event keyup 0x%02x" % key)
    time.sleep(0.5)
    report.add(asks(emulator, True), "nor do they when they are let go")
    report.look.append(emulator.screenshot("ask"))
    press(emulator, KEY_5)
    time.sleep(1)
    report.add(asks(emulator, True), "another key leaves the question there")
    for name, key in (("Esc", ESC), ("a cursor key", UP)):
        press(emulator, key)
        report.add(asks(emulator, False), name + " goes back to the menu")
        report.add(menu_panel(emulator) == panel, "the menu is whole, on the same line")
        report.add(emulator.alive(LAST_FRAME), "the menu goes on")
        press(emulator, KEY_B)
        report.add(asks(emulator, True), "B asks again")
    report.add(JUMP not in read(log), "nothing has left for Booster yet")
    stub = emulator.peek_when(RESET_STUB, RESET_STUB, RESET_STUB_SIZE)
    press(emulator, RETURN)
    window = emulator.cartridge()
    report.add(window.count(read(emulator.result(stub, RESET_STUB_SIZE))) == 1,
               "Return: the ST goes to its cold reset")
    end = time.time() + boot
    while time.time() < end and JUMP not in read(log):
        time.sleep(0.5)
    report.add(JUMP in read(log), "the firmware jumps to Booster")
    after = global_settings(emulator)
    report.add(b"BOOT_FEATURE" in settings and after == settings,
               "Booster's global settings are the same, byte by byte",
               "%d bytes differ" % sum(a != b for a, b in zip(settings, after)))


def test_cookies(emulator, report, machine, boot):
    """An address an earlier program left in COOKIES: the app must start, on an
    ST, whatever it points to. Must fail: before userfw checked TOS's version,
    each case halted the CPU, the odd address with an address error and the
    false jar because the app read the sound chip of an STE."""
    if MACHINES[machine][3] >= 0x0106:
        print("  no check: this TOS has a cookie jar")
        return
    if not app_runs(emulator, report, boot):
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


class WithFlash(Emulator):
    """An emulator that starts with this flash. Emulator names its file, in a
    folder it has just emptied, before it starts Hatari."""
    def __init__(self, machine, work, contents):
        self.contents = contents
        super().__init__(machine, work)

    def __setattr__(self, name, value):
        super().__setattr__(name, value)
        if name == "flash":
            with open(value, "wb") as handle:
                handle.write(self.contents)


def test_folder(emulator, report, machine, boot):
    """Apps in development share the UUID and the settings: one that starts with
    another app's folder stored must use its own. Must fail: aconfig.c without
    the call to forceDevFolder()."""
    def card(emulator):
        return os.listdir(os.path.join(emulator.work, "sd"))

    if not app_runs(emulator, report, boot):
        return
    report.add(card(emulator) == [OWN_FOLDER], "it makes its own folder on the card",
               " ".join(card(emulator)))
    emulator.send("hatari-shortcut coldreset")  # EmuMD writes its flash file
    flash = bytearray(read(emulator.result(emulator.flash, FLASH_SIZE)))
    settings = b"".join(struct.pack("30sB96s", *entry) for entry in (
        (b"MAGICVERSION", 0, b"%d" % SETTINGS_MAGIC), (b"FOLDER", 1, b"/" + OTHER_FOLDER),
        (b"MODE", 0, b"254")))  # after FOLDER, and not the default
    flash[APP_SETTINGS:APP_SETTINGS + len(settings) + 1] = settings + b"\0"
    other = WithFlash(machine, emulator.work + "-stored", flash)
    try:
        if app_runs(other, report, boot):
            log = read(os.path.join(other.work, "hatari.log"))
            report.add(b"MODE (INT): 254" in log,
                       "it starts with another app's settings", "or this proves nothing")
            report.add(card(other) == [OWN_FOLDER], "and makes its own folder, not the other's",
                       " ".join(card(other)))
            report.add(b"'/%s/DEMO.YMS'" % OWN_FOLDER.encode() in log,
                       "it looks for its music there")
    finally:
        other.close()


TESTS = {"picture": test_picture, "fields": test_fields, "leave": test_leave, "keys": test_keys,
         "booster": test_booster, "cookies": test_cookies, "folder": test_folder}


if __name__ == "__main__":
    sys.exit(main(__doc__.split("\n\n")[0], PORT, INI, TESTS, DEFAULT_MACHINES))

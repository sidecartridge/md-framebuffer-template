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
- video: a TT or a Falcon gets back the mode and the colours it started in, and
  any machine with a mono monitor goes to GEM;
- sound: the DMA chip plays where there is one, the YM elsewhere, and a TT's
  speaker is off meanwhile; and the blitter copies on an STE or a Mega STE only;
- keys: keys typed while the app starts do not leave the keyboard dead;
- cookies: a TOS with no cookie jar, and what an old program left in its place;
- folder: the app uses its own folder on the card, whatever another one stored.
"""
import os
import re
import struct
import sys
import time

# The Hatari of tools/dev/build_hatari_fork.sh, unless another one is named.
os.environ.setdefault("EMUMD_CACHE", os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "builds", "emumd-cache"))

from emu import FALCON_MODES, FRCLOCK, MACHINES, Emulator, find_pixels, main, read_png

# The screens a TT or a Falcon may start in: userfw changes the mode, or refuses it.
for name, base, monitor, mode in (
        ("tt-mono", "tt", "mono", None),
        ("falcon-rgb", "falcon", "rgb", 0x012A),       # 640x400 in 16 colours
        ("falcon-true-colour", "falcon", "vga", 0x0114),
        ("falcon-st-medium", "falcon", "vga", 0x0199),
        ("falcon-st-high", "falcon", "vga", 0x0098),
        ("falcon-mono", "falcon", "mono", None)):
    MACHINES[name] = MACHINES[base][:4] + (MACHINES[base][4] + ["--monitor", monitor],)
    if mode:
        FALCON_MODES[name] = mode
DEFAULT_MACHINES = ["st", "st-512k", "st-mono", "ste", "megaste", "tt", "tt-mono", "falcon",
                    "falcon-rgb", "falcon-true-colour", "falcon-st-medium", "falcon-st-high",
                    "falcon-mono"]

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
# Where that call ends: after it, move.w #5, -(sp) and trap #14.
SETSCREEN_END = len(SETSCREEN) + 6
VIDEO = {  # what a mode is, and on which machines
    "the shifter's mode": (0xFF8260, 1, ""),
    "the TT's mode": (0xFF8262, 2, "tt"),
    "the TT's colours": (0xFF8400, 512, "tt"),
    "the Falcon's line width": (0xFF820E, 4, "falcon"),
    "the Falcon's shifter": (0xFF8266, 2, "falcon"),
    "the Falcon's horizontal timing": (0xFF8282, 14, "falcon"),
    "the Falcon's vertical timing": (0xFF82A2, 12, "falcon"),
    "the Falcon's video control": (0xFF82C0, 4, "falcon"),
    "the Falcon's colours": (0xFF9800, 1024, "falcon")}
AUDIO_DMA, DMA_FRONT = (0x77F82, 2), (0x77F84, 2)  # UFW_AUDIO_DMA, UFW_DMA_FRONT
BLITTER_SOURCE = 0xFF8A24  # where the blitter reads next
SPEAKER_OFF = 0x40  # the YM's port A, on a TT

ESC, KEY_5, SHIFT = 0x01, 0x06, 0x2A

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
    if mono(machine):
        print("  no check: the app does not run on a mono monitor")
        return
    if not app_runs(emulator, report, boot):
        return
    press(emulator, KEY_5)  # the input test: nothing moves until something is pressed
    time.sleep(3)
    ste = MACHINES[machine][2] >> 16 >= 1  # and a TT, and a Falcon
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
    if mono(machine):
        print("  no check: the app does not run on a mono monitor")
        return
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
    if machine in TOS_HERTZ:  # a TT's and a Falcon's screens keep their frequency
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
    if machine in TOS_HERTZ:
        hertz = 50 if emulator.peek(SYNC, 1)[0] & 2 else 60
        report.add(hertz == TOS_HERTZ[machine], "TOS's frequency is back", "%d Hz" % hertz)
    report.add(not emulator.peek(CONTERM, 1)[0] & 8, "the keyboard is as TOS leaves it (_conterm)")
    report.add(emulator.alive(), "the ST is running")
    time.sleep(10)
    report.look.append(emulator.screenshot("gem"))


def mono(machine):
    return machine.endswith("-mono")


def video_when(emulator, machine, code, name):
    """The video state the next time the CPU gets to code: call what it returns."""
    files = {what: (os.path.join(emulator.work, "%s-%x.bin" % (name, address)), address, size)
             for what, (address, size, only) in VIDEO.items() if machine.startswith(only)}
    emulator.debug_when(code, ["savebin %s $%x %d" % found for found in files.values()])
    return lambda timeout: {what: read(emulator.result(path, size, timeout))
                            for what, (path, _, size) in files.items()}


def test_video(emulator, report, machine, boot):
    """A TT's or a Falcon's own mode, from before main.s changes it to userfw's
    last call; and no app on a mono monitor. Must fail: a userfw that leaves the
    mode at ST low, and a main.s that does not look at the monitor."""
    if mono(machine):
        time.sleep(5)  # the emulator's cartridge is there by then
        first = emulator.peek_when(emulator.long(0xFA0008) & 0xFFFFFF, *LAST_FRAME)
        seen = emulator.peek_when(USERFW, *LAST_FRAME)
        emulator.send("hatari-shortcut warmreset")
        emulator.result(first, LAST_FRAME[1], boot)  # Stopped if it never runs
        report.add(True, "the cartridge's code runs")
        emulated_sleep(emulator, 5)  # userfw starts at once, when it does
        report.add(not os.path.exists(seen), "and userfw does not start on a mono monitor")
        report.add(emulator.alive(), "the ST is running")
        report.look.append(emulator.screenshot("mono"))
        return
    if not machine.startswith(("tt", "falcon")):
        print("  no check: not a TT or a Falcon")
        return
    if not app_runs(emulator, report, boot):
        return
    start = video_when(emulator, machine, emulator.long(0xFA0008) & 0xFFFFFF, "start")
    emulator.send("hatari-shortcut warmreset")
    before = start(boot)
    if machine == "falcon-st-high":  # TOS changes them there by itself, with no app too
        del before["the Falcon's colours"]
    if not app_runs(emulator, report, boot):
        return
    report.look.append(emulator.screenshot("running"))
    window = emulator.cartridge()
    end = video_when(emulator, machine,
                     0xFA0000 + window.index(SETSCREEN) + SETSCREEN_END, "end")
    press(emulator, ESC)
    after = end(30)
    for what, value in before.items():
        wrong = [i for i in range(0, len(value), 2) if value[i:i + 2] != after[what][i:i + 2]]
        report.add(not wrong, "TOS gets back " + what, "" if not wrong else
                   "%d words differ, the first at %d: %s, was %s" % (
                       len(wrong), wrong[0], after[what][wrong[0]:wrong[0] + 2].hex(),
                       value[wrong[0]:wrong[0] + 2].hex()))
    emulated_sleep(emulator, 20)
    emulator.type(" ")  # TOS 3 and 4 wait for the hard disk, until a key
    emulated_sleep(emulator, 40)  # and then look for other drives
    report.add(emulator.alive(), "the ST is running")
    report.look.append(emulator.screenshot("gem"))


def emulated_sleep(emulator, seconds):
    """Waits for seconds of the emulated machine, by TOS's frame counter: a busy
    computer can take far longer. Ends when the counter stops."""
    end = emulator.long(FRCLOCK) + seconds * 60
    while emulator.long(FRCLOCK) < end and emulator.alive():
        time.sleep(0.5)


def port_a(emulator, mark, timeout=20):
    """The YM's port A, which "info ym" prints in the log; None if it does not."""
    emulator.send("hatari-debug echo %s\\n" % mark)
    emulator.send("hatari-debug info ym")
    end = time.time() + timeout
    while time.time() < end:
        with open(os.path.join(emulator.work, "hatari.log"), errors="replace") as handle:
            found = re.search(r"^%s$.*?^Reg \$0E : \$([0-9A-F]{2})" % mark, handle.read(),
                              re.M | re.S)
        if found:
            return int(found.group(1), 16)
        time.sleep(0.1)
    return None


def test_sound(emulator, report, machine, boot):
    """Which output plays, and who copies the picture. Must fail: a TT before the
    _SND cookie chose the output, and a Falcon whose blitter copies."""
    if mono(machine):
        print("  no check: the app does not run on a mono monitor")
        return
    if not app_runs(emulator, report, boot):
        return
    dma = int.from_bytes(emulator.peek(*AUDIO_DMA), "big") != 0
    want = MACHINES[machine][2] >> 16 >= 1
    report.add(dma == want, "the %s plays" % ("DMA chip" if want else "YM"))
    source = emulator.long(BLITTER_SOURCE)  # in the cartridge: userfw put it there
    blitter = MACHINES[machine][2] >> 16 == 1
    report.add((FRAMEBUFFER <= source - 0xFA0000 <= 0x10000) == blitter,
               "the %s copies the picture" % ("blitter" if blitter else "CPU"), "$%08X" % source)
    if want:
        fronts = {emulator.peek(*DMA_FRONT) for _ in range(5)}
        report.add(len(fronts) > 1, "the ST follows the chip round its ring",
                   "%d places seen" % len(fronts))
    if machine.startswith("tt"):
        got = port_a(emulator, "MARK_running")
        report.add(got is not None and got & SPEAKER_OFF, "the TT's speaker is off", str(got))
        press(emulator, ESC)
        time.sleep(3)
        got = port_a(emulator, "MARK_left")
        report.add(got is not None and not got & SPEAKER_OFF, "and back in GEM", str(got))


def test_keys(emulator, report, machine, boot):
    """Typing through the start of the app. Must fail: userfw_vbl
    without its check of the ACIA, where a byte that came while the IKBD settled
    blocked every later one."""
    if mono(machine):
        print("  no check: the app does not run on a mono monitor")
        return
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
    jar = b"_MCH" + (0x00010010).to_bytes(4, "big")
    jar += b"_SND" + (3).to_bytes(4, "big") + bytes(8)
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
        report.add(emulator.peek(*AUDIO_DMA) == bytes(2), name + ": the YM plays")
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

    if mono(machine):
        print("  no check: the app does not run on a mono monitor")
        return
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


TESTS = {"picture": test_picture, "leave": test_leave, "video": test_video, "sound": test_sound,
         "keys": test_keys, "cookies": test_cookies, "folder": test_folder}


if __name__ == "__main__":
    sys.exit(main(__doc__.split("\n\n")[0], PORT, INI, TESTS, DEFAULT_MACHINES))

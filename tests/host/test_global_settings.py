"""The global settings are Booster's: an app reads them and never writes them.
The one exception is the factory reset (reset_deviceAndEraseFlash)."""
import pathlib
import re
import unittest

SOURCES = pathlib.Path(__file__).resolve().parents[2] / "rp" / "src"
CALL = r"\bsettings_(?:save|erase|put_\w+)\s*\(\s*"
WRITE = re.compile(CALL + r"gconfig_getContext\b")
OWN = re.compile(CALL + r"&?\s*gSettingsCtx\b")  # inside gconfig.c, its own name


class GlobalSettings(unittest.TestCase):
    def test_only_the_factory_reset_writes_them(self):
        found = []
        for path in sorted(SOURCES.rglob("*.[ch]")):
            text = path.read_text(encoding="utf-8", errors="replace")
            found += [path.name] * len(WRITE.findall(text))
            if path.name == "gconfig.c":
                found += [path.name] * len(OWN.findall(text))
        self.assertEqual(found, ["reset.c"])
        reset = (SOURCES / "reset.c").read_text(encoding="utf-8")
        factory = reset[reset.index("void reset_deviceAndEraseFlash("):]
        self.assertEqual(len(WRITE.findall(factory)), 1)

    def test_it_sees_a_write(self):
        self.assertTrue(WRITE.search('settings_put_string(gconfig_getContext(), K, "V");'))
        self.assertTrue(WRITE.search("settings_save(\n    gconfig_getContext(), true);"))
        self.assertFalse(WRITE.search("settings_save(aconfig_getContext(), true);"))


if __name__ == "__main__":
    unittest.main()

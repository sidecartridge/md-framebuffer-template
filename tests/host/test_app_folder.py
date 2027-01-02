"""Each app has a folder of its own on the SD card. app_folder.cmake stops the
build of a repository with another name that still has a template's folder."""
import pathlib
import re
import shutil
import subprocess
import tempfile
import unittest

REPO = pathlib.Path(__file__).resolve().parents[2]
SOURCES = REPO / "rp" / "src"
OWN = "/md-framebuffer-template"


@unittest.skipUnless(shutil.which("cmake"), "no cmake")
class AppFolder(unittest.TestCase):
    def builds(self, origin, folder):
        with tempfile.TemporaryDirectory() as work:
            shutil.copy(SOURCES / "app_folder.cmake", work)
            text = (SOURCES / "aconfig.c").read_text(encoding="utf-8")
            self.assertEqual(text.count('"%s"' % OWN), 1)
            pathlib.Path(work, "aconfig.c").write_text(
                text.replace('"%s"' % OWN, '"%s"' % folder), encoding="utf-8")
            subprocess.run(["git", "init", "-q", work], check=True)
            if origin:
                subprocess.run(["git", "-C", work, "remote", "add", "origin", origin], check=True)
            done = subprocess.run(["cmake", "-P", str(pathlib.Path(work, "app_folder.cmake"))],
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode != 0, "folder of its own" in done.stderr)
            return done.returncode == 0

    def test_the_template_keeps_its_folder(self):
        for origin in ("git@github.com:sidecartridge/md-framebuffer-template.git",
                       "https://github.com/someone/md-framebuffer-template", None):
            self.assertTrue(self.builds(origin, OWN), origin)

    def test_an_app_needs_another(self):
        for origin in ("git@github.com:someone/my-game.git",
                       "https://github.com/someone/my-md-framebuffer-template"):
            for folder in (OWN, "/test", "/md-microfirmware-template"):
                self.assertFalse(self.builds(origin, folder), (origin, folder))
            self.assertTrue(self.builds(origin, "/my-game"))
            self.assertTrue(self.builds(origin, "/test-drive"))


class Sources(unittest.TestCase):
    def test_every_build_checks_it(self):
        for path in [SOURCES, *(REPO / "examples").glob("*/")]:
            self.assertIn("/app_folder.cmake)",
                          (path / "CMakeLists.txt").read_text(encoding="utf-8"), path.name)

    def test_no_folder_is_named_anywhere_else(self):
        for path in [*SOURCES.glob("*.c"), *(REPO / "examples").glob("*/*.c")]:
            text = path.read_text(encoding="utf-8", errors="replace")
            found = re.findall(r'"/(?:test|md-\w+-template)\b', text)
            self.assertEqual(len(found), int(path.name == "aconfig.c"), path.name)


if __name__ == "__main__":
    unittest.main()

"""The web editor's "Play on a C64" panel: the page the emulator runs in.

web/emulator/patch_page.py prepares vc64web's page. These tests use a small
stand-in page; web/test_emulator.cjs drives the real one in a browser.
"""
import importlib.util
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
EMULATOR = REPO / "web" / "emulator"

spec = importlib.util.spec_from_file_location("patch_page", EMULATOR / "patch_page.py")
patch_page = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patch_page)

BROWSER_CHECK = ("<script>try{function supportsExnref(){return true}supportsExnref()||"
                 '(window.location.href="https://vc64web.github.io/legacy/")}catch(e){}</script>')
STATISTICS = "<script src=https://cloud.umami.is/script.js defer data-website-id=abc></script>"
PAGE = ("<!doctypehtml><html lang=en-us><head><meta charset=utf-8><title>vc64web</title>"
        + BROWSER_CHECK + "<script src=js/vc64_ui.js></script>" + STATISTICS
        + "<script>let light_mode=!1</script></head><body></body></html>")


class TestPatchingThePage(unittest.TestCase):
    def setUp(self):
        self.page = patch_page.patch(PAGE)

    def test_our_script_runs_before_any_other(self):
        first = re.search(r"<script[^>]*>", self.page).group(0)
        self.assertEqual(first, "<script src=host.js>")

    def test_the_policy_comes_before_every_script(self):
        policy = self.page.index("Content-Security-Policy")
        self.assertLess(policy, self.page.index("<script"))

    def test_the_policy_refuses_text_run_as_script_and_other_sites(self):
        policy = re.search(r'Content-Security-Policy" content="([^"]*)"', self.page).group(1)
        rules = dict(rule.split(" ", 1) for rule in policy.split("; "))
        self.assertNotIn("'unsafe-eval'", rules["script-src"].split())
        for rule in ("default-src", "script-src", "connect-src"):
            for source in rules[rule].split():
                self.assertIn(source, ("'self'", "data:", "blob:", "'unsafe-inline'",
                                       "'wasm-unsafe-eval'"), rule)

    def test_the_redirect_and_the_statistics_are_gone(self):
        self.assertNotIn("supportsExnref", self.page)
        self.assertNotIn("vc64web.github.io", self.page)
        self.assertNotIn("umami", self.page)

    def test_the_rest_of_the_page_is_kept(self):
        self.assertIn("<script src=js/vc64_ui.js></script>", self.page)
        self.assertIn("<script>let light_mode=!1</script>", self.page)

    def test_a_page_that_has_changed_stops_the_build(self):
        for missing in (BROWSER_CHECK, STATISTICS, "<meta charset=utf-8>"):
            with self.subTest(missing=missing[:30]):
                with self.assertRaises(SystemExit):
                    patch_page.patch(PAGE.replace(missing, ""))

    def test_another_outside_script_stops_the_build(self):
        extra = PAGE.replace("</head>", "<script src=https://example.com/x.js></script></head>")
        with self.assertRaises(SystemExit):
            patch_page.patch(extra)


class TestTheNotice(unittest.TestCase):
    def test_it_names_the_revision_that_is_downloaded(self):
        setup = (REPO / "tools" / "setup_emulator.sh").read_text()
        revision = re.search(r'^VC64WEB_REV="([0-9a-f]{40})"$', setup, re.M).group(1)
        self.assertIn(revision, (EMULATOR / "NOTICE.txt").read_text())

    def test_every_rom_is_checked_against_a_checksum(self):
        setup = (REPO / "tools" / "setup_emulator.sh").read_text()
        roms = re.findall(r'^fetch "\$VICE_DATA/[^"]+"[^"]*"[^"]+"[^"]*"([0-9a-f]{64})"$',
                          setup, re.M)
        self.assertEqual(len(roms), 4)


if __name__ == "__main__":
    unittest.main()

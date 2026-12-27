"""Static checks of the built GitHub-Pages/PWA site (docs/) and of version consistency."""
import json, os, re, unittest
from PIL import Image
from common import ROOT, VERSION

DOCS = os.path.join(ROOT, "docs")
rd = lambda *p: open(os.path.join(ROOT, *p), encoding="utf-8").read()


class Pwa(unittest.TestCase):
    def test_manifest(self):
        m = json.load(open(os.path.join(DOCS, "manifest.webmanifest")))
        self.assertEqual(m["display"], "standalone"); self.assertEqual(m["start_url"], "./"); self.assertEqual(m["scope"], "./")
        self.assertFalse(any(i["src"].startswith("/") for i in m["icons"]), "icon paths must be relative (GitHub Pages subpath)")
        sizes = set()
        for i in m["icons"]:
            p = os.path.join(DOCS, i["src"]); self.assertTrue(os.path.exists(p), p)
            w, h = Image.open(p).size; self.assertEqual(f"{w}x{h}", i["sizes"]); sizes.add(w)
        self.assertTrue({192, 512} <= sizes)
        self.assertTrue(any(i["purpose"] == "maskable" for i in m["icons"]))

    def test_ios_meta_and_links(self):
        h = rd("docs", "index.html")
        for needle in ('rel="manifest" href="manifest.webmanifest"', 'rel="apple-touch-icon" href="icons/apple-touch-icon.png"',
                       'name="apple-mobile-web-app-capable"', 'name="theme-color"', "viewport-fit=cover", "serviceWorker.register"):
            self.assertIn(needle, h, needle)
        self.assertEqual(Image.open(os.path.join(DOCS, "icons", "apple-touch-icon.png")).size, (180, 180))
        self.assertNotIn("generated at runtime", h)
        self.assertNotRegex(h, r'(src|href)="/(?!/)', "no root-absolute URLs")
        self.assertNotRegex(h, r'<(script|img|iframe|source)[^>]+src="https?://|<link[^>]+href="https?://|url\(https?://', "no external runtime resources (fully offline)")

    def test_service_worker_precache_exists(self):
        sw = rd("docs", "sw.js"); core = json.loads(re.search(r"const CORE = (\[.*?\]);", sw).group(1))
        for f in core:
            self.assertTrue(os.path.exists(os.path.join(DOCS, "index.html" if f == "./" else f)), f)
        self.assertIn(f'VERSION = "{VERSION}"', sw)

    def test_versions_consistent(self):
        self.assertRegex(VERSION, r"^\d+\.\d+\.\d+$")
        self.assertEqual(json.load(open(os.path.join(DOCS, "version.json")))["version"], VERSION)
        web, py = rd("src", "web", "schengen-roaming.html"), rd("src", "python", "app.py")
        self.assertIn(f"Version {VERSION}", web); self.assertIn(f"version:'{VERSION}'", web)
        self.assertIn(f"Version {VERSION}", py); self.assertIn(f'version="{VERSION}"', py)
        self.assertNotRegex(web + py, r"Version 1\.0(?!\.)|version[:=]['\"]1\.0['\"]")
        self.assertIn(VERSION, rd("README.md")); self.assertIn(f"## [{VERSION}]", rd("CHANGELOG.md"))

    def test_no_secrets_or_junk(self):
        for dp, _, fn in os.walk(ROOT):
            if ".git" in dp.split(os.sep) or "node_modules" in dp: continue
            for f in fn:
                self.assertNotIn(f, (".env", "schengen.db"), os.path.join(dp, f))


if __name__ == "__main__":
    unittest.main()

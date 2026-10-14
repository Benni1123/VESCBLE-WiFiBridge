import gzip
import re
import runpy
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "tools" / "gzip_pages.py"


class GzipPagesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)
        (self.project / "src").mkdir()
        self.env = Mock()
        self.env.subst.return_value = str(ROOT)
        self.env.Execute.side_effect = AssertionError("Unexpected package installation")
        self.functions = self.load_script()
        self.functions["build_one"].__globals__["SRC_DIR"] = str(self.project / "src")

    def load_script(self):
        with patch("os.listdir", return_value=[]):
            return runpy.run_path(
                str(SCRIPT), init_globals={"env": self.env, "Import": lambda name: None}
            )

    def minify(self, name, text):
        return self.functions["minify_asset"](name, text.encode("utf-8")).decode("utf-8")

    def test_javascript_preserves_strings_regex_and_line_breaks(self):
        source = (
            '// remove this comment\n'
            'var url = "https://example.test/a/*literal*/";\n'
            'var pattern = /https?:\\/\\//;\n'
            'var label = `Griffheizung // unverändert`;\n'
            'function value() { return\n"not returned"; }\n'
        )
        compact = self.minify("app.js", source)
        self.assertNotIn("remove this comment", compact)
        self.assertIn('"https://example.test/a/*literal*/"', compact)
        self.assertIn('/https?:\\/\\//', compact)
        self.assertIn('`Griffheizung // unverändert`', compact)
        self.assertIn('return;', compact)

    def test_css_preserves_content_and_urls(self):
        source = (
            '/* remove this comment */\n'
            '.note { content: "/*literal*/"; }\n'
            '@font-face { src: url("/font.woff2"); }\n'
        )
        compact = self.minify("style.css", source)
        self.assertNotIn("remove this comment", compact)
        self.assertIn('/*literal*/', compact)
        self.assertIn('/font.woff2', compact)
        self.assertLess(len(compact), len(source))

    def test_html_only_minifies_own_inline_js_and_css(self):
        prefix = '<p>English und Deutsch: ä &amp; ö</p>\n'
        suffix = (
            '<button onclick="toggleLang()"> DE </button>\n'
            '<script src="/app.js"></script>\n'
            '<script type="application/json">{ "text": "// keep" }</script>\n'
            '<script type="module">/* leave unchanged */</script>\n'
        )
        source = (
            prefix + '<script>// remove\nvar enabled = true;</script>\n'
            '<style>/* remove */ .note { color: red; }</style>\n' + suffix
        )
        compact = self.minify("index.html", source)
        self.assertTrue(compact.startswith(prefix))
        self.assertTrue(compact.endswith(suffix))
        self.assertNotIn("remove", compact)
        self.assertRegex(compact, r"<script>var enabled=true;\s*</script>")
        self.assertIn("<style>.note{color:red}</style>", compact)

    def test_generated_assets_round_trip_and_are_not_rewritten(self):
        for source in sorted((ROOT / "web").iterdir()):
            with self.subTest(asset=source.name):
                self.functions["build_one"](str(source))
                header = self.project / "src" / (source.stem + "_page_gz.h")
                text = header.read_text(encoding="utf-8")
                packed = bytes(int(b, 16) for b in re.findall(r"0x([0-9a-f]{2})", text))
                compact = self.functions["minify_asset"](str(source), source.read_bytes())
                self.assertEqual(gzip.decompress(packed), compact)
                self.assertEqual(len(packed), int(re.search(r"_LEN = (\d+);", text)[1]))
                self.assertEqual(packed[4:8], b"\0\0\0\0")
                timestamp = header.stat().st_mtime_ns
                self.functions["build_one"](str(source))
                self.assertEqual(header.stat().st_mtime_ns, timestamp)
                self.assertEqual(header.read_text(encoding="utf-8"), text)

    def test_installation_failure_stops_build(self):
        self.env.Execute.side_effect = None
        self.env.Execute.return_value = 1
        with patch("os.path.isfile", return_value=False):
            with self.assertRaisesRegex(RuntimeError, "nicht installiert"):
                self.load_script()
        self.env.Execute.assert_called_once()
        command = self.env.Execute.call_args[0][0]
        self.assertIn("ci --ignore-scripts", command)
        self.assertIn("--include=dev", command)

    def test_missing_node_stops_build(self):
        with patch("shutil.which", return_value=None):
            with self.assertRaisesRegex(RuntimeError, "Node.js LTS fehlt"):
                self.load_script()

    def test_invalid_javascript_stops_build(self):
        with self.assertRaises(subprocess.CalledProcessError):
            self.minify("app.js", "function broken( {")


if __name__ == "__main__":
    unittest.main()

# tools/loading_screen.py: the loading screen added to the page pygbag writes
import io
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

import support  # noqa: F401  (puts game/ on the path)

sys.path.insert(0, os.path.join(support.ROOT, 'tools'))
import loading_screen  # noqa: E402

# the page pygbag wrote, kept in the repository (the build writes it again and then rewrites it with sed)
PAGE = os.path.join(support.GAME, 'build', 'web', 'index.html')

# what the page has that the patch relies on, in a few lines
SMALL = ('<html lang="en-us"><script type=module id="site"># --></script><head><!--\nx\n--><style>#infobox {color: blue}</style>\n'
         '</head>\n<body>\n<div id="infobox">Loading, please wait ...</div>\n</body>\n</html>\n')


def scriptOf(html):
    return re.search(r'<script id="loading-screen-script">(.*?)</script>', html, re.S).group(1)


class PatchTest(unittest.TestCase):
    def test_adds_the_style_to_the_head_and_the_script_to_the_body_once(self):
        html = loading_screen.patch(SMALL)
        self.assertEqual(html.count('<style id="loading-screen-style">'), 1)
        self.assertEqual(html.count('<script id="loading-screen-script">'), 1)
        self.assertLess(html.index('loading-screen-style'), html.index('</head>'))
        self.assertGreater(html.index('loading-screen-script'), html.index('<body>'))
        self.assertLess(html.index('loading-screen-script'), html.index('</body>'))
        self.assertEqual((html.count('</head>'), html.count('</body>')), (1, 1))
        self.assertTrue(html.startswith(SMALL[:SMALL.index('</head>')]), "what comes before the head's end is untouched")

    def test_running_it_twice_changes_nothing_the_second_time(self):
        once = loading_screen.patch(SMALL)
        self.assertEqual(loading_screen.patch(once), once)

    def test_a_page_that_is_not_pygbags_is_not_touched(self):
        for html in ("<html><head></head><body>no box</body></html>",  # no box
                     SMALL.replace('</body>', '</body></body>'),  # two ends of the body
                     SMALL.replace('</head>', ''),  # none for the head
                     ""):
            self.assertIsNone(loading_screen.patch(html))

    def test_the_card_stays_centred_when_pygbag_replaces_its_text(self):
        css = loading_screen.CSS
        # pygbag gives the box a left and a top in pixels, once: only !important beats an inline style
        self.assertRegex(css, r'#infobox \{[^}]*left: 50% !important;')
        self.assertRegex(css, r'#infobox \{[^}]*top: 50% !important;')
        self.assertIn('translate(-50%, -50%)', css)
        # the bar is a pseudo-element: it is not removed when the text of the box is replaced
        self.assertRegex(css, r'#infobox::after \{[^}]*animation: loading-screen-slide')
        self.assertIn('prefers-reduced-motion', css)

    def test_it_does_not_show_a_percentage(self):
        # the page is not told how much is left: the screen shows seconds and a bar that only moves
        js = loading_screen.JS
        self.assertNotIn('%', js)
        self.assertIn('seconds', js)

    def test_the_script_has_both_languages_and_stops_when_the_game_starts(self):
        js = loading_screen.JS
        self.assertIn('Loading the game', js)
        self.assertIn('Đang tải trò chơi', js)
        self.assertIn('navigator.language', js)
        self.assertIn('box.style.display === "none"', js)  # what pygbag does when the game starts
        self.assertIn('clearInterval(timer)', js)

    @unittest.skipUnless(shutil.which('node'), 'node is not installed')
    def test_the_script_is_valid_javascript(self):
        fd, path = tempfile.mkstemp(suffix='.js')
        try:
            with os.fdopen(fd, 'w', encoding='utf-8') as f:
                f.write(scriptOf(loading_screen.patch(SMALL)))
            result = subprocess.run(['node', '--check', path], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
        finally:
            os.remove(path)

    @unittest.skipUnless(os.path.exists(PAGE), 'the built page is not in the repository')
    def test_the_page_pygbag_wrote_takes_the_patch_and_keeps_what_it_relies_on(self):
        with open(PAGE, encoding='utf-8') as f:
            original = f.read()
        html = loading_screen.patch(original)
        self.assertIsNotNone(html, "the anchors of the patch are in the page pygbag writes")
        self.assertEqual(loading_screen.patch(html), html)
        # the three things the script and the style rely on: the box, the way it is shown, the way it is hidden
        self.assertIn('<div id="infobox">', original)
        self.assertIn('infobox.style.display = "none"', original)
        self.assertIn('function show_infobox()', original)
        self.assertEqual(html.replace(loading_screen.CSS, '').replace(loading_screen.JS, '').count('loading-screen'), 2,
                         "only the two ids are added")


class MainTest(unittest.TestCase):
    def run_main(self, path):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = loading_screen.main(['loading_screen.py', path])
        return code, out.getvalue(), err.getvalue()

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.path = os.path.join(self.folder, 'index.html')

    def test_a_page_is_patched_in_place_and_then_left_alone(self):
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write(SMALL)
        code, out, err = self.run_main(self.path)
        self.assertEqual((code, err), (0, ''))
        self.assertIn('added', out)
        with open(self.path, encoding='utf-8') as f:
            patched = f.read()
        self.assertEqual(patched, loading_screen.patch(SMALL))
        code, out, err = self.run_main(self.path)
        self.assertEqual((code, err), (0, ''))
        self.assertIn('already', out)
        with open(self.path, encoding='utf-8') as f:
            self.assertEqual(f.read(), patched)

    def test_the_build_goes_on_when_the_page_is_missing_or_not_pygbags(self):
        code, out, err = self.run_main(os.path.join(self.folder, 'missing.html'))
        self.assertEqual(code, 0)
        self.assertIn('not added', err)
        with open(self.path, 'w', encoding='utf-8') as f:
            f.write('<html></html>')
        code, out, err = self.run_main(self.path)
        self.assertEqual(code, 0)
        self.assertIn('does not look like', err)
        with open(self.path, encoding='utf-8') as f:
            self.assertEqual(f.read(), '<html></html>')

    def test_the_wrong_number_of_arguments_is_an_error(self):
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            self.assertEqual(loading_screen.main(['loading_screen.py']), 2)
        self.assertIn('usage', err.getvalue())


class BuildTest(unittest.TestCase):
    def test_the_build_runs_the_script_after_the_page_is_rewritten_and_before_stockfish_is_fetched(self):
        with open(os.path.join(support.ROOT, 'package.json'), encoding='utf-8') as f:
            build = f.read()
        step = 'python3 tools/loading_screen.py game/build/web/index.html'
        self.assertEqual(build.count(step), 1)
        self.assertGreater(build.index(step), build.index('lang=\\"vi\\"'), "after pygbag's page is rewritten with sed")
        self.assertLess(build.index(step), build.index('mkdir -p game/build/web/stockfish'))


if __name__ == '__main__':
    unittest.main()

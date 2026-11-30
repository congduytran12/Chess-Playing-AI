# The game's languages: the tables, the lookup, and that every text the game has a translation for in Vietnamese
import os
import re
import unittest

import support  # noqa: F401  (puts game/ on the path)
import i18n  # noqa: E402
import lang_vi  # noqa: E402

main = None  # the game, imported when a test runs: its sounds and fonts are found from game/ (see setUp)


class LanguageTest(unittest.TestCase):
    def setUp(self):
        global main
        import pygame
        pygame.font.init()
        self.folder = os.getcwd()
        os.chdir(support.GAME)  # the fonts and sounds are found by their relative paths
        import main as game
        main = game
        global config, coaching, uikit, sidepanel, settingswindow, accountwindow, helpwindow
        import config, coaching, uikit, sidepanel, settingswindow, accountwindow, helpwindow  # noqa: E401  (main imports them first)
        uikit.applyLanguage('vi')

    def tearDown(self):
        uikit.applyLanguage('en')
        os.chdir(self.folder)

    def test_english_is_left_as_it_is(self):
        i18n.setLanguage('en')
        for text in ("Hint (3 left)", "Anything at all", "", "Rematch"):
            self.assertEqual(i18n.tr(text), text)
        i18n.setLanguage('xx')
        self.assertEqual((i18n.language(), i18n.tr("Rematch")), ('en', "Rematch"), "an unknown language is English")

    def test_texts_and_templates(self):
        tr = i18n.tr
        self.assertEqual(tr("Rematch"), "Đấu lại")
        self.assertEqual(tr("Hint (3 left)"), "Gợi ý (còn 3)")
        self.assertEqual(tr("Hint: Nf3 (2 left today)"), "Gợi ý: Nf3 (hôm nay còn 2)", "the longer template wins")
        self.assertEqual(tr("Hint: Nf3"), "Gợi ý: Nf3")
        self.assertEqual(tr("Rematch: you play White"), "Đấu lại: bạn chơi quân Trắng", "a part is translated too")
        self.assertEqual(tr("Mode: Local vs AI"), "Chế độ: Chơi với máy")
        self.assertEqual(tr("Your rating: 1012 (+12)"), "Điểm của bạn: 1012 (+12)")
        self.assertEqual(tr("Solved! Rating -7"), "Đã giải được! Điểm -7")
        self.assertEqual(tr("Blunder: loses 3.2. Best was Qxh7"), "Sai lầm nặng: mất 3.2. Nước tốt nhất là Qxh7")
        self.assertEqual(tr("Looking back: after 3.Nf3 e5  -  tap the board to return"),
                         "Đang xem lại: sau 3.Nf3 e5  -  chạm vào bàn cờ để quay lại", "a template in a template")
        self.assertEqual(tr("Nf3"), "Nf3", "no translation: as it is")
        self.assertEqual(sidepanel.analysisSummary({0: ("??", 3.2), 3: ("?!", 0.9)}),
                         "Trắng: 1 sai lầm nặng · Đen: 1 nước kém chính xác")
        self.assertEqual(sidepanel.analysisSummary({1: ("?", 2.0)}, compact=True), "Trắng không có · Đen 1?")
        self.assertEqual(tr(tr("Rematch")), tr("Rematch"), "a translation isn't translated again")
        self.assertEqual(tr("04:59"), "04:59")

    def test_every_template_is_consistent(self):
        for english, vietnamese in lang_vi.TEMPLATES.items():
            with self.subTest(english=english):
                parts = len(re.findall(r'%[+.]?\d?[sdf]', english))
                used = {int(n) for n in re.findall(r'\{(\d+)\}', vietnamese)}
                self.assertEqual(used, set(range(parts)), "the same parts, by their places")
                self.assertTrue(i18n.templateRegex(english).groups == parts)
        for english, vietnamese in lang_vi.EXACT.items():
            with self.subTest(english=english):
                self.assertTrue(vietnamese.strip(), "no empty translation")
                self.assertNotIn('%', english, "a text with a number or a name in it is a template")
                self.assertNotIn('{', vietnamese)
        self.assertFalse(set(lang_vi.EXACT) & set(lang_vi.TEMPLATES))

    def test_the_fonts_have_every_letter(self):
        # a font's metrics answer for a letter it can't draw too: what counts is that something is drawn
        text = "".join(lang_vi.EXACT.values()) + "".join(lang_vi.TEMPLATES.values())
        letters = sorted({ch for ch in text if not ch.isspace() and ch not in '{}0123456789'})
        for label, font in (("regular", uikit.get_font(20, False)), ("bold", uikit.get_font(20, True)),
                            ("buttons", uikit.get_font(20, True, True))):
            blank = [ch for ch in letters if font.render(ch, True, (255, 255, 255)).get_bounding_rect().width == 0]
            self.assertEqual(blank, [], "letters the %s font can't draw" % label)

    def test_the_buttons_font_depends_on_the_language(self):
        i18n.setLanguage('en')
        uikit.FONT_CACHE.clear()
        english = uikit.get_font(24, True, True).size("Resign")[0]
        uikit.applyLanguage('vi')
        self.assertNotIn((24, False, True), uikit.FONT_CACHE, "the fonts are made again")
        vietnamese = uikit.get_font(24, True, True).size("Resign")  # Xin thua
        self.assertGreater(vietnamese[0], english * 0.6, "about as big as the English font")
        self.assertLess(vietnamese[0], english * 2)
        uikit.applyLanguage('en')

    def test_the_texts_of_the_game_are_translated(self):
        texts = set(config.MODE_OPTIONS) | set(config.LEVEL_OPTIONS) | set(config.SIDE_OPTIONS) | set(config.QUICK_CHAT)
        texts |= set(sidepanel.TOOLTIPS.values()) | set(settingswindow.SETTING_LABELS.values()) | set(settingswindow.SETTING_TIPS.values())
        texts |= set(sidepanel.RESULT_BUTTONS.values()) | {label for _, label in sidepanel.MENU_ITEMS}
        texts |= set(sidepanel.menuLabels(touch=True).values()) | {sidepanel.NEXT_PUZZLE_TOOLTIP,
                                                                   sidepanel.disabledReason('join')}
        texts |= set(accountwindow.ACCOUNT_TITLES.values()) | set(accountwindow.ACCOUNT_INTROS.values()) | set(accountwindow.ACCOUNT_SUBMITS.values())
        texts |= set(accountwindow.ACCOUNT_SWITCHES.values()) | set(accountwindow.ACCOUNT_BUTTONS.values())
        texts |= {label for choices in settingswindow.SETTING_CHOICES.values() for _, label in choices
                  if choices is not i18n.LANGUAGES}
        for title, items in helpwindow.HELP_PAGES:
            texts.add(title)
            for item in items:
                texts |= {part for part in item[1:3] if isinstance(part, str)}
        texts -= {"Email", sidepanel.LANGUAGE_MENU_LABEL}  # the same word; and the one in both languages
        missing = sorted(text for text in texts if '%' not in text and i18n.tr(text) == text)
        self.assertEqual(missing, [], "texts with no Vietnamese")

    def test_touch_screens_are_told_to_tap(self):
        self.assertEqual(uikit.touchWording("Click one of your pieces, then click a square. Clicking twice clicks."),
                         "Tap one of your pieces, then tap a square. Tapping twice taps.")
        self.assertEqual(uikit.touchWording("nhấp vào quân. Nhấp"), "chạm vào quân. Chạm")
        self.assertEqual(uikit.touchWording("Right-click or Esc"), "Right-tap or Esc")  # not on a phone's help page
        font = uikit.get_font(17, False)
        self.assertEqual(uikit.wrapText("Click here", font, 500, touch=True), ["Tap here"])
        self.assertEqual(uikit.wrapText("Click here", font, 500), ["Click here"])

    def test_the_account_lists_are_translated_part_by_part(self):
        i18n.setLanguage('vi')
        try:
            self.assertEqual(i18n.tr(accountwindow.countGames(3)), "3 ván")
            self.assertEqual(i18n.tr(accountwindow.countGames(1)), "1 ván")
            for row, shown in (({'result': '1-0', 'color': 'w'}, "Thắng"), ({'result': '1-0', 'color': 'b'}, "Thua"),
                               ({'result': '1/2-1/2'}, "Hòa")):
                self.assertEqual(i18n.tr(accountwindow.gameRowResult(row)), shown)
        finally:
            i18n.setLanguage('en')

    def test_a_long_account_name_does_not_shrink_the_other_labels(self):
        rows = sidepanel.panelRows(0, False, False, False, False, False)
        rects = sidepanel.panelLayout(0, False, False, False, False, False)
        labels = {'undo': "Undo", 'restart': "Restart", 'account': "Sign in", 'menu': ""}
        normal = sidepanel.evenLabelSizes(rows, rects, labels)
        labels['account'] = "VeryLongName"
        long = sidepanel.evenLabelSizes(rows, rects, labels)
        self.assertEqual((long['undo'], long['restart']), (normal['undo'], normal['restart']))
        self.assertLessEqual(long['account'], long['undo'])

    def test_the_random_side_label_is_short_in_vietnamese(self):
        i18n.setLanguage('vi')
        try:
            self.assertLessEqual(len(i18n.tr("Play as: Random")), len(i18n.tr("Play as: Black")) + 3)
        finally:
            i18n.setLanguage('en')

    def test_the_coach_texts_are_translated(self):
        for text in ("Explain", "The coach is thinking...", "Pick a move first", "Try the puzzle first",
                     "Coach unavailable", "Coach unavailable: no answer", sidepanel.TOOLTIPS['explain'],
                     sidepanel.tooltipText('explain', puzzle=True)):
            self.assertNotEqual(i18n.tr(text), text, text)
        self.assertEqual(i18n.tr(coaching.coachErrorText(RuntimeError("Too many requests"))),
                         "Huấn luyện viên không khả dụng: Too many requests")

    def test_the_coach_buttons_fit_their_rows_in_both_languages(self):
        # the labels of the rows that hold Explain, at the label size the row ends up with (never below the smallest)
        saved, main.llm.enabled = main.llm.enabled, lambda: True
        try:
            for kind in ('landscape', 'portrait'):
                uikit.setLayout(kind, 1000 if kind == 'portrait' else None)
                for language in ('en', 'vi'):
                    uikit.applyLanguage(language)
                    for args in ((1, False, False, True, True), (config.MISTAKES_MODE, False)):
                        rows, rects = sidepanel.panelRows(*args), sidepanel.panelLayout(*args)
                        labels = {name: i18n.tr(text) for name, text in (
                            ('explain', "Explain"), ('practice', "Practice (3)"), ('skip', "Next puzzle"),
                            ('hint', "Show move"))}
                        sizes = sidepanel.evenLabelSizes(rows, rects, labels)
                        for name in ('explain', 'practice', 'skip', 'hint'):
                            if name in rects:
                                width = uikit.get_font(sizes[name], True, True).size(labels[name])[0]
                                self.assertLessEqual(width, sidepanel.buttonTextWidth(rects[name]),
                                                     "%s: %s in %s" % (kind, name, language))
        finally:
            main.llm.enabled = saved
            uikit.setLayout('landscape')
            uikit.applyLanguage('vi')

    def test_the_help_pages_fit_in_vietnamese(self):
        box, buttonsTop = accountwindow.ACCOUNT_BOX, helpwindow.helpLayout()['prev'].y
        x, width = box.x + 40, box.width - 80
        font = uikit.get_font(17, False)
        for page, (title, items) in enumerate(helpwindow.HELP_PAGES):
            layout = helpwindow.helpPageLayout(page)
            self.assertLessEqual(layout[-1]['bottom'], buttonsTop - 6, "page %d (%s) is too long" % (page, title))
            for item, placed in zip(items, layout):
                right = placed['diagram'].x - helpwindow.HELP_DIAGRAM_GAP if placed['diagram'] else x + width
                for line in placed['lines']:
                    self.assertLessEqual(placed['textX'] + font.size(line)[0], right, item[1])
                self.assertLessEqual(placed['textX'] + uikit.get_font(19, True).size(item[1])[0], right, item[1])

    def test_the_languages_names_draw_in_every_language(self):
        # a button names a language in its own letters, in whichever language the game is showing
        for language in ('en', 'vi'):
            uikit.applyLanguage(language)
            for _, name in i18n.LANGUAGES:
                for font in (uikit.get_font(24, True, True), uikit.get_font(24, True)):
                    blank = [ch for ch in name if not ch.isspace()
                             and font.render(ch, True, (255, 255, 255)).get_bounding_rect().width == 0]
                    self.assertEqual(blank, [], "%s in %s" % (name, language))

    def test_every_puzzle_theme_is_translated(self):
        import puzzles
        themes = {label for puzzle in puzzles.load() for label in puzzle.themeLabels}
        missing = sorted(label for label in themes if i18n.tr(label) == label and label != "Zugzwang")  # the same word
        self.assertEqual(missing, [], "puzzle themes with no Vietnamese")
        self.assertEqual(i18n.tr("Mate in 3"), "Chiếu hết sau 3 nước")

    def test_the_names_of_the_languages_are_not_translated(self):
        for _, name in i18n.LANGUAGES:
            self.assertEqual(i18n.tr(name), name)


if __name__ == '__main__':
    unittest.main()

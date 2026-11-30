"""The look of the game and its common widgets: sizes, fonts, colors and themes (UI), the live layout (LAYOUT,
setLayout), buttons, windows, text fields, scrollbars, tooltips, the pointer and menus."""
import pygame as p
import browser
import i18n
import math
import re
import settings


BOARD_WIDTH = BOARD_HEIGHT = 768
MOVE_LOG_PANEL_WIDTH = 375
MOVE_LOG_PANEL_HEIGHT = BOARD_HEIGHT
DIMENSION = 8
SQ_SIZE = BOARD_HEIGHT // DIMENSION


IMAGES = {}
SMALL_IMAGES = {}  # piece icons for the captured pieces row
SMALL_PIECE_SIZE = 22
CAPTURED_ICONS = {}  # (piece, halo color, size) -> a captured piece's icon with its halo (capturedIcon)
HELP_IMAGES = {}  # piece icons for the How to play window
HELP_ICON_SIZE = 40
DIAGRAM_IMAGES = {}  # pieces for the How to play window's board diagrams (HELP_DIAGRAM_SQ)
UI_CACHE = {}
FONT_CACHE = {}
FONT_SANS = 'fonts/LiberationSans-Bold.ttf'  # for the languages pygame's default font can't draw (see sansFont)
SANS_SCALE = 0.68
# Liberation Serif, metric-compatible with Times New Roman (SIL Open Font License, see fonts/)
FONT_REGULAR = "fonts/LiberationSerif-Regular.ttf"
FONT_BOLD = "fonts/LiberationSerif-Bold.ttf"

# side panel: a player strip at the top and one above the controls, the move log in between,
# and rows of controls anchored to the bottom
PANEL_X = BOARD_WIDTH
PANEL_PADDING = 20
CONTROL_WIDTH = MOVE_LOG_PANEL_WIDTH - 2 * PANEL_PADDING
ROW_HEIGHT = 40
ROW_GAP = 8
STRIP_HEIGHT = 52
TURN_BAR_WIDTH = 5  # the accent bar on the strip of the player to move
STATUS_HEIGHT = 46  # the status message slot above the lower player strip
# share of a row's width, against 1 for other controls (the menu is an icon; Practice shares a row with four arrows)
CONTROL_WEIGHTS = {'menu': 0.45, 'practice': 3}
# weights of a particular row, over CONTROL_WEIGHTS (the keys are the row's names): Explain among the arrows is wider
# than an arrow, and in Your mistakes the three buttons get what their labels need (Vietnamese ones are the longest:
# Hiện nước đi, Giải thích, Câu tiếp theo, which fit the landscape panel at its smallest label size)
ROW_WEIGHTS = {('first', 'prev', 'next', 'last', 'explain', 'practice'): {'explain': 1.5},
               ('hint', 'explain', 'skip'): {'hint': 1.15, 'explain': 0.9, 'skip': 1.2}}
INFO_HEIGHT = 54  # the review info box after the game

# --- layouts: how the canvas is arranged. 'landscape' (desktop always, and a browser window wider than tall): the
# board on the left and the side panel on the right, WINDOW_SIZE. 'portrait' (a browser window taller than wide, see
# layoutFor): PORTRAIT_WIDTH wide and as tall as the window's shape asks (within PORTRAIT_HEIGHTS); from the top the
# opponent's strip, the board, the player's strip, the status slot, the move list (after the game also the review
# info) and the controls, everything in the panel larger by the layout's scale so it reads and taps on a phone.
# Code placing the board or the panel reads the live LAYOUT (setLayout replaces it); the constants above keep the
# landscape values, which Layout('landscape') reproduces exactly. The board is drawn on a subsurface at LAYOUT.board,
# in its own (0, 0) coordinates; boardSquare and toBoard take canvas points to it. The windows (account, How to play,
# Settings) keep their own layout in a board-sized frame, drawn scaled up in portrait (windowTransform, drawWindow).
PORTRAIT_WIDTH = BOARD_WIDTH
PORTRAIT_HEIGHTS = (1400, 1700)  # the portrait canvas's height, from the window's shape, within these
# the portrait panel's scale: the largest (in steps of 0.05) at which it all fits. At 1.6 a button is about 32 to 36 CSS
# px high on a current phone (the canvas is 768 wide): the board and the strips take the room that more would need
PORTRAIT_SCALES = (1.0, 1.6)
PORTRAIT_MIN_LIST_ROWS = 2  # rows of the move list every portrait panel must leave
LAYOUT = None  # the live Layout; made at the end of main.py, once every module it reads constants from is loaded


class Layout:
    """The geometry of one arrangement of the canvas; scale enlarges the panel (1 in landscape)."""

    def __init__(self, kind='landscape', height=None, scale=1.0):
        self.kind = kind
        k = self.scale = scale
        self.stripHeight = round(STRIP_HEIGHT * k)
        if kind == 'portrait':
            self.size = (PORTRAIT_WIDTH, height)
            self.board = p.Rect(0, self.stripHeight, BOARD_WIDTH, BOARD_HEIGHT)
            self.panel = p.Rect(0, 0, PORTRAIT_WIDTH, height)  # everything around the board
            self.panelFill = [p.Rect(0, 0, PORTRAIT_WIDTH, self.board.top),
                              p.Rect(0, self.board.bottom, PORTRAIT_WIDTH, height - self.board.bottom)]
        else:
            self.size = (BOARD_WIDTH + MOVE_LOG_PANEL_WIDTH, BOARD_HEIGHT)
            self.board = p.Rect(0, 0, BOARD_WIDTH, BOARD_HEIGHT)
            self.panel = p.Rect(BOARD_WIDTH, 0, MOVE_LOG_PANEL_WIDTH, MOVE_LOG_PANEL_HEIGHT)
            self.panelFill = [self.panel]
        # the rows of controls (panelLayout): their left edge and width, and the bottom of the last row
        pad = round(PANEL_PADDING * k)
        self.controlsX, self.controlsWidth, self.controlsBottom = self.panel.x + pad, self.panel.width - 2 * pad, \
            self.panel.bottom - pad
        self.rowHeight = round(ROW_HEIGHT * k)
        self.rowGap = round(ROW_GAP * k)
        self.controlGap = round(10 * k)  # between the controls of a row
        self.graphHeight = 2 * self.rowHeight + self.rowGap
        self.labelSize = round(BUTTON_LABEL_SIZE * k)  # the largest panel button label, and the smallest
        self.labelMin = round(BUTTON_LABEL_MIN * k)
        self.statusHeight = round(STATUS_HEIGHT * k)
        self.infoHeight = round(INFO_HEIGHT * k)
        self.menuWidth = round(sidepanel.MENU_WIDTH * k)
        self.banner = p.Rect(0, 0, BOARD_WIDTH, round(36 * k))  # Looking back, across the top of the board
        # the move list: the landscape one scaled, in the middle of the panel
        listX = self.panel.x + (self.panel.width - round(MOVE_LOG_PANEL_WIDTH * k)) // 2
        self.moveRow = round(sidepanel.MOVE_ROW_HEIGHT * k)
        self.moveText = round(sidepanel.MOVE_TEXT_SIZE * k)
        self.movePadding = round(sidepanel.MOVE_LIST_PADDING * k)
        self.moveNumberRight = listX + round(48 * k)
        self.moveColumns = (listX + round(56 * k), listX + round(186 * k))
        self.moveCell = round(sidepanel.MOVE_CELL_WIDTH * k)
        self.scrollbarX = self.panel.right - round(14 * k)


# a panel size scaled by the layout's scale (font sizes and offsets inside the panel's parts)
def scaled(n):
    return round(n * LAYOUT.scale)


# switches the live layout; portrait takes the largest scale at which the busiest panels (PORTRAIT_BUSIEST: during
# a game and in the review after it) all still leave PORTRAIT_MIN_LIST_ROWS rows of moves
def setLayout(kind='landscape', height=None):
    global LAYOUT
    if kind != 'portrait':
        LAYOUT = Layout()
        return LAYOUT
    height = height or PORTRAIT_HEIGHTS[0]
    scale = PORTRAIT_SCALES[1]
    while True:
        LAYOUT = Layout('portrait', height, scale)
        if scale <= PORTRAIT_SCALES[0] or portraitListRows() >= PORTRAIT_MIN_LIST_ROWS:
            return LAYOUT
        scale = round(scale - 0.05, 2)


# panelLayout arguments of the tallest panels: vs the computer during the game, online setup with Rejoin, online in
# a room during the game and, after the game, the host's review with the graph
PORTRAIT_BUSIEST = [(0, False, False, False, False, False), (2, False, True, False, False, False),
                    (2, True, False, False, False, False), (2, True, False, True, True, False)]


# the fewest rows of moves any of PORTRAIT_BUSIEST leaves in the live layout
def portraitListRows():
    rows = []
    for args in PORTRAIT_BUSIEST:
        rects = sidepanel.panelLayout(*args)
        listTop, listBottom = panelAreas(min(rect.y for rect in rects.values()), args[3])['list']
        rows.append((listBottom - listTop - LAYOUT.movePadding) // LAYOUT.moveRow)
    return min(rows)


# (kind, height) of the layout for a browser window of viewport (width, height) CSS px; None (desktop): landscape
def layoutFor(viewport):
    if not viewport or viewport[0] <= 0 or viewport[1] <= viewport[0]:
        return 'landscape', None
    height = round(PORTRAIT_WIDTH * viewport[1] / viewport[0])
    return 'portrait', max(PORTRAIT_HEIGHTS[0], min(PORTRAIT_HEIGHTS[1], height))


# the parts of the panel around the controls (controlsTop: the first row's y), by name: 'topStrip' and 'bottomStrip'
# (the player strips), 'status' (the status slot), 'info' (the review info, after the game) and 'list' (the move
# list's top and bottom y). Landscape: the strips at the top and above the controls, the moves between them;
# portrait: the strips above and below the board, then the status slot (after the game the review info in its
# place), the moves and the controls
def panelAreas(controlsTop, gameOver):
    layout, panel = LAYOUT, LAYOUT.panel
    if layout.kind == 'portrait':
        top = p.Rect(panel.x, 0, panel.width, layout.stripHeight)
        bottom = p.Rect(panel.x, layout.board.bottom, panel.width, layout.stripHeight)
        inset = scaled(10)
        status = p.Rect(panel.x + inset, bottom.bottom + scaled(6), panel.width - 2 * inset, layout.statusHeight)
        # after the game the review info takes the status slot's place (a status message shows over it)
        info = p.Rect(status.x, status.y, status.width, layout.infoHeight)
        listSpan = ((info if gameOver else status).bottom + scaled(4), controlsTop - scaled(6))
    else:
        stripY = controlsTop - ROW_GAP - STRIP_HEIGHT
        top = p.Rect(panel.x, 0, panel.width, STRIP_HEIGHT)
        bottom = p.Rect(panel.x, stripY, panel.width, STRIP_HEIGHT)
        info = p.Rect(panel.x + 10, stripY - 60, panel.width - 20, INFO_HEIGHT)
        status = p.Rect(panel.x + 10, (info.y if gameOver else stripY) - STATUS_HEIGHT - 4, panel.width - 20,
                        STATUS_HEIGHT)
        listSpan = (STRIP_HEIGHT, status.y - 2)
    return {'topStrip': top, 'bottomStrip': bottom, 'status': status, 'info': info, 'list': listSpan}


# a canvas point in the board's own coordinates (the board subsurface's), and whether it is on the board
def toBoard(pos):
    return (pos[0] - LAYOUT.board.x, pos[1] - LAYOUT.board.y)


def onBoard(pos):
    return LAYOUT.board.collidepoint(pos)


def get_text_surface(text, size, color, bold=True, sans=False):
    """
    Returns a cached text surface or renders a new one if not found.
    Reduces the number of font.render calls to once per dynamic change.
    """
    key = (text, size, color, bold, sans)
    if key not in UI_CACHE:
        UI_CACHE[key] = get_font(size, bold, sans).render(text, True, p.Color(color))
    return UI_CACHE[key]


class LocalFont:
    """A font that shows (and measures) its text in the game's language: every text goes through i18n.tr."""

    # fallback: makes a font for the letters this one can't draw (pygame's own font has no Vietnamese, so a button
    # that names a language in its own letters needs one in every language), or None
    def __init__(self, font, fallback=None):
        self._font = font
        self._fallback = fallback
        self._spare = None

    def _fontFor(self, text):
        if self._fallback is not None and any(ord(ch) > 255 for ch in text):
            if self._spare is None:
                self._spare = self._fallback()
            return self._spare
        return self._font

    def render(self, text, *args, **kwargs):
        text = i18n.tr(text)
        return self._fontFor(text).render(text, *args, **kwargs)

    def size(self, text):
        text = i18n.tr(text)
        return self._fontFor(text).size(text)

    def __getattr__(self, name):
        return getattr(self._font, name)


# the font ships with the game: browsers have no system fonts, and SysFont there falls back
# to an already-bold sans font that turns smudgy when bolded again
# sans: pygame's bundled default font (already bold, so bold is ignored), for button labels
# also used directly for text that changes every frame (clocks), which would otherwise fill the surface cache
def get_font(size, bold=True, sans=False):
    key = (size, bold and not sans, sans)
    if key not in FONT_CACHE:
        FONT_CACHE[key] = LocalFont(sansFont(size) if sans else p.font.Font(FONT_BOLD if bold else FONT_REGULAR, size),
                                    (lambda: liberationSans(size)) if sans and i18n.language() == 'en' else None)
    return FONT_CACHE[key]


def liberationSans(size):
    return p.font.Font(FONT_SANS, max(8, round(size * SANS_SCALE)))


# pygame's own font (the button labels' and the tooltips') can't draw Vietnamese, so another language has Liberation
# Sans Bold, scaled to look as big as the default font at the same size
def sansFont(size):
    if i18n.language() == 'en':
        return p.font.Font(None, size)
    return liberationSans(size)


# largest text surface (up to size) that fits in maxWidth
def get_fitting_text(text, maxWidth, size, color, bold=True, sans=False):
    surface = get_text_surface(text, size, color, bold, sans)
    while surface.get_width() > maxWidth and size > 12:
        size -= 2
        surface = get_text_surface(text, size, color, bold, sans)
    return surface


LIGHT_SQUARE_COLOR = (237, 238, 209)
DARK_SQUARE_COLOR = (119, 153, 82)
MOVE_HIGHLIGHT_COLOR = (84, 115, 161)
LAST_MOVE_COLOR = (205, 210, 106)  # the move list's highlight in the light theme (UI['logHighlight'])
# the board's highlights: the last move and the selected piece's square in one warm yellow (stronger on the
# selected square), which reads on every board theme
SQUARE_TINT = (246, 222, 70)
LAST_MOVE_ALPHA = 120
SELECTED_ALPHA = 175
HINT_COLOR = (64, 160, 220)
COORD_SIZE = 17  # the board's rank and file letters (scaled up in portrait, where the board shows smaller)
ARROW_COLOR = HINT_COLOR + (190,)  # hint arrows, and the better move in the analysis
ALT_ARROW_COLOR = (214, 118, 0, 200)  # the winning try, next to the hint's arrow


MOVE_MARKER_COLOR = (0, 0, 0, 62)  # dots and rings showing where the selected piece can go (dark: any board)
MOVE_MARKERS = {}  # 'dot' / 'ring' surfaces, made on first use
DRAG_THRESHOLD = 6  # px the pointer moves with the button held before a press on a piece becomes a drag
DRAG_TARGET_COLOR = (30, 30, 30, 110)  # outline of the square under a dragged piece
# the player's own marks and arrows (right button); see-through like ARROW_COLOR, and readable on every board theme
ANNOTATION_COLORS = {'green': (21, 120, 27, 200), 'red': (200, 32, 32, 200), 'blue': (0, 72, 186, 200)}
# the window's focus events (pygame 2.0.1+; without them the window counts as always focused)
WINDOW_FOCUS_LOST = getattr(p, 'WINDOWFOCUSLOST', -1)
WINDOW_FOCUS_GAINED = getattr(p, 'WINDOWFOCUSGAINED', -1)
KING_FLASH_MS = 600  # a refused move (it would leave the king in check) makes the king's square pulse this long
KING_FLASH_COLOR = (220, 20, 20)
PREMOVE_COLOR = (132, 76, 196)  # the chosen premove's squares: a soft purple that reads on every board theme
PREMOVE_ALPHA = 150
PREMOVE_DROPPED = "Premove canceled: no longer legal"
LOOK_BACK_BANNER = p.Rect(0, 0, BOARD_WIDTH, 36)  # across the top of the board while looking back during a game
# why a move the piece could make is refused (see refusalReason)
REFUSED_IN_CHECK = "You're in check: move the king, block, or capture"
REFUSED_EXPOSES_KING = "That would leave your king in check"
STRIP_COLOR = (222, 224, 190)
DISABLED_COLOR = (165, 165, 165)
CONFIRM_COLOR = (186, 72, 58)  # the action of a confirmation that can't be taken back (Resign, Leave)
SELECTED_OPTION_COLOR = (82, 112, 54)  # the current choice in an open dropdown
NEUTRAL_COLOR = (118, 118, 118)  # Cancel / Decline

# colors of the side panel and the windows, light or dark (Settings); the board keeps BOARD_COLORS.
# Drawing code reads the live dict UI, which setUiTheme() refills. Besides the shared keys:
# textBody (help paragraphs), hoverOutline (a hovered swatch), clockActive / clockIdle / clockText /
# clockTextIdle / clockLow (the clock boxes), blunder / mistake / inaccuracy (analysis marks),
# segment / segmentText (an unselected choice of a Settings switch), accentText (text on the accent color), link
# (text that acts as a link: Forgot password?, Show/Hide, Premium; 4.5:1 on the panel and strips) and
# bannerBg / bannerText (the see-through Looking back bar over the board), scrollTrack / scrollThumb (the move list's
# scrollbar) and graphWhite / graphBlack / graphEdge / graphMiddle (the evaluation graph: White's and Black's areas,
# the line between them and the middle line), recordWon / recordDrawn / recordLost (the profile's bars of results),
# bubble / bubbleText / bubbleBorder (a quick chat message's speech bubble by a player strip) and capturedHalo (the
# thin outline that keeps Black's captured pieces readable on a player strip, see capturedIcon)
PALETTES = {
    'light': {
        'panel': LIGHT_SQUARE_COLOR, 'strip': STRIP_COLOR, 'stripLine': DARK_SQUARE_COLOR,
        'text': (0, 0, 0), 'textDim': (88, 88, 82), 'textBody': (60, 60, 60),
        'button': DARK_SQUARE_COLOR, 'buttonHover': MOVE_HIGHLIGHT_COLOR, 'buttonPressed': (62, 88, 128),
        'buttonDisabled': DISABLED_COLOR, 'buttonText': (255, 255, 255), 'buttonTextDisabled': (240, 240, 240),
        'window': LIGHT_SQUARE_COLOR, 'windowBorder': DARK_SQUARE_COLOR, 'shade': (0, 0, 0, 150),
        'field': (240, 240, 240), 'fieldFocus': (255, 255, 255), 'fieldBorder': (128, 128, 122),
        'fieldBorderFocus': MOVE_HIGHLIGHT_COLOR, 'fieldText': (0, 0, 0),
        'accent': MOVE_HIGHLIGHT_COLOR, 'selectedOption': SELECTED_OPTION_COLOR, 'confirm': CONFIRM_COLOR,
        'neutral': NEUTRAL_COLOR, 'statusBg': (40, 40, 40, 225), 'statusText': (255, 255, 255),
        'error': (178, 34, 34), 'success': (0, 100, 0), 'warning': (149, 78, 0), 'link': (72, 99, 138),
        'infoBox': STRIP_COLOR, 'infoBoxBorder': DARK_SQUARE_COLOR, 'logHighlight': LAST_MOVE_COLOR,
        'tooltipBg': (40, 40, 40), 'tooltipText': (255, 255, 255), 'hoverOutline': (128, 128, 128),
        'clockActive': (255, 255, 255), 'clockIdle': (200, 200, 200), 'clockText': (0, 0, 0),
        'clockTextIdle': (0, 0, 0), 'clockLow': (220, 0, 0),
        'blunder': (192, 29, 29), 'mistake': (155, 76, 0), 'inaccuracy': (118, 96, 0),
        'segment': (222, 222, 214), 'segmentText': (45, 45, 45), 'accentText': (255, 255, 255),
        'bannerBg': (30, 40, 58, 230), 'bannerText': (255, 255, 255),
        'cardBg': (30, 30, 30, 215), 'cardText': (255, 255, 255), 'cardNote': (228, 228, 228),  # the result card
        'scrollTrack': (219, 221, 190), 'scrollThumb': (150, 160, 124),
        'graphWhite': (250, 250, 244), 'graphBlack': (98, 102, 90), 'graphEdge': (150, 152, 140),
        'graphMiddle': (160, 162, 150),
        'recordWon': (92, 150, 62), 'recordDrawn': (168, 170, 158), 'recordLost': (196, 82, 66),
        'bubble': (255, 255, 255), 'bubbleText': (28, 30, 26), 'bubbleBorder': (150, 160, 124),
        'capturedHalo': (246, 247, 232),
    },
    'dark': {
        'panel': (38, 40, 36), 'strip': (50, 53, 47), 'stripLine': (78, 104, 54),
        'text': (232, 232, 225), 'textDim': (182, 185, 176), 'textBody': (208, 210, 201),
        'button': (86, 118, 58), 'buttonHover': MOVE_HIGHLIGHT_COLOR, 'buttonPressed': (62, 88, 128),
        'buttonDisabled': (74, 77, 71), 'buttonText': (242, 242, 236), 'buttonTextDisabled': (146, 149, 142),
        'window': (46, 48, 44), 'windowBorder': (86, 118, 58), 'shade': (0, 0, 0, 170),
        'field': (62, 64, 60), 'fieldFocus': (74, 77, 71), 'fieldBorder': (130, 134, 124),
        'fieldBorderFocus': (112, 148, 204), 'fieldText': (235, 235, 228),
        'accent': (112, 148, 204), 'selectedOption': (62, 88, 42), 'confirm': (168, 66, 54),
        'neutral': (96, 98, 94), 'statusBg': (222, 224, 214, 238), 'statusText': (28, 30, 26),
        'error': (240, 112, 100), 'success': (126, 200, 112), 'warning': (240, 170, 72), 'link': (128, 160, 210),
        'infoBox': (50, 53, 47), 'infoBoxBorder': (86, 118, 58), 'logHighlight': (84, 96, 50),
        'tooltipBg': (222, 224, 214), 'tooltipText': (28, 30, 26), 'hoverOutline': (130, 134, 126),
        'clockActive': (222, 224, 214), 'clockIdle': (66, 69, 63), 'clockText': (20, 20, 18),
        'clockTextIdle': (200, 202, 195), 'clockLow': (200, 30, 30),
        'blunder': (243, 120, 111), 'mistake': (245, 152, 64), 'inaccuracy': (222, 196, 76),
        'segment': (64, 67, 61), 'segmentText': (222, 224, 214), 'accentText': (18, 22, 30),
        'bannerBg': (30, 40, 58, 230), 'bannerText': (255, 255, 255),
        'cardBg': (30, 30, 30, 215), 'cardText': (255, 255, 255), 'cardNote': (228, 228, 228),  # the result card
        'scrollTrack': (54, 57, 51), 'scrollThumb': (112, 118, 104),
        'graphWhite': (214, 216, 206), 'graphBlack': (24, 25, 22), 'graphEdge': (130, 133, 124),
        'graphMiddle': (110, 113, 104),
        'recordWon': (112, 176, 88), 'recordDrawn': (128, 131, 122), 'recordLost': (212, 98, 84),
        'bubble': (74, 78, 70), 'bubbleText': (240, 240, 233), 'bubbleBorder': (120, 126, 112),
        'capturedHalo': (185, 188, 178),
    },
}
UI = dict(PALETTES['light'])
MARK_KINDS = {"??": 'blunder', "?": 'mistake', "?!": 'inaccuracy'}  # analysis mark -> its palette color
BUTTON_RADIUS = 8  # rounded corners of buttons, dropdown options and the status slot
WINDOW_RADIUS = 12  # and of the account, help and settings windows
BUTTON_LABEL_SIZE = 28  # largest button label (sans font)
# a panel row shrinks its labels together down to this size; a label that still doesn't fit (a long name) shrinks alone
BUTTON_LABEL_MIN = 20
MOUSE_HELD = [False]  # the left mouse button is down (from the events), for the pressed look of buttons


def setUiTheme(name):
    UI.clear()
    UI.update(PALETTES.get(name, PALETTES['light']))


# the board's squares can be recolored in Settings (the side panel keeps the green colors above):
# name -> (light square, dark square)
BOARD_THEMES = {"Green": (LIGHT_SQUARE_COLOR, DARK_SQUARE_COLOR),
                "Brown": ((240, 217, 181), (181, 136, 99)),
                "Gray": ((220, 220, 220), (170, 170, 170))}
BOARD_COLORS = list(BOARD_THEMES["Green"])  # light and dark squares of the chosen theme
# piece styles: name -> image folder
PIECE_SETS = {"Modern": "images1", "Classic": "images"}
PIECES = ['bR', 'bN', 'bB', 'bQ', 'bK', 'bp', 'wR', 'wN', 'wB', 'wQ', 'wK', 'wp']


# the language to start in: the one chosen in Settings, or else the browser's (or the system's) when it is Vietnamese
def startingLanguage():
    if settings.isSet('language') and settings.get('language') in dict(i18n.LANGUAGES):
        return settings.get('language')
    return 'vi' if browser.language() == 'vi' else 'en'


def applyLanguage(code):
    i18n.setLanguage(code)
    UI_CACHE.clear()  # the texts drawn so far were in the other language
    FONT_CACHE.clear()  # and the buttons' font depends on the language
    sidepanel.LABEL_FIT_CACHE.clear()  # so does the size at which a label fits its button


def setBoardTheme(name):
    BOARD_COLORS[:] = BOARD_THEMES.get(name, BOARD_THEMES["Green"])


# a color made lighter (amount > 0) or darker (amount < 0)
def shadeColor(color, amount):
    return tuple(max(0, min(255, c + amount)) for c in color[:3])


# color: the button's own color instead of the theme's; it lightens under the mouse and darkens while pressed
# size: the label size (evenLabelSizes); the label still shrinks if it doesn't fit
# textColor: the label's color on a button of its own color (a light one needs dark text)
def drawButton(screen, rect, text, enabled=True, mouse_pos=(-1, -1), arrow=None, color=None, size=None,
               textColor=None):
    # a finger leaves no pointer behind: on a touch screen a button lights up only while it's held down
    hovered = enabled and rect.collidepoint(mouse_pos) and (MOUSE_HELD[0] or not browser.touchScreen())
    pressed = hovered and MOUSE_HELD[0]
    if not enabled:
        fill = UI['buttonDisabled']
    elif color is None:
        fill = UI['buttonPressed'] if pressed else UI['buttonHover'] if hovered else UI['button']
    else:
        fill = shadeColor(color, -25) if pressed else shadeColor(color, 30) if hovered else color
    p.draw.rect(screen, p.Color(*fill[:3]), rect, border_radius=BUTTON_RADIUS)
    p.draw.rect(screen, p.Color(*shadeColor(fill, -28)), rect, 1, border_radius=BUTTON_RADIUS)  # a soft edge
    textColor = UI['buttonTextDisabled'] if not enabled else textColor or UI['buttonText']
    drop = 1 if pressed else 0  # the label sinks a little while pressed

    # leave room on the right for the dropdown arrow
    textObj = get_fitting_text(text, sidepanel.buttonTextWidth(rect, arrow), size or BUTTON_LABEL_SIZE, textColor, sans=True)
    textX = rect.x + (rect.width - (24 if arrow else 0)) / 2 - textObj.get_width() / 2
    screen.blit(textObj, (textX, rect.centery - textObj.get_height() / 2 + 1 + drop))

    if arrow:
        center_x = rect.right - 20
        center_y = rect.centery + drop
        arrowColor = p.Color(textColor)
        if arrow == 'up':
            p.draw.polygon(screen, arrowColor, [(center_x - 6, center_y + 4), (center_x + 6, center_y + 4), (center_x, center_y - 4)])
        else:
            p.draw.polygon(screen, arrowColor, [(center_x - 6, center_y - 4), (center_x + 6, center_y - 4), (center_x, center_y + 4)])


# a short message in its own slot of the side panel (rect), so it never covers the board; up to two lines
def drawStatus(screen, rect, text):
    font = get_font(scaled(17), False)
    lines = wrapText(text, font, rect.width - 20)
    if len(lines) > 2:
        font = get_font(scaled(14), False)
        lines = wrapText(text, font, rect.width - 20)[:2]
    lineHeight = font.get_linesize()
    s = p.Surface(rect.size, p.SRCALPHA)
    p.draw.rect(s, UI['statusBg'], s.get_rect(), border_radius=BUTTON_RADIUS)
    screen.blit(s, rect.topleft)
    y = rect.centery - lineHeight * len(lines) / 2
    for line in lines:
        textObj = font.render(line, True, p.Color(UI['statusText']))
        screen.blit(textObj, (rect.centerx - textObj.get_width() / 2, y))
        y += lineHeight


# dims everything behind a window; a window drawn on its own see-through layer (drawWindow, in portrait) has nothing
# behind it there: the layer's owner dims the canvas instead
def drawShade(screen):
    if screen.get_flags() & p.SRCALPHA:
        return
    shade = p.Surface(screen.get_size())
    shade.set_alpha(UI['shade'][3])
    shade.fill(p.Color(*UI['shade'][:3]))
    screen.blit(shade, (0, 0))


# the rounded box of the account, help and settings windows
def drawWindowBox(screen, box):
    p.draw.rect(screen, p.Color(UI['window']), box, border_radius=WINDOW_RADIUS)
    p.draw.rect(screen, p.Color(UI['windowBorder']), box, 3, border_radius=WINDOW_RADIUS)


WINDOW_MARGIN = 14  # portrait: between a scaled-up window and the canvas's edges


# how a window with this box (in the frame) is shown: (scale, (x, y) of the frame's origin on the canvas)
def windowTransform(box):
    if LAYOUT.kind != 'portrait':
        return 1, (0, 0)
    width, height = LAYOUT.size
    scale = min((width - 2 * WINDOW_MARGIN) / box.width, (height - 2 * WINDOW_MARGIN) / box.height)
    return scale, (width / 2 - box.centerx * scale, height / 2 - box.centery * scale)


# a canvas point in the frame of the window with this box (clicks and the pointer)
def toWindow(pos, box):
    scale, (x, y) = windowTransform(box)
    return (math.floor((pos[0] - x) / scale), math.floor((pos[1] - y) / scale))


# where a rect of the window's frame shows on the canvas (to point at a window's controls from outside, e.g. tests)
def fromWindow(rect, box):
    scale, (x, y) = windowTransform(box)
    left, top = math.ceil(x + rect.x * scale), math.ceil(y + rect.y * scale)
    return p.Rect(left, top, math.floor(x + rect.right * scale) - left, math.floor(y + rect.bottom * scale) - top)


# draws a window: draw(surface) draws it as laid out. Landscape straight onto the screen; portrait on a see-through
# frame, then the box scaled up onto the dimmed canvas
def drawWindow(screen, box, draw):
    scale, (x, y) = windowTransform(box)
    if scale == 1 and (x, y) == (0, 0):
        draw(screen)
        return
    drawShade(screen)
    frame = p.Surface((BOARD_WIDTH, BOARD_HEIGHT), p.SRCALPHA)
    draw(frame)
    area = box.inflate(4, 4).clip(frame.get_rect())
    image = p.transform.smoothscale(frame.subsurface(area), (round(area.width * scale), round(area.height * scale)))
    screen.blit(image, (round(x + area.x * scale), round(y + area.y * scale)))


FIELD_TEXT_SIZE = 20
FIELD_PADDING = 8  # between a field's edge and its text
PASSWORD_TOGGLE_WIDTH = 50  # the Show / Hide switch at the right end of a password field


CARET_STEADY_MS = 600  # the caret stays lit this long after typing or moving it, then blinks


# size: the text's size (the panel's room box grows with the layout's scale; the windows' fields keep theirs)
# how each text field asks the phone's keyboard to behave: (inputmode, autocapitalize, autocomplete)
KEYBOARD_KINDS = {'login': ('email', 'off', 'username'), 'email': ('email', 'off', 'email'),
                  'username': ('text', 'off', 'username'), 'password': ('text', 'off', 'current-password'),
                  'room': ('text', 'characters', 'off')}


# one text field as the page needs it (browser.keyboardSync): its rect on the canvas, how to type into it, its text
# hidden: a password that isn't shown (the input is a password input too)
def keyboardSpec(rect, field, mode='text', caps='off', auto='off', hidden=False):
    return {'x': rect.x, 'y': rect.y, 'w': rect.width, 'h': rect.height, 'type': 'password' if hidden else 'text',
            'mode': mode, 'caps': caps, 'auto': auto, 'max': field.maxLength, 'value': field.value,
            'caret': field.caret}


def fieldFont(size=FIELD_TEXT_SIZE):
    return get_font(size, False)


def passwordToggleRect(rect):
    return p.Rect(rect.right - PASSWORD_TOGGLE_WIDTH - 5, rect.y + 5, PASSWORD_TOGGLE_WIDTH, rect.height - 10)


# where a field's text goes (left of the Show / Hide switch of a password field)
def fieldTextArea(rect, field):
    right = passwordToggleRect(rect).x - 4 if field.password else rect.right - FIELD_PADDING
    return p.Rect(rect.x + FIELD_PADDING, rect.y, right - rect.x - FIELD_PADDING, rect.height)


# a click at x in the field's rect puts the caret at the nearest character boundary
def placeCaret(field, rect, x, showPassword=False, size=FIELD_TEXT_SIZE):
    field.setCaretFromX(fieldFont(size), x - fieldTextArea(rect, field).x, field.scroll, showPassword)


def drawTextField(screen, rect, field, focused, mouse_pos=(-1, -1), showPassword=False, placeholder="",
                  radius=6, size=FIELD_TEXT_SIZE):
    p.draw.rect(screen, p.Color(UI['fieldFocus'] if focused else UI['field']), rect, border_radius=radius)
    p.draw.rect(screen, p.Color(UI['fieldBorderFocus'] if focused else UI['fieldBorder']), rect, 2,
                border_radius=radius)
    area = fieldTextArea(rect, field)
    font = fieldFont(size)
    shown = field.shown(showPassword)
    scroll = field.scrollFor(font, area.width, showPassword)
    oldClip = screen.get_clip()
    screen.set_clip(area.inflate(2, 0).clip(oldClip))  # long text scrolls under the field's edges
    if shown:
        textObj = font.render(shown, True, p.Color(UI['fieldText']))
        screen.blit(textObj, (area.x - scroll, area.centery - textObj.get_height() / 2))
    elif placeholder:
        textObj = get_text_surface(placeholder, size, UI['textDim'], False)
        screen.blit(textObj, (area.x, area.centery - textObj.get_height() / 2))
    ticks = p.time.get_ticks()
    if focused and (ticks - field.edited < CARET_STEADY_MS or (ticks // 530) % 2 == 0):
        x = area.x + field.caretX(font, showPassword) - scroll
        half = round(11 * size / FIELD_TEXT_SIZE)
        p.draw.line(screen, p.Color(UI['fieldText']), (x, area.centery - half), (x, area.centery + half - 1), 2)
    screen.set_clip(oldClip)
    if field.password:
        toggle = passwordToggleRect(rect)
        if toggle.collidepoint(mouse_pos):
            p.draw.rect(screen, p.Color(UI['segment']), toggle, border_radius=4)
        label = get_text_surface("Hide" if showPassword else "Show", 20, UI['link'], sans=True)
        screen.blit(label, (toggle.centerx - label.get_width() / 2, toggle.centery - label.get_height() / 2 + 1))


def scrollbarRects(x, top, height, rows, visible, first):
    if rows <= visible:
        return None, None
    track = p.Rect(x, top, sidepanel.SCROLLBAR_WIDTH, height)
    thumbHeight = max(sidepanel.SCROLLBAR_MIN_THUMB, round(track.height * visible / rows))
    thumbY = track.y + round((track.height - thumbHeight) * first / (rows - visible))
    return track, p.Rect(track.x, thumbY, sidepanel.SCROLLBAR_WIDTH, thumbHeight)


# the first row shown with the thumb's top at thumbTop (dragging the thumb); layout has 'track', 'thumb', 'rows', 'visible'
def firstRowForThumb(layout, thumbTop):
    track, thumb = layout['track'], layout['thumb']
    if track is None:
        return 0
    span = layout['rows'] - layout['visible']
    room = max(1, track.height - thumb.height)
    return round(min(max(thumbTop - track.y, 0), room) / room * span)


def drawScrollbar(screen, layout, held=False):
    if layout['track'] is not None:
        radius = sidepanel.SCROLLBAR_WIDTH // 2
        p.draw.rect(screen, p.Color(UI['scrollTrack']), layout['track'], border_radius=radius)
        p.draw.rect(screen, p.Color(UI['accent'] if held else UI['scrollThumb']), layout['thumb'], border_radius=radius)


TOUCH_WORDS = [(re.compile(r"\bClick(ing|s)?\b"), lambda m: {"": "Tap", "ing": "Tapping", "s": "Taps"}[m.group(1) or ""]),
               (re.compile(r"\bclick(ing|s)?\b"), lambda m: {"": "tap", "ing": "tapping", "s": "taps"}[m.group(1) or ""]),
               (re.compile(r"\bNhấp\b"), lambda m: "Chạm"), (re.compile(r"\bnhấp\b"), lambda m: "chạm")]


# a text that tells the player to click, for a phone or tablet: tap (applied to the translation)
def touchWording(text):
    for pattern, replacement in TOUCH_WORDS:
        text = pattern.sub(replacement, text)
    return text


PARAGRAPH_BREAK = "\n\n"  # between the paragraphs of one text (a card's parts)


# splits text into lines that fit in maxWidth
def wrapText(text, font, maxWidth, touch=False):
    text = i18n.tr(text)  # the lines are cut from the translation
    if touch:
        text = touchWording(text)
    lines = []
    # paragraphs (texts joined with PARAGRAPH_BREAK) keep an empty line between them
    for paragraph in (part for part in text.split(PARAGRAPH_BREAK) if part.strip()):
        if lines:
            lines.append("")
        line = ""
        for word in paragraph.split():
            candidate = (line + " " + word).strip()
            if line and font.size(candidate)[0] > maxWidth:
                lines.append(line)
                line = word
            else:
                line = candidate
        if line:
            lines.append(line)
    return lines


# game pixels per pixel of the real screen: the page (or a resized desktop window) shows the game smaller or larger,
# so a gap that must clear the system's pointer is this many times its size in screen pixels; 1 when unknown
def pointerScale(screenSize):
    try:
        window = (browser.viewportSize() if browser.inBrowser()
                  else p.display.get_window_size() if appwindow.DESKTOP_WINDOW else None)
        if not window:
            return 1
        shown = min(window[0] / screenSize[0], window[1] / screenSize[1])
        return 1 / shown if shown > 0 else 1
    except Exception:
        return 1


# where a tooltip for text goes with the pointer at pos: below and right of it, clear of the pointer's arrow (about
# 12 by 22 screen pixels; scale: pointerScale), kept inside the screen
def tooltipRect(text, pos, screenSize, scale=1):
    width, height = get_font(scaled(sidepanel.TOOLTIP_SIZE), True, True).size(text)
    rect = p.Rect(pos[0] + round(12 * scale), pos[1] + round(22 * scale), width + 18, height + 12)
    if rect.bottom > screenSize[1] - 4:
        rect.bottom = pos[1] - round(10 * scale)  # above the pointer instead
    rect.clamp_ip(p.Rect(4, 4, screenSize[0] - 8, screenSize[1] - 8))
    return rect


def drawTooltip(screen, text, pos):
    rect = tooltipRect(text, pos, screen.get_size(), max(1, pointerScale(screen.get_size())))
    p.draw.rect(screen, p.Color(UI['tooltipBg']), rect, border_radius=6)
    p.draw.rect(screen, p.Color(*shadeColor(UI['tooltipBg'], 40 if sum(UI['tooltipBg']) < 384 else -40)), rect, 1,
                border_radius=6)
    textObj = get_text_surface(text, scaled(sidepanel.TOOLTIP_SIZE), UI['tooltipText'], sans=True)
    screen.blit(textObj, (rect.x + 9, rect.centery - textObj.get_height() / 2 + 1))
    return rect


CURSOR = ['arrow']  # the pointer's current look: 'hand' over anything clickable, 'ibeam' over text fields, else 'arrow'
SYSTEM_CURSORS = {'hand': 'SYSTEM_CURSOR_HAND', 'ibeam': 'SYSTEM_CURSOR_IBEAM', 'arrow': 'SYSTEM_CURSOR_ARROW'}


# changes the pointer's look, only when it should look different; some platforms (or pygame builds) can't
def setCursor(kind):
    if CURSOR[0] == kind:
        return
    CURSOR[0] = kind
    try:
        cursor = getattr(p, SYSTEM_CURSORS.get(kind, ''), p.SYSTEM_CURSOR_ARROW)
        try:
            p.mouse.set_cursor(cursor)
        except TypeError:  # pygame 2.0.0 sets system cursors only through set_system_cursor
            p.mouse.set_system_cursor(cursor)
    except Exception:  # e.g. no cursor support (headless)
        pass


# a check mark at the left of a button, for the current choice in a dropdown
def drawCheckMark(screen, rect):
    x, y = rect.x + scaled(12), rect.centery
    p.draw.lines(screen, p.Color(UI['buttonText']), False, [(x, y), (x + scaled(6), y + scaled(6)),
                                                             (x + scaled(17), y - scaled(7))], 3)


# three lines, for the menu button
def drawMenuIcon(screen, rect):
    color = p.Color(UI['buttonText'])
    for dy in (-7, 0, 7):
        p.draw.rect(screen, color, p.Rect(rect.centerx - scaled(10), rect.centery + scaled(dy) - 1, scaled(20), 3),
                    border_radius=1)


# the open menu's items over the panel, like dropdown options; states: which can be clicked (controlStates)
def drawMenu(screen, menuRect, states, mouse_pos):
    drawPopup(screen, sidepanel.menuItemRects(menuRect), sidepanel.menuLabels(browser.touchScreen()), states, mouse_pos)


# a list opened from a button (popupItemRects): its frame and its items as buttons, with one label size
def drawPopup(screen, rects, labels, states, mouse_pos):
    box = sidepanel.popupBoxRect(rects)
    p.draw.rect(screen, p.Color(UI['window']), box, border_radius=BUTTON_RADIUS + 4)
    p.draw.rect(screen, p.Color(UI['windowBorder']), box, 2, border_radius=BUTTON_RADIUS + 4)
    names = list(rects)
    size = sidepanel.evenLabelSizes([names], rects, labels)[names[0]]
    for name, rect in rects.items():
        drawButton(screen, rect, labels[name], states.get(name, True), mouse_pos, size=size)


def drawNavIcon(screen, rect, name):
    cx, cy = rect.center
    white = p.Color(UI['buttonText'])
    s = scaled
    if name in ('first', 'prev'):
        tip = cx - s(5) if name == 'prev' else cx - s(3)
        p.draw.polygon(screen, white, [(tip, cy), (tip + s(11), cy - s(8)), (tip + s(11), cy + s(8))])
        if name == 'first':
            p.draw.rect(screen, white, p.Rect(tip - s(5), cy - s(8), s(3), 2 * s(8) + 1))
    else:
        tip = cx + s(5) if name == 'next' else cx + s(3)
        p.draw.polygon(screen, white, [(tip, cy), (tip - s(11), cy - s(8)), (tip - s(11), cy + s(8))])
        if name == 'last':
            p.draw.rect(screen, white, p.Rect(tip + s(3), cy - s(8), s(3), 2 * s(8) + 1))


# modules that use this one at import time: imported last, so this one is complete by then
import appwindow  # noqa: E402
import sidepanel  # noqa: E402

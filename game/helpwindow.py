"""The How to play window: its pages, board diagrams and touch wording."""
import pygame as p
import browser
import uikit
from uikit import (ANNOTATION_COLORS, ARROW_COLOR, BOARD_COLORS, DIAGRAM_IMAGES, HELP_ICON_SIZE, HELP_IMAGES,
                   LAST_MOVE_ALPHA, ROW_HEIGHT, SQUARE_TINT, UI, drawShade, drawWindowBox, get_font, get_text_surface,
                   wrapText)
from boardview import arrowPolygon
from accountwindow import ACCOUNT_BOX


# small board diagrams beside a help item's text (drawMiniBoard): files left to right and ranks top to bottom as
# shown, pieces by square, arrows (start, end[, color]: ARROW_COLOR when none; drawn under the pieces), 'ghosts'
# (where a piece ends up, see-through), 'rings' (a piece that is taken), 'tints' (the last move) and 'check'
CHECK_DIAGRAM = {'files': "bcde", 'ranks': "8765", 'pieces': {'e8': 'bK', 'c7': 'bp', 'd6': 'bp', 'e7': 'bp', 'b5': 'wB'},
                 'arrows': [('b5', 'e8', ANNOTATION_COLORS['red'])], 'check': 'e8'}
PROMOTION_DIAGRAM = {'files': "def", 'ranks': "87", 'pieces': {'e7': 'wp'}, 'arrows': [('e7', 'e8')],
                     'ghosts': {'e8': 'wQ'}}
CASTLING_DIAGRAM = {'files': "efgh", 'ranks': "21", 'pieces': {'e1': 'wK', 'h1': 'wR', 'f2': 'wp', 'g2': 'wp', 'h2': 'wp'},
                    'arrows': [('e1', 'g1')], 'ghosts': {'g1': 'wK', 'f1': 'wR'}}
EN_PASSANT_DIAGRAM = {'files': "def", 'ranks': "765", 'pieces': {'d5': 'bp', 'e5': 'wp'}, 'arrows': [('e5', 'd6')],
                      'rings': ['d5'], 'tints': ['d7', 'd5']}
HELP_DIAGRAM_SQ = 36  # a diagram's squares (px)
HELP_DIAGRAM_LABEL = 14  # room for the rank numbers on the left and the file letters below
HELP_DIAGRAM_GAP = 16  # between an item's text and its diagram
HELP_MAX_EXTRA_GAP = 26  # a short page: at most this much more between its items...
HELP_MAX_TOP_SHIFT = 56  # ...and it starts at most this much lower

# (title, items); an item is (piece icon or None, heading, text), or (icon, heading, text, diagram)
HELP_PAGES = [
    ("The goal", [
        (None, "Checkmate wins",
         "Attack the opponent's king so that it has no way to escape. You may never leave your own king "
         "under attack."),
        (None, "Taking turns",
         "White moves first, then the players take turns, one move each. Click one of your pieces, then a "
         "square it can go to, or drag it there (see On the board)."),
        (None, "Capturing",
         "Move onto an opponent's piece to take it. The pieces each side has taken, and who is ahead in "
         "material, are shown next to the players' names."),
        (None, "Draws",
         "No legal move while not in check (stalemate), the same position three times, 50 moves each without "
         "a capture or pawn move, too few pieces left to checkmate, or a draw both players agree to."),
    ]),
    ("How the pieces move", [
        ('wK', "King", "One square in any direction."),
        ('wQ', "Queen", "Any number of squares in a straight line: along a row, a column or a diagonal."),
        ('wR', "Rook", "Any number of squares along a row or a column."),
        ('wB', "Bishop", "Any number of squares along a diagonal."),
        ('wN', "Knight", "In an L: two squares one way, then one square to the side. It jumps over other pieces."),
        ('wp', "Pawn",
         "One square forward, or two from its starting square. It captures one square diagonally forward."),
    ]),
    ("Check and promotion", [
        (None, "Check",
         "When your king is attacked, move it, block the attack or take the attacker. The king's square turns "
         "red, and only moves that get out of check are allowed.", CHECK_DIAGRAM),
        (None, "Promotion",
         "A pawn that reaches the far side becomes a queen, rook, bishop or knight. Pick one from the pieces "
         "shown over the square, or click elsewhere to take the move back.", PROMOTION_DIAGRAM),
    ]),
    ("Special moves", [
        (None, "Castling",
         "Click the king, then the square two steps toward a rook: the rook jumps to the king's other side. "
         "Neither piece may have moved, the squares between must be empty, and the king can't be in check or "
         "cross an attacked square.", CASTLING_DIAGRAM),
        (None, "En passant",
         "A pawn that moves two squares can be taken by an enemy pawn beside it, as if it had moved only one, "
         "but only on the very next move. Here Black's pawn has just moved from d7 to d5.", EN_PASSANT_DIAGRAM),
    ]),
    ("On the board", [
        (None, "Moving",
         "Click a piece to see where it can go: dots on free squares, rings around pieces it can take. Then "
         "click one of them, or drag the piece there. A move that would leave your king in check is refused, "
         "and the king's square flashes."),
        (None, "Arrows and marks",
         "Right-click a square to circle it, or drag with the right button to draw an arrow. Hold Shift for "
         "red, Ctrl or Alt for blue. A left click on the board clears them."),
        (None, "Premoves",
         "While your opponent thinks, choose your next move: its squares turn purple, and it's played as soon "
         "as your turn comes if it's still legal. Right-click or Esc cancels it (Settings can turn premoves off)."),
        (None, "Looking back",
         "The arrow keys, or a click on a move in the list, show earlier positions, during the game too: End "
         "or a click on the board returns. After the game, Analyze game marks mistakes with ?!, ? and ??."),
    ]),
    ("Game modes", [
        (None, "Local vs AI",
         "Play the computer. Choose its level, from Easy to Impossible, and whether you play White, Black or "
         "a random side."),
        (None, "Local 2-Player", "Two players take turns on the same screen."),
        (None, "Online Multiplayer",
         "Play a friend on another device, in a room of your own: see Playing online, the next page."),
        (None, "Clock",
         "Pick a time control before the game. 3+2 means three minutes each, plus two seconds for every "
         "move. Running out of time loses."),
        (None, "Account",
         "Sign in to keep your games, see your record and get an online rating. Forgot your password? Sign in "
         "has a reset link."),
    ]),
    ("Puzzles", [
        (None, "Solving a puzzle",
         "Choose Puzzles in the Mode list. Find the best move for the side shown, then the next ones: after "
         "each right move the opponent answers. A wrong move comes back, and the first one of a puzzle lowers "
         "your puzzle rating."),
        (None, "Hint and Skip",
         "Hint shows the next move: a puzzle solved with a hint leaves your rating alone. Skip counts as a miss "
         "and shows the solution; then Next puzzle goes on. Restart tries the same puzzle again."),
        (None, "Your rating",
         "Puzzles get harder as your puzzle rating rises. The rating and your streak are kept on this device, "
         "and the puzzle's themes show once it is solved."),
        (None, "Your mistakes",
         "After Analyze game, Practice turns your mistakes into puzzles: find a better move. Signed in, Your "
         "mistakes in the Mode list brings back your last game's, and with Premium every game's."),
    ]),
    ("Playing online", [
        (None, "Hosting a room",
         "Choose Online Multiplayer and click Host: you play White. Copy link puts an invite link on the "
         "clipboard to send your friend, or tell them the room code."),
        (None, "Joining",
         "Open the invite link and click Join, or type or paste the code in the room box and click Join "
         "(Black)."),
        (None, "Quick chat",
         "Chat opens a list of short messages, like Good luck! or Good game!. Each shows for a few seconds in "
         "a bubble by its sender's name."),
        (None, "Is your opponent there?",
         "The line under the room code says whether your opponent is connected, or has gone quiet and may have "
         "left."),
        (None, "Rejoin and Your move",
         "Rejoin returns to your last room, say after a reload. If your turn comes while you're in another tab "
         "or window, its title says Your move and a chime plays."),
    ]),
    ("Buttons and keys", [
        (None, "Hint", "Shows a good move on the board, up to 5 times a day."),
        (None, "Undo (Z) and Restart (R)",
         "Take back your last move (and the computer's reply). Online, the opponent must agree, and Restart "
         "leaves the room."),
        (None, "Resign and Offer Draw",
         "Give up the game, or offer a draw. The computer only accepts a draw when it is losing."),
        (None, "Menu (three lines, bottom right)",
         "Save the game as a PGN file or open one, Flip board (F), Settings (board, pieces, theme, sound) "
         "and How to play."),
        (None, "Move list and graph",
         "Scroll with the wheel or the scrollbar, or drag the list. After Analyze game, click or drag on the "
         "graph of who was better to see that moment."),
        (None, "How to play (H)",
         "Opens this window. Esc closes it. Rest the pointer on a button to see what it does, or why it's grayed "
         "out."),
    ]),
]


def helpLayout():
    box = ACCOUNT_BOX
    x, width = box.x + 40, box.width - 80
    buttonWidth = (width - 20) // 3
    y = box.bottom - 24 - ROW_HEIGHT
    return {'box': box,
            'prev': p.Rect(x, y, buttonWidth, ROW_HEIGHT),
            'close': p.Rect(x + buttonWidth + 10, y, buttonWidth, ROW_HEIGHT),
            'next': p.Rect(x + 2 * (buttonWidth + 10), y, buttonWidth, ROW_HEIGHT)}


# returns the page to show after the click, or None to close the window
def helpClick(page, location):
    rects = helpLayout()
    if rects['close'].collidepoint(location):
        return None
    if rects['prev'].collidepoint(location):
        return max(page - 1, 0)
    if rects['next'].collidepoint(location):
        return min(page + 1, len(HELP_PAGES) - 1)
    return page


def helpKey(page, key):
    if key in (p.K_ESCAPE, p.K_h, p.K_F1):
        return None
    if key in (p.K_LEFT, p.K_UP):
        return max(page - 1, 0)
    if key in (p.K_RIGHT, p.K_DOWN):
        return min(page + 1, len(HELP_PAGES) - 1)
    return page


def diagramSize(diagram):
    return (HELP_DIAGRAM_LABEL + len(diagram['files']) * HELP_DIAGRAM_SQ,
            len(diagram['ranks']) * HELP_DIAGRAM_SQ + HELP_DIAGRAM_LABEL)


# where each item of a help page goes: {'top', 'textX', 'lines' (the text wrapped), 'diagram' (its rect beside the
# text, at the right, or None), 'bottom'}; the next item starts 12 px below the bottom
def helpPageLayout(page):
    box = ACCOUNT_BOX
    x, width = box.x + 40, box.width - 80
    font = get_font(17, False)
    y = box.y + 82
    layout = []
    for item in HELP_PAGES[page][1]:
        icon, heading, text = item[:3]
        diagram = item[3] if len(item) > 3 else None
        textX = x + (HELP_ICON_SIZE + 12 if icon else 0)
        right = x + width
        diagramRect = None
        if diagram:
            diagramWidth, diagramHeight = diagramSize(diagram)
            diagramRect = p.Rect(right - diagramWidth, y + 4, diagramWidth, diagramHeight)
            right = diagramRect.x - HELP_DIAGRAM_GAP
        lines = wrapText(text, font, right - textX, touch=browser.touchScreen())
        bottom = max(y + 24 + 20 * len(lines), y + (HELP_ICON_SIZE if icon else 0),
                     diagramRect.bottom if diagramRect else 0)
        layout.append({'top': y, 'textX': textX, 'lines': lines, 'diagram': diagramRect, 'bottom': bottom})
        y = bottom + 12
    # a short page gets some more room between its items, and sits a little lower, so the window isn't left with
    # a large empty area above its buttons (the window is as tall as the tallest page)
    free = helpLayout()['prev'].y - 12 - layout[-1]['bottom']
    extra = max(0, min(free // (len(layout) + 1), HELP_MAX_EXTRA_GAP))
    shift = max(0, min((free - extra * (len(layout) - 1)) // 2, HELP_MAX_TOP_SHIFT))
    for k, placed in enumerate(layout):
        down = shift + k * extra
        placed['top'] += down
        placed['bottom'] += down
        if placed['diagram']:
            placed['diagram'] = placed['diagram'].move(0, down)
    return layout


# a few squares of the board (diagram: see CHECK_DIAGRAM) in the board's colors and pieces, with file and rank
# labels, at pos (its top-left, labels included)
def drawMiniBoard(screen, pos, diagram):
    files, ranks, sq = diagram['files'], diagram['ranks'], HELP_DIAGRAM_SQ
    board = p.Rect(pos[0] + HELP_DIAGRAM_LABEL, pos[1], len(files) * sq, len(ranks) * sq)

    def square(name):  # on the layer, which has the board's size
        return p.Rect(files.index(name[0]) * sq, ranks.index(name[1]) * sq, sq, sq)

    for f in files:
        for r in ranks:
            light = ('abcdefgh'.index(f) + int(r)) % 2 == 0  # a1 is dark
            p.draw.rect(screen, p.Color(BOARD_COLORS[0 if light else 1]), square(f + r).move(board.topleft))
    layer = p.Surface(board.size, p.SRCALPHA)  # see-through tints, marks and arrows
    for name in diagram.get('tints', ()):
        layer.fill(SQUARE_TINT + (LAST_MOVE_ALPHA,), square(name))
    if diagram.get('check'):
        layer.fill((255, 0, 0, 110), square(diagram['check']))
    for arrow in diagram.get('arrows', ()):  # under the pieces: a ghost at the end still shows
        color = arrow[2] if len(arrow) > 2 else ARROW_COLOR
        p.draw.polygon(layer, color, arrowPolygon(square(arrow[0]).center, square(arrow[1]).center, sq))
    screen.blit(layer, board.topleft)
    for name, piece in diagram.get('ghosts', {}).items():
        ghost = DIAGRAM_IMAGES[piece].copy()
        ghost.set_alpha(150)
        screen.blit(ghost, square(name).move(board.topleft))
    for name, piece in diagram['pieces'].items():
        screen.blit(DIAGRAM_IMAGES[piece], square(name).move(board.topleft))
    layer.fill((0, 0, 0, 0))
    for name in diagram.get('rings', ()):
        p.draw.circle(layer, ANNOTATION_COLORS['red'], square(name).center, sq // 2 - 1, 3)
    screen.blit(layer, board.topleft)
    p.draw.rect(screen, p.Color(UI['textDim']), board.inflate(2, 2), 1)
    for i, f in enumerate(files):
        label = get_text_surface(f, 13, UI['textDim'], False)
        screen.blit(label, (board.x + i * sq + (sq - label.get_width()) // 2, board.bottom + 1))
    for i, r in enumerate(ranks):
        label = get_text_surface(r, 13, UI['textDim'], False)
        screen.blit(label, (pos[0] + (HELP_DIAGRAM_LABEL - 3 - label.get_width()) // 2,
                            board.y + i * sq + (sq - label.get_height()) // 2))


def drawHelpWindow(screen, page, mouse_pos):
    drawShade(screen)
    rects = helpLayout()
    box = rects['box']
    drawWindowBox(screen, box)
    x, width = box.x + 40, box.width - 80

    title, items = HELP_PAGES[page]
    titleObj = uikit.get_fitting_text(title, width - 60, 32, UI['text'])
    screen.blit(titleObj, (box.centerx - titleObj.get_width() / 2, box.y + 26))
    pageObj = get_text_surface("%d / %d" % (page + 1, len(HELP_PAGES)), 16, UI['textDim'], False)
    screen.blit(pageObj, (box.right - 16 - pageObj.get_width(), box.y + 14))

    textFont = get_font(17, False)
    for item, placed in zip(items, helpPageLayout(page)):
        icon, heading = item[:2]
        y = placed['top']
        if icon:
            screen.blit(HELP_IMAGES[icon], (x, y))
        screen.blit(get_text_surface(heading, 19, UI['text'], True), (placed['textX'], y))
        y += 24
        for line in placed['lines']:
            screen.blit(textFont.render(line, True, p.Color(UI['textBody'])), (placed['textX'], y))
            y += 20
        if placed['diagram']:
            drawMiniBoard(screen, placed['diagram'].topleft, item[3])

    buttons = {'prev': ("Back", page > 0), 'close': ("Close", True), 'next': ("Next", page < len(HELP_PAGES) - 1)}
    for name, (label, enabled) in buttons.items():
        uikit.drawButton(screen, rects[name], label, enabled, mouse_pos)

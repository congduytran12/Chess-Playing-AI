"""The side panel: which controls it shows (panelRows, panelLayout), player strips, the move list, the evaluation
graph, review info, the coach's card, puzzle info, tooltips and disabled reasons, chat bubbles and the result card."""
import pygame as p
import re
import browser
import hints
import i18n
import llm
import math
import mistakes
from account import account
import config
import uikit
from config import (CHAT_FADE_MS, CLOCK_OPTIONS, EVAL_CAP, LEVEL_OPTIONS, MISTAKES_MODE, MODE_OPTIONS, PIECE_VALUES,
                    PUZZLE_MODES, QUICK_CHAT, SIDE_OPTIONS)
from gamerules import capEval, formatEval
from uikit import (BOARD_WIDTH, BUTTON_RADIUS, CAPTURED_ICONS, CONTROL_WEIGHTS, IMAGES, MARK_KINDS,
                   MOVE_LOG_PANEL_WIDTH, PANEL_X, PIECE_SETS, ROW_GAP, ROW_HEIGHT, ROW_WEIGHTS, SMALL_IMAGES,
                   SMALL_PIECE_SIZE, TURN_BAR_WIDTH, UI, drawPopup, drawScrollbar, firstRowForThumb, get_font,
                   get_text_surface, scaled, scrollbarRects, wrapText)


# names of the panel controls, row by row from the top; which controls exist depends on the mode
# graph: after the game, once an analysis exists, its evaluation graph replaces the Analyze game button, Explain (the
# coach on the shown move) takes the Hint button's place and Practice (the player's mistakes as puzzles) joins the
# moves' arrows
# guest: online in a room as the guest, who has no invite link to copy (only the host invites)
# online in a room the hint shares the row of Copy link and Chat
def panelRows(modeIndex, connected, canRejoin=False, reviewing=False, graph=False, guest=False):
    if modeIndex == 0:  # Local vs AI
        rows = [['mode'], ['level', 'side'], ['clock', 'hint']]
    elif modeIndex == 1:  # Local 2-Player
        rows = [['mode'], ['clock', 'hint']]
    elif modeIndex in PUZZLE_MODES:  # the puzzle's text, the hint, and skipping to the next one
        # one of the player's own mistakes can also be explained (the coach, once it is set up)
        rows = [['mode'], ['puzzleInfo'], ['hint', 'explain', 'skip'] if modeIndex == MISTAKES_MODE and llm.enabled()
                else ['hint', 'skip']]
    elif not connected:  # Online, choosing a room
        rows = [['mode'], ['room', 'clock'], ['host', 'join']]
        if canRejoin:
            rows.append(['rejoin'])
    else:  # Online, in a room: Copy link (host), the quick chat and the hint under the room's line
        rows = [['mode'], ['roomInfo'], ['chat', 'hint'] if guest else ['invite', 'chat', 'hint']]
    if reviewing and uikit.LAYOUT is not None and uikit.LAYOUT.kind == 'portrait':
        # a phone has no room to spare: after the game the rows that set up a game, the hint (off now), the room's
        # line and Copy link (the opponent is here; the strip's note says if they leave) give way to the review;
        # they come back with the next game
        rows = [[name for name in row if name not in ('hint', 'invite')] for row in rows
                if not set(row) & {'level', 'side', 'clock', 'roomInfo'}]
    if reviewing:  # after the game: analysis and stepping through the moves
        arrows = ['first', 'prev', 'next', 'last']
        if graph and llm.enabled():
            # once analyzed, the coach explains the shown move: in the Hint button's place (it is off after the
            # game), or among the arrows where there is no Hint (a phone's compact review, online without a room)
            if any('hint' in row for row in rows):
                rows = [['explain' if name == 'hint' else name for name in row] for row in rows]
            else:
                arrows.append('explain')
        rows += [['graph' if graph else 'analyze'], arrows + (['practice'] if graph else [])]
    elif modeIndex in (0, 1) or (modeIndex == 2 and connected):  # online without a room: no game to resign yet
        rows.append(['resign', 'draw'])
    rows.append(['undo', 'restart', 'account', 'menu'])  # the menu holds the rarer actions (MENU_ITEMS)
    return rows


# rects of the panel controls, by name (the graph is a taller row, GRAPH_HEIGHT)
def panelLayout(modeIndex, connected, canRejoin=False, reviewing=False, graph=False, guest=False):
    rows = panelRows(modeIndex, connected, canRejoin, reviewing, graph, guest)
    rects = {}
    layout = uikit.LAYOUT
    heights = [layout.graphHeight if row == ['graph'] else layout.rowHeight for row in rows]
    y = layout.controlsBottom - sum(heights) - (len(rows) - 1) * layout.rowGap
    gap = layout.controlGap
    for row, height in zip(rows, heights):
        # controls share the row width, 10px apart (scaled); CONTROL_WEIGHTS makes some narrower, ROW_WEIGHTS some rows'
        weights = {**CONTROL_WEIGHTS, **ROW_WEIGHTS.get(tuple(row), {})}
        unit = (layout.controlsWidth - gap * (len(row) - 1)) / sum(weights.get(name, 1) for name in row)
        x = layout.controlsX
        for i, name in enumerate(row):
            width = round(unit * weights.get(name, 1))
            if i == len(row) - 1:
                width = layout.controlsX + layout.controlsWidth - x  # last one absorbs rounding
            rects[name] = p.Rect(x, y, width, height)
            x += width + gap
        y += height + layout.rowGap
    return rects


DROPDOWNS = ('mode', 'level', 'side', 'clock')  # panel controls that open a list of options


# room a button leaves for its label (a dropdown also shows its arrow)
def buttonTextWidth(rect, arrow=False):
    return rect.width - (36 if arrow else 12)


LABEL_FIT_CACHE = {}  # (text, width, largest, smallest) -> largest label size that fits


# the panel's label sizes run from LAYOUT.labelSize down to LAYOUT.labelMin (BUTTON_LABEL_SIZE and BUTTON_LABEL_MIN
# in landscape)
def labelFitSize(text, width):
    key = (text, width, uikit.LAYOUT.labelSize, uikit.LAYOUT.labelMin)
    if key not in LABEL_FIT_CACHE:
        size = uikit.LAYOUT.labelSize
        while size > uikit.LAYOUT.labelMin and get_font(size, True, True).size(text)[0] > width:
            size -= 1
        LABEL_FIT_CACHE[key] = size
    return LABEL_FIT_CACHE[key]


# one label size per row of buttons, the largest at which every label in the row fits, so a row reads evenly
# rows: lists of names (panelRows), rects and labels by name; icon buttons (empty labels) don't count
def evenLabelSizes(rows, rects, labels):
    sizes = {}
    for row in rows:
        # the Account button's label is the player's own name (or "Sign in"): it fits on its own, so a long one
        # can't shrink the labels of Undo and Restart beside it
        names = [name for name in row if name in rects and labels.get(name) and name != 'account']
        size = min([labelFitSize(labels[name], buttonTextWidth(rects[name], name in DROPDOWNS)) for name in names]
                   or [uikit.LAYOUT.labelSize])
        for name in row:
            sizes[name] = size
        if 'account' in row and 'account' in rects and labels.get('account'):
            sizes['account'] = min(size, labelFitSize(labels['account'], buttonTextWidth(rects['account'])))
    return sizes


def dropdownLabels(name):
    if name == 'mode':
        return MODE_OPTIONS
    if name == 'level':
        return LEVEL_OPTIONS
    if name == 'side':
        return SIDE_OPTIONS
    return [label for label, _ in CLOCK_OPTIONS]


# dropdown options open upwards from the dropdown button; a list of more than DROPDOWN_ONE_COLUMN options (the clocks)
# is in two columns, so it doesn't cover the whole panel: the first half down the left, the rest down the right
DROPDOWN_ONE_COLUMN = 8


def dropdownOptionRects(rect, count):
    height = uikit.LAYOUT.rowHeight
    if count <= DROPDOWN_ONE_COLUMN:
        return [p.Rect(rect.x, rect.y - (count - i) * height, rect.width, height) for i in range(count)]
    rows = (count + 1) // 2
    half = rect.width // 2
    return [p.Rect(rect.x + (i // rows) * half, rect.y - (rows - i % rows) * height,
                   half if i < rows else rect.width - half, height) for i in range(count)]


# the menu (the three-line button at the bottom right): its items in order, top to bottom
LANGUAGE_MENU_LABEL = "Language / Ngôn ngữ"  # in both languages: whoever can't read the game's can read this
MENU_ITEMS = [('save', "Save game (PGN)"), ('load', "Load game (PGN)"), ('flip', "Flip board (F)"),
              ('language', LANGUAGE_MENU_LABEL), ('settings', "Settings"), ('help', "How to play (H)")]


# the menu's labels: on a phone or tablet without the keyboard shortcuts in brackets ("Flip board (F)")
def menuLabels(touch=False):
    labels = dict(MENU_ITEMS)
    if touch:
        labels = {name: re.sub(r" \([A-Z]\)$", "", label) for name, label in labels.items()}
    return labels


MENU_WIDTH = 250
MENU_GAP = 4  # between the items
MENU_PADDING = 6  # between the items and the menu's frame, and between the frame and its button


# a list that opens upwards from its button like a dropdown, its frame right-aligned with it (the menu's button is
# narrow), but never out past the controls' left edge: the rects of the items named in names, top to bottom
def popupItemRects(buttonRect, names):
    count, width, height = len(names), uikit.LAYOUT.menuWidth, uikit.LAYOUT.rowHeight
    x = max(buttonRect.right - MENU_PADDING - width, uikit.LAYOUT.controlsX + MENU_PADDING)
    bottom = buttonRect.y - 2 * MENU_PADDING
    return {name: p.Rect(x, bottom - (count - i) * height - (count - 1 - i) * MENU_GAP, width, height)
            for i, name in enumerate(names)}


# the frame drawn around such a list's items
def popupBoxRect(rects):
    rects = list(rects.values())
    return rects[0].unionall(rects[1:]).inflate(2 * MENU_PADDING, 2 * MENU_PADDING)


def menuItemRects(menuRect):
    return popupItemRects(menuRect, [name for name, _ in MENU_ITEMS])


def menuBoxRect(menuRect):
    return popupBoxRect(menuItemRects(menuRect))


# the quick chat's messages open from the Chat button the same way, keyed by their index in QUICK_CHAT
def chatItemRects(chatRect):
    return popupItemRects(chatRect, list(range(len(QUICK_CHAT))))


# Accept / Decline prompt for undo requests and draw offers, drawn over the move log (in portrait just under the
# status slot, over the first moves, so a message shown meanwhile doesn't cover its question)
def promptRects():
    layout = uikit.LAYOUT
    top = (layout.board.bottom + layout.stripHeight + scaled(6) + layout.statusHeight + scaled(6)
           if layout.kind == 'portrait' else 150)
    panel = p.Rect(layout.controlsX, top, layout.controlsWidth, scaled(100))
    accept = p.Rect(panel.x + scaled(10), panel.y + scaled(48), panel.width // 2 - scaled(15), layout.rowHeight)
    decline = p.Rect(panel.centerx + scaled(5), panel.y + scaled(48), panel.width // 2 - scaled(15), layout.rowHeight)
    return panel, accept, decline


# the clock's box in a player strip
def stripClockRect(strip):
    return p.Rect(strip.right - scaled(12) - scaled(96), strip.y + scaled(8), scaled(96), scaled(36))


# text drawn at most maxWidth wide: translated first, then cut and ended in "..." when it's wider
def ellipsized(text, maxWidth, size, color, bold=True):
    text = i18n.tr(text)
    surface = get_text_surface(text, size, color, bold)
    if surface.get_width() <= maxWidth:
        return surface
    while text and get_text_surface(text.rstrip() + "...", size, color, bold).get_width() > maxWidth:
        text = text[:-1]
    return get_text_surface(text.rstrip() + "...", size, color, bold)


# name, captured pieces, material lead and clock of one player, and an optional note after the name
# y: the strip's top (panelAreas); it spans the panel's width, and its insides grow with the layout's scale
# toMove: this player moves next (a game in progress): an accent bar at the strip's edge and a ring round the
# marker say so, with the clock off too
# returns the strip's free span (left, right): from the end of the name (and note) to the clock or the strip's end
def drawPlayerStrip(screen, y, color, name, captured, advantage, clockMs, clockActive, note=None, toMove=False):
    rect = p.Rect(uikit.LAYOUT.panel.x, y, uikit.LAYOUT.panel.width, uikit.LAYOUT.stripHeight)
    p.draw.rect(screen, p.Color(UI['strip']), rect)
    p.draw.line(screen, p.Color(UI['stripLine']), (rect.x, rect.bottom - 1), (rect.right, rect.bottom - 1))

    # side marker and name
    marker, nameY = (rect.x + scaled(18), rect.y + scaled(15)), rect.y + scaled(15)
    if toMove:
        p.draw.rect(screen, p.Color(UI['accent']), p.Rect(rect.x, rect.y, scaled(TURN_BAR_WIDTH), rect.height - 1))
        p.draw.circle(screen, p.Color(UI['accent']), marker, scaled(7) + scaled(3))
    p.draw.circle(screen, p.Color('white' if color == 'w' else 'black'), marker, scaled(7))
    p.draw.circle(screen, p.Color(UI['text']), marker, scaled(7), 1)
    # the name and note stop short of the clock: cut with "..." (the note keeps its room unless the name would get
    # less than half the space)
    room = (stripClockRect(rect).x if clockMs is not None else rect.right - scaled(10)) - scaled(8) - (rect.x + scaled(32))
    nameWidth = get_text_surface(name, scaled(18), UI['text'], True).get_width()
    noteWidth = scaled(8) + get_text_surface(note, scaled(17), UI['textDim'], False).get_width() if note else 0
    nameRoom = room if nameWidth + noteWidth <= room else max(room - noteWidth, room // 2)
    nameObj = ellipsized(name, nameRoom, scaled(18), UI['text'], True)
    screen.blit(nameObj, (rect.x + scaled(32), nameY - nameObj.get_height() / 2))
    nameEnd = rect.x + scaled(32) + nameObj.get_width()
    if note and room - nameObj.get_width() - scaled(8) > scaled(20):  # e.g. "thinking..." while the computer searches
        noteObj = ellipsized(note, room - nameObj.get_width() - scaled(8), scaled(17), UI['textDim'], False)
        screen.blit(noteObj, (nameEnd + scaled(8), nameY - noteObj.get_height() / 2))
        nameEnd += scaled(8) + noteObj.get_width()

    # captured pieces, grouped by type, then the material lead
    x = rect.x + scaled(10)
    size = scaled(SMALL_PIECE_SIZE)
    previous = None
    for piece in captured:
        if previous is not None:
            x += scaled(10) if piece == previous else scaled(18)
        screen.blit(capturedIcon(piece, size), (x - 1, rect.y + scaled(26)))
        previous = piece
    if advantage > 0:
        leadObj = get_text_surface("+" + str(advantage), scaled(16), UI['textDim'], True)
        screen.blit(leadObj, (x + (size + scaled(4) if captured else 0),
                              rect.y + scaled(26) + scaled(12) - leadObj.get_height() / 2))

    if clockMs is not None:
        clockRect = stripClockRect(rect)
        clockBg = UI['clockActive'] if clockActive else UI['clockIdle']
        p.draw.rect(screen, p.Color(clockBg), clockRect, border_radius=6)
        if clockActive and clockMs < 20000:
            textColor = p.Color(UI['clockLow'])
            if clockMs < 10000:
                # pulse urgency outline on critical time (<10s and <5s)
                cycle = (clockMs % 1000) / 1000.0
                if cycle < 0.5:
                    p.draw.rect(screen, p.Color(UI['clockLow']), clockRect, width=scaled(2), border_radius=6)
        else:
            textColor = p.Color(UI['clockText'] if clockActive else UI['clockTextIdle'])
        textObj = get_font(scaled(24), True).render(formatClock(clockMs), True, textColor)
        screen.blit(textObj, (clockRect.centerx - textObj.get_width() / 2, clockRect.centery - textObj.get_height() / 2))
        return nameEnd, clockRect.x
    return nameEnd, rect.right - scaled(10)


# a captured piece's icon for the player strips, 2 px larger than the piece (size: SMALL_IMAGES' size, larger in
# portrait): Black's pieces get a thin halo in UI['capturedHalo'], or they would vanish into the dark theme's strip
# (White's have their own dark outline)
def capturedIcon(piece, size=SMALL_PIECE_SIZE):
    halo = UI['capturedHalo']
    key = (piece, halo, size)
    if key not in CAPTURED_ICONS:
        icon = SMALL_IMAGES[piece]
        if size != SMALL_PIECE_SIZE:
            icon = p.transform.smoothscale(IMAGES[piece], (size, size))
        surface = p.Surface((size + 2, size + 2), p.SRCALPHA)
        if piece[0] == 'b':
            shape = p.mask.from_surface(icon, 100).to_surface(setcolor=halo, unsetcolor=(0, 0, 0, 0))
            for dx, dy in ((-1, -1), (0, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (0, 1), (1, 1)):
                surface.blit(shape, (1 + dx, 1 + dy))
        surface.blit(icon, (1, 1))
        CAPTURED_ICONS[key] = surface
    return CAPTURED_ICONS[key]


def formatClock(ms):
    ms = max(0, ms)
    if ms < 10000:
        return "%.1f" % (ms / 1000)  # tenths in the last ten seconds
    seconds = (ms + 999) // 1000
    return "%d:%02d" % (seconds // 60, seconds % 60)


# pieces each side has taken, most valuable first
def capturedPieces(gs):
    taken = {'w': [], 'b': []}
    for move in gs.moveLog:
        if move.pieceCaptured != '--':
            taken[move.pieceMoved[0]].append(move.pieceCaptured)
    for color in taken:
        taken[color].sort(key=lambda piece: -PIECE_VALUES[piece[1]])
    return taken


# white material minus black material (promotions count as the new piece)
def materialBalance(board):
    balance = 0
    for row in board:
        for square in row:
            if square != '--':
                balance += PIECE_VALUES[square[1]] if square[0] == 'w' else -PIECE_VALUES[square[1]]
    return balance


MOVE_ROW_HEIGHT = 26
MOVE_LIST_PADDING = 6  # above the first row
MOVE_NUMBER_RIGHT = PANEL_X + 48  # the move numbers are right-aligned to this x
MOVE_COLUMNS = (PANEL_X + 56, PANEL_X + 186)  # left edges of the White and Black cells
MOVE_CELL_WIDTH = 122
MOVE_TEXT_SIZE = 19
SCROLLBAR_X = PANEL_X + MOVE_LOG_PANEL_WIDTH - 14
SCROLLBAR_WIDTH = 6
SCROLLBAR_HIT = 18  # px wide strip around the bar that takes its clicks (the bar itself is thin)
SCROLLBAR_MIN_THUMB = 24


# what the move list shows between top and bottom for a game of plies moves, scrolled back scroll rows from the
# newest; follow: a ply to keep in view (the shown move), scrolling as little as needed
# returns {'scroll' (clamped), 'first' (first row shown), 'visible' (rows that fit), 'rows', 'area',
# 'cells': [(rect, ply)], 'numbers': [(move number, y)], 'track' and 'thumb' (rects, None when everything fits)}
def moveListLayout(plies, top, bottom, scroll=0, follow=None, blackFirst=False):
    layout = uikit.LAYOUT  # the sizes and columns (MOVE_ROW_HEIGHT, MOVE_COLUMNS... in landscape)
    rowHeight = layout.moveRow
    # blackFirst: the game started with Black to move (a puzzle), so its first move goes in row 1's Black column
    offset = 1 if blackFirst else 0
    rows = (plies + offset + 1) // 2
    visible = max(1, (bottom - top - layout.movePadding) // rowHeight)
    if follow is not None and rows:
        row = min((max(follow, 0) + offset) // 2, rows - 1)
        first = max(0, rows - visible - scroll)
        if row < first:
            scroll = rows - visible - row
        elif row >= first + visible:
            scroll = rows - 1 - row
    scroll = min(max(scroll, 0), max(0, rows - visible))
    first = max(0, rows - visible - scroll)
    y0 = top + layout.movePadding
    cells, numbers = [], []
    for row in range(first, min(rows, first + visible)):
        y = y0 + (row - first) * rowHeight
        numbers.append((row + 1, y))
        for side in (0, 1):
            ply = 2 * row + side - offset
            if 0 <= ply < plies:
                cells.append((p.Rect(layout.moveColumns[side], y, layout.moveCell, rowHeight - 2), ply))
    track, thumb = scrollbarRects(layout.scrollbarX, y0, visible * rowHeight - 2, rows, visible, first)
    return {'scroll': scroll, 'first': first, 'visible': visible, 'rows': rows, 'cells': cells, 'numbers': numbers,
            'area': p.Rect(layout.panel.x, top, layout.panel.width, bottom - top), 'track': track, 'thumb': thumb,
            'blackFirst': blackFirst}


# whether a game started with Black to move (a puzzle's position), which shifts its move numbers by half a move
def startsWithBlack(gs):
    return bool(gs.startFen) and gs.startFen.split()[1:2] == ['b']


# the move at index i of a move log as (number, dots, side): "12." is (12, "", 'w') and "12..." is (12, "..", 'b')
def moveNumber(i, blackFirst=False):
    slot = i + (1 if blackFirst else 0)
    return slot // 2 + 1, ("" if slot % 2 == 0 else ".."), ('w' if slot % 2 == 0 else 'b')


# the ply of the move drawn at pos, or None
def moveListPly(layout, pos):
    for rect, ply in layout['cells']:
        if rect.collidepoint(pos):
            return ply
    return None


# which part of the scrollbar is at pos: 'thumb', 'before' / 'after' it on the track, or None (also with no bar)
def scrollbarPart(layout, pos):
    track = layout['track']
    if track is None or abs(pos[0] - track.centerx) > SCROLLBAR_HIT // 2 or not track.top <= pos[1] < track.bottom:
        return None
    thumb = layout['thumb']
    if pos[1] < thumb.top:
        return 'before'
    return 'after' if pos[1] >= thumb.bottom else 'thumb'


# the scroll that puts the thumb's top at thumbTop (dragging the thumb)
def scrollForThumb(layout, thumbTop):
    if layout['track'] is None:
        return 0
    return layout['rows'] - layout['visible'] - firstRowForThumb(layout, thumbTop)


# a click on the track pages: before the thumb a page of older moves, after it a page of newer ones
def scrollForPage(layout, part):
    return layout['scroll'] + (layout['visible'] if part == 'before' else -layout['visible'])


# dragging the list itself moves it with the pointer: down shows older moves (touch style); startScroll: at the press
def scrollForListDrag(startScroll, dy):
    return startScroll + round(dy / uikit.LAYOUT.moveRow)


# the two lines of the puzzle's panel row: what to do (or how it went, with the rating's change), and the ratings (or
# what the puzzle was about, and the streak: parts, each translated by itself)
def puzzleInfoLines(state, progress):
    data = state['data']
    change = state.get('change')
    if state.get('revealed'):
        return ("The solution. Rating %+d" % change if change else "The solution"), data.themeLabels
    if state['done']:
        if state['failed']:
            first = "Solved after a mistake"
        elif state['hinted']:
            first = "Solved with a hint"
        else:
            first = "Solved! Rating %+d" % change if change else "Solved!"
        return first, data.themeLabels + ["Streak %d" % progress['streak']]
    # after a wrong move the line keeps saying so (the status message fades), until the puzzle is solved
    return ("Not that one. Try again" if state['failed']
            else "Find the best move for " + ("White" if data.color == 'w' else "Black"),
            ["Puzzle %d  ·  You %d" % (data.rating, progress['rating'])])


# the same for one of the player's mistakes (mode Your mistakes): what to do and the move played in the game, then how
# it went and the best move; left: the mistakes still to come
def mistakeInfoLines(state, left):
    data = state['data']
    more = ["%d more" % left] if left else []
    if state.get('revealed'):
        return "The solution", ["Best: %s" % state['bestSan']] + more
    if state['done']:
        if state['failed']:
            first = "Solved after a mistake"
        elif state['hinted']:
            first = "Solved with a hint"
        else:
            first = "Good move!" if state.get('alternative') else "Solved!"
        return first, ["Best: %s" % state['bestSan']] + more
    return ("Not that one. Try again" if state['failed']
            else "Find a better move for " + ("White" if data.color == 'w' else "Black"),
            ["You played %s" % state['playedSan']] + more)


# the panel row in mode Your mistakes while none is on the board (state: main's mistakeSet), as two lines like those
def mistakesStatusLines(state):
    if state is None or state['loading']:
        return "Loading your mistakes...", []
    if state['error']:
        return "Couldn't load your mistakes", []
    if state['source'] == 'game':  # signed out: nothing follows Practice's
        return "That's all of this game's mistakes", []
    locked = ["%d more with Premium" % state['locked']] if state['locked'] else []
    return ("Done for now" if state['seen'] or state['nextDue'] else "No mistakes to practise"), locked


# what the empty move list says in mode Your mistakes, as (heading, text) like emptyListNote: how mistakes get here,
# when they come back, and what Premium adds (now: the time, for the tests)
def mistakesNote(state, signedIn, now=None):
    if state is not None and state['error']:
        return "Your mistakes", state['error']
    if state is None or state['loading']:
        return "Your mistakes", "Looking for the mistakes to practise..."
    if not signedIn:
        return ("Your mistakes", "After a game press Analyze game, then Practice: your mistakes become puzzles. Sign "
                "in to keep them for later.")
    if state['premium']:
        seconds = mistakes.secondsUntil(state['nextDue'], now) if state['nextDue'] else None
        if seconds is not None:
            return "Done for now", dueText(seconds)
        if state['seen']:
            return "Done for now", "Mistakes you missed come back in a few minutes, those you solved in a few days."
        return ("Your mistakes", "Analyze your games: their mistakes (? and ??) come back here as puzzles until "
                "you solve each twice.")
    if state['seen']:
        return ("Done for now", "Restart goes through your last game's mistakes again. Premium brings back those "
                "of all your games until you solve each twice.")
    return ("Your mistakes", "Analyze a game: its mistakes (? and ??) come back here as puzzles. Premium brings back "
            "those of all your games until you solve each twice.")


# when the next mistake is due, as a sentence: in minutes, hours up to two days, then days (rounded up)
def dueText(seconds):
    minutes = max(1, math.ceil(seconds / 60))
    if minutes == 1:
        return "The next mistake comes back in a minute."
    if minutes < 60:
        return "The next mistake comes back in %d minutes." % minutes
    hours = math.ceil(minutes / 60)
    if hours == 1:
        return "The next mistake comes back in an hour."
    if hours < 48:
        return "The next mistake comes back in %d hours." % hours
    return "The next mistake comes back in %d days." % math.ceil(hours / 24)


# Practice's label: how many of the player's mistakes the analysis found
def practiceLabel(count):
    return "Practice (%d)" % count if count else "Practice"


def drawPuzzleInfo(screen, rect, lines):
    first = uikit.get_fitting_text(lines[0], rect.width, scaled(20), UI['text'], True)
    screen.blit(first, (rect.centerx - first.get_width() / 2, rect.y))
    second = uikit.get_fitting_text(" · ".join(i18n.tr(part) for part in lines[1]), rect.width, scaled(16),
                              UI['textDim'], False)
    screen.blit(second, (rect.centerx - second.get_width() / 2, rect.y + scaled(24)))


# what the move list says before the first move, as (heading, text): how to move, and what to do online
# touch: a phone or tablet (tap, and no keyboard for the How to play key); computerFirst: against the computer, the
# player has Black, so the computer is thinking about the first move
def emptyListNote(modeIndex, connected, guest=False, touch=False, color=None, opponentHere=False,
                  computerFirst=False):
    moving = "Drag a piece, or %s it and then a square." % ("tap" if touch else "click")
    if modeIndex == 2 and not connected:
        return ("Play online",
                "Host a game to get a room code, or type the code your friend sent and press Join.")
    if modeIndex == 2:
        # color: ours (a rematch swaps it); the host's default is White and the guest's Black
        color = color or ('b' if guest else 'w')
        side = "You play White" if color == 'w' else "You play Black"
        if guest or opponentHere:  # the opponent is here: say what to do
            return (side, ("You move first. " if color == 'w' else "White moves first. ") + moving)
        return ("Waiting for your friend", side + ". Send the link or the room code, then " + moving[0].lower()
                + moving[1:])
    if modeIndex == 1:
        return ("White moves first", moving)
    if modeIndex == 0 and computerFirst:
        return ("White moves first", "The computer plays White and is thinking. "
                + ("The menu has How to play." if touch else "Press H for How to play."))
    return ("Your move", moving + " " + ("The menu has How to play." if touch else "Press H for How to play."))


# draws that note centered in the empty move list's area (list: its top and bottom y); it leaves out what doesn't fit
def drawEmptyListNote(screen, list, note):
    panel = uikit.LAYOUT.panel
    heading, text = note
    width = panel.width - 2 * scaled(34)
    headObj = get_text_surface(heading, scaled(21), UI['text'], True)
    font = get_font(scaled(17), False)
    lines = wrapText(text, font, width)
    height = headObj.get_height() + scaled(8) + len(lines) * font.get_linesize()
    y = list[0] + scaled(18)
    if y + height > list[1]:
        return
    screen.blit(headObj, (panel.centerx - headObj.get_width() / 2, y))
    y += headObj.get_height() + scaled(8)
    for line in lines:
        lineObj = font.render(line, True, p.Color(UI['textDim']))
        screen.blit(lineObj, (panel.centerx - lineObj.get_width() / 2, y))
        y += font.get_linesize()


# the list's rows: numbers, moves (marks from the analysis after them) and the scrollbar
# currentPly: the move to highlight (the shown position); marks: ply -> (mark, loss); thumbHeld: the thumb is dragged
def drawMoveList(screen, layout, moveLog, currentPly=None, marks=None, thumbHeld=False, figurines=None):
    marks = marks or {}
    textSize = uikit.LAYOUT.moveText
    numberFont = get_font(textSize, False)
    for number, y in layout['numbers']:
        numberObj = get_text_surface("%d." % number, textSize, UI['textDim'], False)
        screen.blit(numberObj, (uikit.LAYOUT.moveNumberRight - numberObj.get_width(),
                                y + (uikit.LAYOUT.moveRow - 2 - numberFont.get_height()) // 2))
    for rect, ply in layout['cells']:
        if ply == currentPly:
            p.draw.rect(screen, p.Color(UI['logHighlight']), rect, border_radius=4)
        move = moveLog[ply]
        textObj = sanSurface(move.san or str(move), moveNumber(ply, layout.get('blackFirst'))[2], textSize, UI['text'],
                             figurines=figurines)
        x, y = rect.x + 6, rect.centery - textObj.get_height() // 2
        screen.blit(textObj, (x, y))
        if ply in marks:
            mark = marks[ply][0]
            markObj = get_text_surface(mark, textSize - 2, UI[MARK_KINDS[mark]], True)
            screen.blit(markObj, (x + textObj.get_width() + 2, rect.centery - markObj.get_height() // 2))
    drawScrollbar(screen, layout, thumbHeld)


FIGURINE_CACHE = {}  # (san, color, size, text color, bold, piece set) -> surface


# a move's text split into ('text', str) and ('piece', letter) parts: the leading piece letter and a promotion's
def sanParts(san):
    parts = []
    for i, ch in enumerate(san):
        if ch in "KQRBN" and (i == 0 or san[i - 1] == '='):
            parts.append(('piece', ch))
        elif parts and parts[-1][0] == 'text':
            parts[-1] = ('text', parts[-1][1] + ch)
        else:
            parts.append(('text', ch))
    return parts


# a piece for figurine notation, about as big as a capital letter of the text and trimmed to its width (plus a
# pixel of space); a piece in the text's own shade (a black piece on the dark theme, a white one on the light theme)
# gets a soft outline in the text color so it stands out from the panel
def figurineIcon(folder, piece, size, textColor):
    iconSize = size + 5  # the piece images have a margin; at this size a piece reads like a capital letter
    icon = p.transform.smoothscale(settingswindow.previewImage(folder, piece), (iconSize, iconSize))
    bounds = icon.get_bounding_rect()
    trimmed = p.Surface((bounds.width + 4, iconSize), p.SRCALPHA)
    trimmed.blit(icon, (1, 0), p.Rect(bounds.x, 0, bounds.width, iconSize))
    lightText = sum(textColor[:3]) > 3 * 128
    if (piece[0] == 'b') == lightText:
        outline = p.mask.from_surface(trimmed).to_surface(setcolor=tuple(textColor[:3]) + (110,),
                                                           unsetcolor=(0, 0, 0, 0))
        result = p.Surface(trimmed.get_size(), p.SRCALPHA)
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            result.blit(outline, (dx, dy))
        result.blit(trimmed, (0, 0))
        trimmed = result
    return trimmed


# the text of a move: with the Notation switch on figurines (figurines None reads it), letters otherwise
# color: the mover ('w' or 'b'), whose pieces the icons show
def sanSurface(san, color, size, textColor, bold=False, figurines=None):
    if figurines is None:
        figurines = settingswindow.settingValue('figurines')
    if not figurines or not any(kind == 'piece' for kind, _ in sanParts(san)):
        return get_text_surface(san, size, textColor, bold)
    pieceSet = settingswindow.settingValue('pieces')
    key = (san, color, size, tuple(textColor), bold, pieceSet)
    if key not in FIGURINE_CACHE:
        height = get_font(size, bold).get_height()
        parts = []
        for kind, value in sanParts(san):
            if kind == 'piece':
                parts.append(figurineIcon(PIECE_SETS[pieceSet], color + value, size, textColor))
            else:
                parts.append(get_text_surface(value, size, textColor, bold))
        surface = p.Surface((sum(part.get_width() for part in parts), max([height] + [part.get_height() for part in parts])),
                            p.SRCALPHA)
        x = 0
        for part in parts:
            surface.blit(part, (x, (surface.get_height() - part.get_height()) // 2))
            x += part.get_width()
        FIGURINE_CACHE[key] = surface
    return FIGURINE_CACHE[key]


GRAPH_HEIGHT = 2 * ROW_HEIGHT + ROW_GAP  # takes the place of the Analyze game row, two rows high
GRAPH_PADDING = 4  # between the frame and the chart
GRAPH_TICKS = (1, 3)  # pawns: dotted lines above and below the middle line
GRAPH_LABELS = ((3, "+3"), (0, "0"), (-3, "−3"))  # the scale shown at the graph's left edge
GRAPH_LABEL_SIZE = 15  # sans


def graphChart(rect):
    return rect.inflate(-2 * GRAPH_PADDING, -2 * GRAPH_PADDING)


# the frame of the evaluation graph, the review info and the coach's card
def drawInfoBox(screen, rect):
    p.draw.rect(screen, p.Color(UI['infoBox']), rect, border_radius=BUTTON_RADIUS)
    p.draw.rect(screen, p.Color(UI['infoBoxBorder']), rect, 1, border_radius=BUTTON_RADIUS)


# x of a ply (0 = the start position, plies = the final one) on the graph
def graphX(rect, ply, plies):
    chart = graphChart(rect)
    return chart.x + round((chart.width - 1) * ply / max(1, plies))


# y of an evaluation (pawns, White's view), capped at EVAL_CAP; the square root lets small advantages show
def graphY(rect, score):
    chart = graphChart(rect)
    share = capEval(score) / EVAL_CAP
    share = math.copysign(math.sqrt(abs(share)), share)
    return round(chart.y + (chart.height - 1) * (1 - share) / 2)


# the ply nearest to x on the graph (clicking or dragging on it)
def graphPly(rect, plies, x):
    chart = graphChart(rect)
    return max(0, min(plies, round((x - chart.x) / max(1, chart.width - 1) * plies)))


# evals: the analysis's evaluations so far (one per ply from the start); plies: the moves of the game;
# marks: ply -> (mark, loss) (a mark's dot sits on the position after its move); shownPly: the position on the board
def drawEvalGraph(screen, rect, evals, plies, marks, shownPly, done=True):
    drawInfoBox(screen, rect)
    chart = graphChart(rect)
    middle = graphY(rect, 0)
    if evals:
        # Black's share is the background of the analysed part; White's is the area up to the line
        right = graphX(rect, len(evals) - 1, plies)
        p.draw.rect(screen, p.Color(UI['graphBlack']), p.Rect(chart.x, chart.y, right - chart.x + 1, chart.height),
                    border_radius=3)
        points = [(graphX(rect, ply, plies), graphY(rect, score)) for ply, score in enumerate(evals)]
        if len(points) > 1:
            p.draw.polygon(screen, p.Color(UI['graphWhite']),
                           [(chart.x, chart.bottom - 1)] + points + [(right, chart.bottom - 1)])
            p.draw.lines(screen, p.Color(UI['graphEdge']), False, points, 1)
    for pawns in GRAPH_TICKS:  # a dotted line at +-1 and +-3 pawns, under the labels and the middle line
        for sign in (1, -1):
            y = graphY(rect, sign * pawns)
            for dotX in range(chart.x, chart.right - 1, 6):
                screen.set_at((dotX, y), p.Color(UI['graphMiddle']))
    p.draw.line(screen, p.Color(UI['graphMiddle']), (chart.x, middle), (chart.right - 1, middle), 1)
    for pawns, text in GRAPH_LABELS:  # the scale: pawns, White above the line
        label = get_text_surface(text, scaled(GRAPH_LABEL_SIZE), UI['text'], True, sans=True)
        pill = p.Rect(0, 0, label.get_width() + 8, label.get_height())
        pill.midleft = (chart.x + 2, graphY(rect, pawns))
        pill.clamp_ip(chart)
        layer = p.Surface(pill.size, p.SRCALPHA)
        p.draw.rect(layer, UI['infoBox'] + (190,), layer.get_rect(), border_radius=4)
        screen.blit(layer, pill.topleft)
        screen.blit(label, (pill.x + 4, pill.y))
    x = graphX(rect, shownPly, plies)
    p.draw.line(screen, p.Color(UI['accent']), (x, chart.y), (x, chart.bottom - 1), 2)
    for ply, (mark, _) in marks.items():
        if ply + 1 < len(evals):
            center = (graphX(rect, ply + 1, plies), graphY(rect, evals[ply + 1]))
            p.draw.circle(screen, p.Color(UI['infoBox']), center, 5)
            p.draw.circle(screen, p.Color(UI[MARK_KINDS[mark]]), center, 4)
    if not done:  # the graph fills in as the positions are searched
        textObj = get_text_surface("Analyzing... %d/%d" % (len(evals), plies + 1), scaled(17), UI['textDim'], False)
        box = p.Rect(0, 0, textObj.get_width() + 12, textObj.get_height() + 2)
        box.topright = (chart.right - 2, chart.y + 2)
        p.draw.rect(screen, p.Color(UI['infoBox']), box, border_radius=4)
        screen.blit(textObj, (box.x + 6, box.y + 1))


# what the analysis found, by player: "White: 1 blunder, 2 mistakes · Black: 1 inaccuracy" or "No mistakes found"
# compact: a shorter form for when the words don't fit ("White 1??, 2? · Black 1?!")
def analysisSummary(marks, compact=False):
    if not marks:
        return "No mistakes found"
    words = (("??", "blunder", "blunders"), ("?", "mistake", "mistakes"), ("?!", "inaccuracy", "inaccuracies"))
    tr = i18n.tr
    parts = []
    for color, name in ((0, tr("White")), (1, tr("Black"))):
        counts = {mark: 0 for mark in MARK_KINDS}
        for ply, (mark, _) in marks.items():
            if ply % 2 == color:
                counts[mark] += 1
        if compact:
            found = ["%d%s" % (counts[mark], mark) for mark, _, _ in words if counts[mark]]
            parts.append("%s %s" % (name, ", ".join(found) if found else tr("none")))
        else:
            found = ["%d %s" % (counts[mark], tr(one if counts[mark] == 1 else many))
                     for mark, one, many in words if counts[mark]]
            parts.append("%s: %s" % (name, ", ".join(found) if found else tr("no mistakes")))
    return " · ".join(parts)


# the shown position, its evaluation and what the analysis says about the move that led to it
# result: the game's result text, shown at the final position (the result card may be hidden)
def drawReviewInfo(screen, rect, moveLog, ply, analysis, marks, isCheckmate, result=None, figurines=None,
                   blackFirst=False):
    drawInfoBox(screen, rect)
    evals = analysis['evals'] if analysis else []
    after = "   Checkmate" if isCheckmate else "   Eval " + formatEval(evals[ply]) if ply < len(evals) else ""
    # the first line: "After 12. Nf3   Eval +0.3", the move in figurines when they're on; it shrinks to fit
    width, inset = rect.width - scaled(16), scaled(8)
    for size in range(scaled(17), scaled(11), -1):
        if ply == 0:
            parts = [get_text_surface("Start position" + after, size, UI['text'], True)]
        else:
            move = moveLog[ply - 1]
            number, dots, side = moveNumber(ply - 1, blackFirst)
            parts = [get_text_surface("After %d.%s " % (number, dots), size, UI['text'], True),
                     sanSurface(move.san or str(move), side, size, UI['text'], True, figurines)]
            if after:
                parts.append(get_text_surface(after, size, UI['text'], True))
        if sum(part.get_width() for part in parts) <= width:
            break
    x, lineHeight = rect.x + inset, max(part.get_height() for part in parts)
    for part in parts:
        screen.blit(part, (x, rect.y + scaled(5) + (lineHeight - part.get_height()) // 2))
        x += part.get_width()

    if analysis and analysis.get('explainTask') is not None and analysis['explainTask']['ply'] == ply:
        second = "Coach is thinking..."  # the answer about this move is on its way
    elif ply > 0 and ply - 1 in marks:
        mark, loss = marks[ply - 1]
        kind = {"??": "Blunder", "?": "Mistake", "?!": "Inaccuracy"}[mark]
        second = "%s: loses %.1f. Best was %s" % (kind, loss, analysis['bestSan'][ply - 1])
    elif analysis and not analysis['done']:
        second = "Analyzing the game..."
    elif analysis and analysis.get('coachTask') is not None and not analysis['coachTask'].done() and llm.enabled():
        second = "Coach is thinking..."  # in the info box, so it covers nothing (the status slot lies over it)
    elif analysis:
        second = analysisSummary(marks)
        if get_font(scaled(14), False).size(second)[0] > width:
            second = analysisSummary(marks, compact=True)
    else:
        second = result if result and ply == len(moveLog) else "Step through the moves with the arrow keys"
    screen.blit(uikit.get_fitting_text(second, width, scaled(17), UI['textDim'], False), (rect.x + inset, rect.y + scaled(29)))


COACH_MIN_TEXT = 24  # portrait: the coach card's smallest text in canvas pixels (about 12 CSS px on a phone)


# the smallest text size of the coach's card: in portrait still readable on a phone
def coachSmallestText():
    return max(scaled(11), COACH_MIN_TEXT) if uikit.LAYOUT.kind == 'portrait' else scaled(11)


# (font, lines, fits) of the coach card's text in rect: the largest size from scaled(16) down to smallest whose
# lines fit under the title
def coachTextFit(text, rect, smallest):
    inset = scaled(8)
    top = rect.y + scaled(5) + get_text_surface("Coach", scaled(17), UI['text'], True).get_height() + scaled(3)
    width = rect.width - 2 * inset
    for size in range(max(scaled(16), smallest), smallest - 1, -1):
        font = get_font(size, False)
        lines = wrapText(text, font, width)
        if len(lines) * font.get_linesize() <= rect.bottom - inset - top:
            return font, lines, True
    return font, lines, False


# where the coach's card goes: area (the move list's in landscape); in portrait from the bottom player strip down to
# area's bottom, growing up over the board (to growTop at most) until its text fits at a readable size
def coachCardRect(text, area, growTop=None):
    if growTop is None:
        return area
    rect = area.copy()
    while rect.y > growTop and not coachTextFit(text, rect, coachSmallestText())[2]:
        rect.y = max(growTop, rect.y - scaled(12))
        rect.height = area.bottom - rect.y
    return rect


# the coach's explanation in a box (title, text and "Close"); the text shrinks to fit and ends in "..." if it still
# doesn't
def drawCoachCard(screen, rect, text, note=None):
    drawInfoBox(screen, rect)
    inset = scaled(8)
    title = get_text_surface("Coach", scaled(17), UI['text'], True)
    screen.blit(title, (rect.x + inset, rect.y + scaled(5)))
    if note:  # the move the card is about, after the title
        noteText = get_text_surface(note, scaled(15), UI['textDim'], False)
        screen.blit(noteText, (rect.x + inset + title.get_width() + scaled(8), rect.y + scaled(7)))
    close = get_text_surface("Close", scaled(13), UI['textDim'], False)
    screen.blit(close, (rect.right - inset - close.get_width(), rect.y + scaled(7)))
    top = rect.y + scaled(5) + title.get_height() + scaled(3)
    font, lines, _ = coachTextFit(text, rect, coachSmallestText())
    room = max(1, (rect.bottom - inset - top) // font.get_linesize())
    if len(lines) > room:
        lines = lines[:room]
        lines[-1] = lines[-1].rstrip(" .,;") + "..."
    for i, line in enumerate(lines):
        screen.blit(font.render(line, True, p.Color(UI['text'])), (rect.x + inset, top + i * font.get_linesize()))


NEXT_PUZZLE_TOOLTIP = "Go on to the next puzzle"
TOOLTIP_DELAY_MS = 600  # the pointer rests on a control this long before its tooltip shows
TOOLTIP_SIZE = 22  # sans font
# what each panel control does; names as in panelRows()
TOOLTIPS = {
    'mode': "Play the computer, a friend here, or online",
    'level': "How strong the computer plays",
    'side': "Your color against the computer",
    'clock': "Time for each player: minutes + seconds per move",
    'hint': "Show a good move on the board",
    'skip': "Show the solution (it counts as a miss), then go on to the next puzzle",
    'room': "Type or paste the room code your friend sent",
    'host': "Create a room and play White",
    'join': "Join this room and play Black",
    'rejoin': "Go back to your last room",
    'invite': "Copy an invite link to send your friend",
    'chat': "Send your opponent a quick message",
    'save': "Save this game as a PGN file",
    'load': "Open a game from a PGN file",
    'help': "How to play (H)",
    'resign': "Give up this game",
    'draw': "Offer your opponent a draw",
    'analyze': "Let the computer mark the mistakes",
    'practice': "Turn your mistakes in this game into puzzles",
    'explain': "Ask the coach to explain the move on the board (E)",
    'graph': "White is ahead above the line. Click or drag to see a move",
    'first': "First move", 'prev': "Previous move (Left)", 'next': "Next move (Right)", 'last': "Last move",
    'undo': "Undo (Z)",
    'restart': "Restart (R)",
    'account': "Sign in to save games and get rated",
    'menu': "More: save, load, flip board, settings, help",
    'flip': "Turn the board around (F)",
    'language': "Switch between English and Tiếng Việt",
    'settings': "Board, pieces, theme and sound",
}


# the tooltip of an enabled panel control; online, Undo asks the opponent and Restart leaves the room
# solved: the puzzle is done, so its Skip button says Next puzzle (and costs nothing)
def tooltipText(name, connected=False, signedIn=False, puzzle=False, solved=False):
    if puzzle and solved and name == 'skip':
        return NEXT_PUZZLE_TOOLTIP
    if puzzle and name == 'restart':
        return "Try this puzzle again (R)"
    if puzzle and name == 'explain':
        return "Ask the coach why your move was a mistake (E)"
    if connected and name == 'undo':
        return "Ask your opponent to undo (Z)"
    if connected and name == 'restart':
        return "Leave the room"
    if signedIn and name == 'account':
        return "Your games, record and rating"
    return TOOLTIPS.get(name)


# the Hint button's label: the hints left today, but not for Premium (no limit) or after the game (none to take)
def hintLabel(left, unlimited, gameOver):
    return "Hint" if unlimited or gameOver else "Hint (%d left)" % left


# hints left today; a Premium account (account.isPremium, admins too) has no limit
def hintsLeft():
    return math.inf if account.isPremium else hints.remaining()


# why a panel control can't be clicked right now (None when it can, or no reason applies)
# shown as its tooltip, and in the status slot when it's clicked anyway (touch screens have no hover)
def disabledReason(name, gameOver=False, online=False, connected=False, humanTurn=True, hintsLeft=1,
                   hintBusy=False, prompt=False, analysis=None, moves=0, atStart=False, atEnd=False, roomCode="",
                   chatWait=False, coachBusy=False, alone=False):
    # alone: an online room whose opponent hasn't joined yet, so there is nobody to resign to, offer a draw or chat
    if name in ('resign', 'draw', 'chat') and alone and not gameOver:
        return "Your opponent hasn't joined yet"
    if name == 'hint':
        if gameOver:
            return "The game is over"
        if online and not connected:
            return "Join a room first"
        if hintsLeft <= 0:
            return "No hints left today"
        if hintBusy:
            return "Looking for a good move..."
        if not humanTurn:
            return "Wait for your turn"
    elif name in ('resign', 'draw'):
        if gameOver:
            return "The game is over"
        if online and not connected:
            return "Join a room first"
        if name == 'draw' and prompt:
            return "Answer the open question first"
    elif name == 'undo' and online:
        if not connected:
            return "No game yet"
        if moves == 0:
            return "Make a move first"
        if prompt:
            return "Answer the open question first"
    elif name == 'save' and moves == 0:
        return "Make a move first"
    elif name == 'load' and online:
        return "Leave online play first"
    elif name == 'join' and not roomCode:  # none, or only part of one
        return "Type the room's 6-digit code first"
    elif name == 'chat' and chatWait:
        return "Wait a moment"
    elif name == 'analyze':
        if moves == 0:
            return "Make a move first"
        return "The game is already analyzed" if analysis == 'done' else "The analysis is running"
    elif name == 'practice':
        return "The analysis is running" if analysis == 'running' else "No mistakes (? or ??) to practise"
    elif name == 'explain':
        if analysis != 'done':
            return "The analysis is running"
        if atStart:
            return "Pick a move first"
        if coachBusy:
            return "The coach is thinking..."
    elif name in ('first', 'prev') and atStart:
        return "This is the start of the game"
    elif name in ('next', 'last') and atEnd:
        return "This is the final position"
    return None


# buttons on the result card, by name; which ones show depends on the mode (see resultButtons in main)
RESULT_BUTTONS = {'new': "New game", 'switch': "Switch sides", 'rematch': "Rematch"}
RESULT_CARD_NOTE = "Click the board to see the final position"
RESULT_CARD_NOTE_TOUCH = "Tap the board to see the final position"  # phones and tablets (browser.touchScreen)


# (title, note, rects) of the result card: rects has the 'card' and one rect per button name
# (on the canvas, in the middle of the board; as large as the panel's buttons in portrait, for touch)
def resultCardLayout(text, buttons):
    titleObj = uikit.get_fitting_text(text, BOARD_WIDTH - 120, scaled(42), UI['cardText'])
    note = RESULT_CARD_NOTE_TOUCH if browser.touchScreen() else RESULT_CARD_NOTE
    noteObj = get_text_surface(note, scaled(19), UI['cardNote'], False)
    buttonWidth, gap, rowHeight = scaled(170), scaled(16), uikit.LAYOUT.rowHeight
    rowWidth = len(buttons) * buttonWidth + (len(buttons) - 1) * gap
    width = max(titleObj.get_width(), noteObj.get_width(), rowWidth) + scaled(60)
    height = scaled(18) + titleObj.get_height() + 4 + noteObj.get_height() + scaled(16) + rowHeight + scaled(22)
    card = p.Rect(0, 0, width, height)
    card.center = uikit.LAYOUT.board.center
    rects = {'card': card}
    x = card.centerx - rowWidth // 2
    for i, name in enumerate(buttons):
        rects[name] = p.Rect(x + i * (buttonWidth + gap), card.bottom - scaled(22) - rowHeight, buttonWidth, rowHeight)
    return titleObj, noteObj, rects


CHAT_TEXT_SIZE = 24  # sans (pygame's default font, which runs small)
CHAT_TAIL = 8  # how far the bubble's tail reaches toward the strip


# (bubble rect, tail triangle) of a chat message next to the player strip at stripY: below it for the strip at the
# top of the panel, above it for the one at the bottom; the tail points at the strip's color marker. It stays in
# the panel, over the move list, so it never covers the board or the controls.
# lift: px it rises above the lower strip, to clear the status slot while a message shows there
# span: portrait, where the strips lie above and below the board: the bubble goes inside the strip instead, in
# this free span after the name (drawPlayerStrip), its tail pointing back at the name (it never runs past the span)
def chatBubbleLayout(text, stripY, below, lift=0, span=None):
    width = min(get_font(scaled(CHAT_TEXT_SIZE), True, True).size(text)[0] + scaled(28), uikit.LAYOUT.controlsWidth)
    if span is not None:
        left, right = span[0] + CHAT_TAIL + scaled(6), span[1] - scaled(6)
        rect = p.Rect(left, 0, max(min(width, right - left), scaled(60)), scaled(36))
        rect.x = min(left, right - rect.width)  # after a very long name it covers the name's end, not the clock
        rect.centery = stripY + uikit.LAYOUT.stripHeight // 2
        tail = [(rect.x + 1, rect.centery - 6), (rect.x + 1, rect.centery + 6), (rect.x - CHAT_TAIL, rect.centery)]
        return rect, tail
    rect = p.Rect(uikit.LAYOUT.panel.x + scaled(10), 0, width, scaled(36))
    tipX = uikit.LAYOUT.panel.x + scaled(18)  # under or over the strip's color marker
    if below:
        rect.top = stripY + uikit.LAYOUT.stripHeight + CHAT_TAIL + 2
        tail = [(tipX - 4, rect.top + 1), (tipX + 10, rect.top + 1), (tipX, rect.top - CHAT_TAIL)]
    else:
        rect.bottom = stripY - CHAT_TAIL - 2 - lift
        tail = [(tipX - 4, rect.bottom - 2), (tipX + 10, rect.bottom - 2), (tipX, rect.bottom + CHAT_TAIL)]
    return rect, tail


# landscape: px the lower strip's bubble rises (chatBubbleLayout's lift) to clear what lies just above that strip
# (areas: panelAreas): the status message while one shows, and the review info after the game (the status slot is
# above the info then)
def chatBubbleLift(areas, statusShown, gameOver):
    stripY = areas['bottomStrip'].y
    if statusShown:
        return stripY - areas['status'].y
    return stripY - areas['info'].y if gameOver else 0


# age: ms since the message came; it fades out over the last CHAT_FADE_MS of CHAT_BUBBLE_MS
def drawChatBubble(screen, text, stripY, below, age=0, lift=0, span=None):
    rect, tail = chatBubbleLayout(text, stripY, below, lift, span)
    xs, ys = [x for x, _ in tail], [y for _, y in tail]
    area = rect.union(p.Rect(min(xs) - 2, min(ys) - 2, max(xs) - min(xs) + 4, max(ys) - min(ys) + 4))
    layer = p.Surface(area.size, p.SRCALPHA)
    local = rect.move(-area.x, -area.y)
    localTail = [(x - area.x, y - area.y) for x, y in tail]
    # the tail's border: the tail shifted 1 px toward its tip (left in a strip, else up or down)
    shift = (-1, 0) if span is not None else (0, -1 if below else 1)
    p.draw.polygon(layer, UI['bubbleBorder'], [(x + shift[0], y + shift[1]) for x, y in localTail])
    p.draw.rect(layer, UI['bubble'], local, border_radius=12)
    p.draw.rect(layer, UI['bubbleBorder'], local, 1, border_radius=12)
    p.draw.polygon(layer, UI['bubble'], localTail)
    textObj = uikit.get_fitting_text(text, rect.width - scaled(28), scaled(CHAT_TEXT_SIZE), UI['bubbleText'], sans=True)
    layer.blit(textObj, (local.x + scaled(14), local.centery - textObj.get_height() / 2 + 1))
    left = config.CHAT_BUBBLE_MS - age
    if left < CHAT_FADE_MS:
        layer.set_alpha(max(0, round(255 * left / CHAT_FADE_MS)))
    screen.blit(layer, area.topleft)
    return rect


# the open quick chat list over the panel, like the menu
def drawChatList(screen, chatRect, mouse_pos):
    rects = chatItemRects(chatRect)
    drawPopup(screen, rects, dict(enumerate(QUICK_CHAT)), {}, mouse_pos)


# the result on a dark card in the middle of the board, so it reads over any position, with buttons for what's next
def drawEndGameText(screen, text, buttons, mouse_pos):
    titleObj, noteObj, rects = resultCardLayout(text, buttons)
    card = rects['card']
    shade = p.Surface(card.size, p.SRCALPHA)
    p.draw.rect(shade, UI['cardBg'], shade.get_rect(), border_radius=14)
    screen.blit(shade, card.topleft)
    screen.blit(titleObj, (card.centerx - titleObj.get_width() / 2, card.y + scaled(18)))
    screen.blit(noteObj, (card.centerx - noteObj.get_width() / 2, card.y + scaled(18) + 4 + titleObj.get_height()))
    for name in buttons:
        uikit.drawButton(screen, rects[name], RESULT_BUTTONS[name], True, mouse_pos, size=uikit.LAYOUT.labelSize)


# what the Looking back banner says while the board shows the position after ply moves of moveLog
# touch: on a phone or tablet, which has no End key and taps rather than clicks
def lookBackText(moveLog, ply, touch=False, blackFirst=False):
    if ply == 0:
        shown = "the start position"
    else:
        number, dots, _ = moveNumber(ply - 1, blackFirst)
        shown = "after %d.%s %s" % (number, dots, moveLog[ply - 1].san or str(moveLog[ply - 1]))
    if touch:
        return "Looking back: %s  -  tap the board to return" % shown
    return "Looking back: %s  -  click here or press End to return" % shown


# a see-through bar across the top of the board, in the theme's colors, so the pieces under it still show
# (on the board's surface; LAYOUT.banner, which is LOOK_BACK_BANNER in landscape)
def drawLookBackBanner(screen, text):
    rect = uikit.LAYOUT.banner
    layer = p.Surface(rect.size, p.SRCALPHA)
    layer.fill(UI['bannerBg'])
    screen.blit(layer, rect.topleft)
    textObj = uikit.get_fitting_text(text, rect.width - 24, scaled(22), UI['bannerText'], True, sans=True)
    screen.blit(textObj, (rect.centerx - textObj.get_width() / 2, rect.centery - textObj.get_height() / 2))


# modules that use this one at import time: imported last, so this one is complete by then
import settingswindow  # noqa: E402

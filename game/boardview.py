"""Drawing the board: squares, highlights, pieces, arrows, rings, markers, the promotion popup and the move's
slide."""
import pygame as p
import asyncio
import math
import settings
import sys
from engine import Move
import uikit
from config import MAX_FPS
from uikit import (ARROW_COLOR, BOARD_COLORS, BOARD_HEIGHT, BOARD_WIDTH, CAPTURED_ICONS, COORD_SIZE, DARK_SQUARE_COLOR,
                   DIAGRAM_IMAGES, DIMENSION, DRAG_TARGET_COLOR, HELP_ICON_SIZE, HELP_IMAGES, IMAGES, KING_FLASH_COLOR,
                   KING_FLASH_MS, LAST_MOVE_ALPHA, LAST_MOVE_COLOR, MOVE_MARKERS, MOVE_MARKER_COLOR, PIECES,
                   PIECE_SETS, PREMOVE_ALPHA, PREMOVE_COLOR, REFUSED_EXPOSES_KING, REFUSED_IN_CHECK, SELECTED_ALPHA,
                   SMALL_IMAGES, SMALL_PIECE_SIZE, SQUARE_TINT, SQ_SIZE, get_text_surface, onBoard, scaled, setCursor,
                   toBoard)
from appwindow import pointerPos


ANIMATION_FPS = 60  # moving pieces slide at up to this frame rate
ANIMATION_BASE_MS = 90  # a move's slide takes this long plus ANIMATION_MS_PER_SQUARE per square
ANIMATION_MS_PER_SQUARE = 30
ANIMATION_SPEEDS = {'off': 0, 'fast': 0.5, 'normal': 1.0, 'slow': 1.7}  # Settings > Animation scales the slide's time


ARROW_LAYER = None  # see-through board-sized surface the arrows are drawn on, made on first use


# how long a move's slide takes (ms): longer moves a little longer, scaled by Settings > Animation (0 = no slide)
def animationDuration(move, speed=None):
    scale = ANIMATION_SPEEDS.get(speed or settings.get('animation'), 1.0)
    squares = max(abs(move.endRow - move.startRow), abs(move.endCol - move.startCol))
    return (ANIMATION_BASE_MS + ANIMATION_MS_PER_SQUARE * squares) * scale


# loads the pieces of a style from PIECE_SETS (the saved one when none is given)
def loadImages(pieceSet=None):
    folder = PIECE_SETS.get(pieceSet or settings.get('pieces'), PIECE_SETS["Modern"])
    for piece in PIECES:
        image_path = folder + "/" + piece + ".png"
        original_image = p.image.load(image_path)
        # p.transform.smoothscale is bit slower than p.transform.scale, using this to reduce pixelation and better visual quality for scaling images to larger sizes
        IMAGES[piece] = p.transform.smoothscale(
            original_image, (SQ_SIZE, SQ_SIZE))
        SMALL_IMAGES[piece] = p.transform.smoothscale(
            original_image, (SMALL_PIECE_SIZE, SMALL_PIECE_SIZE))
        HELP_IMAGES[piece] = p.transform.smoothscale(
            original_image, (HELP_ICON_SIZE, HELP_ICON_SIZE))
        DIAGRAM_IMAGES[piece] = p.transform.smoothscale(original_image, (helpwindow.HELP_DIAGRAM_SQ, helpwindow.HELP_DIAGRAM_SQ))
    CAPTURED_ICONS.clear()


# the four pieces in a column over the promotion square, with the board dimmed behind them; screen is the board's
# surface (main's boardSurface), so the pointer is taken to the board's coordinates
# color is the side promoting ('w' or 'b'), row and col the promotion square; flip as in drawGameState
# returns 'Q', 'R', 'B' or 'N', or None when the player clicks elsewhere or presses Esc (to pick another move)
async def pawnPromotionPopup(screen, color, row, col, flip=False):
    drawRow = (7 - row) if flip else row
    drawCol = (7 - col) if flip else col
    step = 1 if drawRow == 0 else -1  # the column runs from the promotion square toward the middle
    choices = ["Q", "R", "B", "N"]
    buttons = [p.Rect(drawCol * SQ_SIZE, (drawRow + i * step) * SQ_SIZE, SQ_SIZE, SQ_SIZE) for i in range(4)]

    background = screen.copy()  # the board as it was when the pawn was moved
    shade = p.Surface((BOARD_WIDTH, BOARD_HEIGHT))
    shade.set_alpha(120)
    shade.fill(p.Color(0, 0, 0))
    background.blit(shade, (0, 0))
    clock = p.time.Clock()

    while True:
        for e in p.event.get():
            if e.type == p.QUIT:
                p.quit()
                sys.exit()
            elif e.type == p.KEYDOWN and e.key == p.K_ESCAPE:
                return None
            elif e.type == p.MOUSEBUTTONDOWN and e.button in (1, 2, 3):
                mouse_pos = toBoard(pointerPos())
                for i, button in enumerate(buttons):
                    if button.collidepoint(mouse_pos):
                        return choices[i]
                return None

        screen.blit(background, (0, 0))
        mouse_pos = toBoard(pointerPos())
        setCursor('hand' if any(button.collidepoint(mouse_pos) for button in buttons) else 'arrow')
        for i, button in enumerate(buttons):
            hovered = button.collidepoint(mouse_pos)
            p.draw.rect(screen, p.Color(LAST_MOVE_COLOR) if hovered else p.Color("white"), button)
            p.draw.rect(screen, p.Color(DARK_SQUARE_COLOR), button, 2)
            screen.blit(IMAGES[color + choices[i]], button.topleft)

        p.display.flip()
        clock.tick(MAX_FPS)
        await asyncio.sleep(0) # Yield for browser UI


# arrows: (start square, end square) pairs drawn over the pieces, or (start, end, color) triples
# hidden: the square whose piece isn't drawn (it's being dragged); rings: (square, color) of the player's marks
# flash: (king's square, ms since the refused move) while the king's square pulses (drawKingFlash)
# premove: {'squares', 'moves'} during the opponent's turn: squares tinted in PREMOVE_COLOR (the premove, or the
# piece picked up for one) and the moves whose targets get the move hints
def drawGameState(screen, gs, validMoves, squareSelected, flip=False, arrows=(), hidden=None, rings=(), flash=None,
                  premove=None):
    drawSquare(screen, flip)  # draw square on board
    # last move played (unless switched off in Settings)
    if gs.moveLog and settings.get('lastMove'):
        lastMove = gs.moveLog[-1]
        tintSquare(screen, lastMove.startRow, lastMove.startCol, SQUARE_TINT, LAST_MOVE_ALPHA, flip)
        tintSquare(screen, lastMove.endRow, lastMove.endCol, SQUARE_TINT, LAST_MOVE_ALPHA, flip)
    highlightSquares(screen, gs, squareSelected, flip)
    for row, col in (premove['squares'] if premove else ()):
        tintSquare(screen, row, col, PREMOVE_COLOR, PREMOVE_ALPHA, flip)

    # Check/Checkmate effect: Highlight the king's square in red
    if gs.inCheck:
        row, col = gs.whiteKinglocation if gs.whiteToMove else gs.blackKinglocation
        if flip:
            row, col = 7 - row, 7 - col
        s = p.Surface((SQ_SIZE, SQ_SIZE))
        s.set_alpha(200 if gs.checkmate else 100)
        s.fill(p.Color("red"))
        screen.blit(s, (col * SQ_SIZE, row * SQ_SIZE))

    if flash is not None:  # under the king, so the piece stays clear
        drawKingFlash(screen, flash[0], flash[1], flip)
    drawPieces(screen, gs.board, flip, hidden)
    drawMoveMarkers(screen, gs, validMoves, squareSelected, flip)
    if premove and settings.get('moveMarkers'):
        drawMarkers(screen, gs.board, premove['moves'], flip)
    for square, color in rings:
        drawRing(screen, square, color, flip)
    for arrow in arrows:
        drawArrow(screen, arrow[0], arrow[1], flip, *arrow[2:])


# the board square (row, col) under a point on the screen (the canvas; the board lies at LAYOUT.board)
def boardSquare(pos, flip=False):
    x, y = toBoard(pos)
    row, col = min(7, max(0, y // SQ_SIZE)), min(7, max(0, x // SQ_SIZE))
    return (7 - row, 7 - col) if flip else (row, col)


# the color of a mark or arrow from the keys held: Shift red, Ctrl or Alt blue, otherwise green
def annotationColor(mods):
    if mods & p.KMOD_SHIFT:
        return 'red'
    if mods & (p.KMOD_CTRL | p.KMOD_ALT):
        return 'blue'
    return 'green'


# drawing the same mark or arrow again removes it; in another color it changes color
def toggleAnnotation(store, key, color):
    if store.get(key) == color:
        del store[key]
    else:
        store[key] = color


# why the side to move can't play start -> end although the piece moves that way: it would leave their king
# in check (REFUSED_IN_CHECK when it's in check already, else REFUSED_EXPOSES_KING). None when the move is legal,
# or when the piece can't go there anyway (pins and checks ignored), which is just a change of selection
def refusalReason(gs, start, end):
    saved = (gs.inCheck, gs.pins, gs.checks, gs.checkmate, gs.stalemate)
    try:
        legal = gs.getValidMoves()
        inCheck = gs.inCheck
        gs.pins, gs.checks = [], []  # the moves without pins and checks; the king's own are checked anyway
        possible = gs.getAllPossibleMoves()
    finally:
        gs.inCheck, gs.pins, gs.checks, gs.checkmate, gs.stalemate = saved

    def goes(move):
        return (move.startRow, move.startCol) == tuple(start) and (move.endRow, move.endCol) == tuple(end)
    if any(goes(move) for move in legal) or not any(goes(move) for move in possible):
        return None
    return REFUSED_IN_CHECK if inCheck else REFUSED_EXPOSES_KING


# a ring around a square, for the player's marks; see-through like the arrows
def drawRing(screen, square, color, flip=False):
    row, col = square
    if flip:
        row, col = 7 - row, 7 - col
    layer = p.Surface((SQ_SIZE, SQ_SIZE), p.SRCALPHA)
    p.draw.circle(layer, color, (SQ_SIZE // 2, SQ_SIZE // 2), SQ_SIZE // 2 - 3, max(4, SQ_SIZE // 13))
    screen.blit(layer, (col * SQ_SIZE, row * SQ_SIZE))


# the king's square after a refused move: a red tint and outline that pulse twice and fade out over KING_FLASH_MS
def drawKingFlash(screen, square, elapsed, flip=False):
    t = elapsed / KING_FLASH_MS
    if not 0 <= t < 1:
        return
    strength = (0.6 + 0.4 * math.cos(4 * math.pi * t)) * (1 - t ** 3)
    row, col = square
    if flip:
        row, col = 7 - row, 7 - col
    layer = p.Surface((SQ_SIZE, SQ_SIZE), p.SRCALPHA)
    layer.fill(KING_FLASH_COLOR + (int(110 * strength),))
    p.draw.rect(layer, KING_FLASH_COLOR + (int(240 * strength),), layer.get_rect(), 6)
    screen.blit(layer, (col * SQ_SIZE, row * SQ_SIZE))


# a piece being dragged: centered under the pointer, with a quiet outline on the square it would land on
def drawDraggedPiece(screen, piece, pos):
    if onBoard(pos):
        layer = p.Surface((SQ_SIZE, SQ_SIZE), p.SRCALPHA)
        p.draw.rect(layer, DRAG_TARGET_COLOR, layer.get_rect(), 4)
        x, y = toBoard(pos)
        screen.blit(layer, (uikit.LAYOUT.board.x + (x // SQ_SIZE) * SQ_SIZE, uikit.LAYOUT.board.y + (y // SQ_SIZE) * SQ_SIZE))
    screen.blit(IMAGES[piece], (pos[0] - SQ_SIZE // 2, pos[1] - SQ_SIZE // 2))


# ((start row, col), (end row, col)) of a move in coordinate notation, e.g. "g1f3"
def codeSquares(code):
    return ((Move.ranksToRows[code[1]], Move.filesToCols[code[0]]),
            (Move.ranksToRows[code[3]], Move.filesToCols[code[2]]))


# a see-through arrow from the center of one square to another, over the pieces: hints and the analysis's best
# move in ARROW_COLOR, the player's own arrows in their ANNOTATION_COLORS
def drawArrow(screen, start, end, flip=False, color=ARROW_COLOR):
    global ARROW_LAYER
    if ARROW_LAYER is None:
        ARROW_LAYER = p.Surface((BOARD_WIDTH, BOARD_HEIGHT), p.SRCALPHA)
    ARROW_LAYER.fill((0, 0, 0, 0))
    (r1, c1), (r2, c2) = start, end
    if flip:
        r1, c1, r2, c2 = 7 - r1, 7 - c1, 7 - r2, 7 - c2
    start = ((c1 + 0.5) * SQ_SIZE, (r1 + 0.5) * SQ_SIZE)
    end = ((c2 + 0.5) * SQ_SIZE, (r2 + 0.5) * SQ_SIZE)
    p.draw.polygon(ARROW_LAYER, color, arrowPolygon(start, end, SQ_SIZE))
    screen.blit(ARROW_LAYER, (0, 0))


# the outline of an arrow between two square centers, for squares of size sq: one polygon, so the shaft and head
# don't overlap and darken where they meet
def arrowPolygon(start, end, sq):
    (x1, y1), (x2, y2) = start, end
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length  # along the arrow
    nx, ny = -uy, ux  # across it
    shaft, head, headLength = sq * 0.09, sq * 0.24, sq * 0.42  # half widths, and the head's length
    sx, sy = x1 + ux * sq * 0.2, y1 + uy * sq * 0.2  # starts a little off the piece's center
    bx, by = x2 - ux * headLength, y2 - uy * headLength  # where the head begins
    return [(sx + nx * shaft, sy + ny * shaft), (bx + nx * shaft, by + ny * shaft), (bx + nx * head, by + ny * head),
            (x2, y2), (bx - nx * head, by - ny * head), (bx - nx * shaft, by - ny * shaft),
            (sx - nx * shaft, sy - ny * shaft)]


def tintSquare(screen, row, col, color, alpha, flip=False):
    if flip:
        row, col = 7 - row, 7 - col
    s = p.Surface((SQ_SIZE, SQ_SIZE))
    s.set_alpha(alpha)
    s.fill(p.Color(color))
    screen.blit(s, (col * SQ_SIZE, row * SQ_SIZE))


def drawSquare(screen, flip=False):
    colors = [p.Color(BOARD_COLORS[0]), p.Color(BOARD_COLORS[1])]
    for row in range(DIMENSION):
        for col in range(DIMENSION):
            color = colors[((row + col) % 2)]
            p.draw.rect(screen, color, p.Rect(
                col * SQ_SIZE, row * SQ_SIZE, SQ_SIZE, SQ_SIZE))
    if not settings.get('coordinates'):  # switched off in Settings
        return

    # Draw rank and file labels, each in the color of the other kind of square so it stands out
    for row in range(DIMENSION):
        # Draw rank labels (1 to 8 from bottom, or 8 to 1 when flipped)
        rank_text = str((row + 1) if flip else (8 - row))
        text_color = BOARD_COLORS[1] if row % 2 == 0 else BOARD_COLORS[0]
        text_obj = get_text_surface(rank_text, scaled(COORD_SIZE), text_color, True)
        text_loc = p.Rect(0, row * SQ_SIZE, SQ_SIZE, SQ_SIZE).move(4, 2)
        screen.blit(text_obj, text_loc)

    for col in range(DIMENSION):
        # Draw file labels (a-h left to right, or h-a when flipped)
        file_text = chr(ord('h') - col) if flip else chr(ord('a') + col)
        text_color = BOARD_COLORS[1] if (7 + col) % 2 == 0 else BOARD_COLORS[0]
        text_obj = get_text_surface(file_text, scaled(COORD_SIZE), text_color, True)
        text_loc = p.Rect(col * SQ_SIZE, 7 * SQ_SIZE, SQ_SIZE, SQ_SIZE).move(SQ_SIZE - text_obj.get_width() - 4, SQ_SIZE - text_obj.get_height() - 2)
        screen.blit(text_obj, text_loc)


# True when squareSelected holds a piece of the side to move (only then are it and its moves highlighted)
def ownPieceSelected(gs, squareSelected):
    if squareSelected == ():
        return False
    row, col = squareSelected
    return gs.board[row][col][0] == ('w' if gs.whiteToMove else 'b')


# tints the selected piece's square; drawn under the pieces
def highlightSquares(screen, gs, squareSelected, flip=False):
    if ownPieceSelected(gs, squareSelected):
        row, col = squareSelected
        tintSquare(screen, row, col, SQUARE_TINT, SELECTED_ALPHA, flip)


# marks where the selected piece can go: a dot on an empty square, a ring around a piece it can take
# drawn over the pieces, so the rings show around them
def drawMoveMarkers(screen, gs, validMoves, squareSelected, flip=False):
    if not settings.get('moveMarkers') or not ownPieceSelected(gs, squareSelected):
        return
    row, col = squareSelected
    drawMarkers(screen, gs.board, [move for move in validMoves if move.startRow == row and move.startCol == col], flip)


# a dot or ring on the target square of each of moves
def drawMarkers(screen, board, moves, flip=False):
    if not MOVE_MARKERS:
        for name in ('dot', 'ring'):
            surface = p.Surface((SQ_SIZE, SQ_SIZE), p.SRCALPHA)
            center = (SQ_SIZE // 2, SQ_SIZE // 2)
            if name == 'dot':
                p.draw.circle(surface, MOVE_MARKER_COLOR, center, SQ_SIZE // 6)
            else:
                p.draw.circle(surface, MOVE_MARKER_COLOR, center, SQ_SIZE // 2 - 2, 7)
            MOVE_MARKERS[name] = surface
    for move in moves:
        marker = MOVE_MARKERS['ring' if board[move.endRow][move.endCol] != '--' else 'dot']
        end_r = (7 - move.endRow) if flip else move.endRow
        end_c = (7 - move.endCol) if flip else move.endCol
        screen.blit(marker, (end_c * SQ_SIZE, end_r * SQ_SIZE))


# hidden: a square whose piece is left out (it's being dragged)
def drawPieces(screen, board, flip=False, hidden=None):
    for row in range(DIMENSION):
        for col in range(DIMENSION):
            piece = board[row][col]
            if piece != "--" and (row, col) != hidden:
                draw_row = (7 - row) if flip else row
                draw_col = (7 - col) if flip else col
                screen.blit(IMAGES[piece], p.Rect(
                    draw_col * SQ_SIZE, draw_row * SQ_SIZE, SQ_SIZE, SQ_SIZE))


# animating a move
async def animateMove(move, screen, board, clock, flip=False):
    # change in row, col
    deltaRow = move.endRow - move.startRow
    deltaCol = move.endCol - move.startCol
    # the piece's position comes from the time passed, so the speed doesn't depend on the computer
    duration = animationDuration(move)
    if duration <= 0:  # animation is off
        return
    start = p.time.get_ticks()
    done = False
    while not done:
        progress = min(1.0, (p.time.get_ticks() - start) / duration)
        done = progress >= 1.0
        # how much does the row and col move by
        row, col = ((move.startRow + deltaRow*progress, move.startCol +
                    deltaCol*progress))  # how far through the animation
        # for each frame draw the moved piece
        drawSquare(screen, flip)
        drawPieces(screen, board, flip)

        # erase the piece moved from its ending squares
        color = p.Color(BOARD_COLORS[(move.endRow + move.endCol) % 2])  # get color of the square

        draw_end_row = (7 - move.endRow) if flip else move.endRow
        draw_end_col = (7 - move.endCol) if flip else move.endCol

        endSquare = p.Rect(draw_end_col*SQ_SIZE, draw_end_row *
                           SQ_SIZE, SQ_SIZE, SQ_SIZE)  # pygame rectangle
        p.draw.rect(screen, color, endSquare)

        # draw the captured piece back
        if move.pieceCaptured != '--':
            if move.isEnpassantMove:
                enPassantRow = move.endRow + \
                    1 if move.pieceCaptured[0] == 'b' else move.endRow - 1

                draw_ep_row = (7 - enPassantRow) if flip else enPassantRow
                draw_ep_col = (7 - move.endCol) if flip else move.endCol

                endSquare = p.Rect(draw_ep_col*SQ_SIZE, draw_ep_row *
                                   SQ_SIZE, SQ_SIZE, SQ_SIZE)  # pygame rectangle
            screen.blit(IMAGES[move.pieceCaptured], endSquare)

        # draw moving piece
        draw_curr_row = (7 - row) if flip else row
        draw_curr_col = (7 - col) if flip else col

        screen.blit(IMAGES[move.pieceMoved], p.Rect(
            draw_curr_col*SQ_SIZE, draw_curr_row*SQ_SIZE, SQ_SIZE, SQ_SIZE))

        p.display.flip()
        clock.tick(ANIMATION_FPS)
        await asyncio.sleep(0) # Yield for browser interaction


# modules that use this one at import time: imported last, so this one is complete by then
import helpwindow  # noqa: E402

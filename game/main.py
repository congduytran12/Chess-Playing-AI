'''
    Add or remove bots :

    SET_WHITE_AS_BOT = False
    SET_BLACK_AS_BOT = True
'''


import os
import sys
import json
import math
import ctypes

# Fix Pygame resolution blurriness on Windows by telling the OS this app is high DPI aware
# (Windows then doesn't stretch the window; openWindow scales the game to the screen itself)
if sys.platform == 'win32':
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

import pygame as p
import chessAi
from engine import GameState, Move
from chessAi import findRandomMoves
import stockfish
import llm
import asyncio
from network import net
import pgn
import hints
import i18n
import puzzles
import mistakes
import settings
import browser
from textfield import TextField
from account import account, AccountError

# the site's coach gives a Premium player (unlimited hints) their own, larger request limit: it is shown who asks
llm.access_token = lambda: account.token if account.signedIn and account.isPremium else None

import random
import string
import time

import config
import uikit
import boardview
import sidepanel
import accountwindow
import helpwindow
from config import (ACCOUNT_LABEL_CHARACTERS, AI_DRAW_ACCEPT_SCORE, CHAT_FRESH_SECONDS, CLOCK_OPTIONS, CLOCK_SLACK_MS,
                    DRAW_EVAL_SECONDS, DUPLICATE_WARNING_MS, JOIN_ECHO_MS, LEVEL_OPTIONS, MAX_FPS, MISTAKES_MODE,
                    MODE_OPTIONS, ONLINE_FLAG_GRACE_MS, PRESENCE_MS, PUZZLE_MODES, PUZZLE_REPLY_MS, PUZZLE_SHOW_MS,
                    PUZZLE_UNDO_MS, QUICK_CHAT, ROOM_CODE_CHARACTERS, ROOM_CODE_HOST_CHARACTERS, ROOM_CODE_HOST_LENGTH,
                    ROOM_CODE_LENGTH, SEND_MIN_MS, SIDE_OPTIONS, SYNC_REPLY_MS)
from sounds import applySoundSettings, lowTimeSides, moveSoundName, playSound
from gamerules import (copyGame, getOutcome, moveMarks, premoveMoves, resignationResult, resolvePremove, terminalScore,
                       timeoutResult, updatePositionHistory)
from onlinesync import (COPY_WAIT_MS, chatReady, clocksAfterWait, heartbeatInterval, incomingChat, inviteUrl,
                        joiningState, judgeState, onlinePlayerInfo, pasteRoomCode, presenceStatus, roomCodeFromText,
                        sentAfterJoin, timeoutLoser, wellFormedState)
from coaching import coachErrorText, explainMistake, explainMovePayload, hintWinningTry, judgeAlternative, sanWithCheck
from uikit import (ALT_ARROW_COLOR, ANNOTATION_COLORS, ARROW_COLOR, BUTTON_RADIUS, DRAG_THRESHOLD, FIELD_TEXT_SIZE,
                   KEYBOARD_KINDS, KING_FLASH_MS, MOUSE_HELD, PREMOVE_DROPPED, STRIP_HEIGHT, UI, WINDOW_FOCUS_GAINED,
                   WINDOW_FOCUS_LOST, WINDOW_RADIUS, applyLanguage, drawMenu, drawMenuIcon, drawNavIcon, drawWindow,
                   firstRowForThumb, fromWindow, get_text_surface, keyboardSpec, layoutFor, onBoard, panelAreas,
                   placeCaret, scaled, setBoardTheme, setCursor, setLayout, setUiTheme, startingLanguage, toWindow)
from appwindow import openWindow, pointerPos, refitCanvas
from boardview import (animateMove, annotationColor, boardSquare, codeSquares, drawDraggedPiece, loadImages,
                       ownPieceSelected, pawnPromotionPopup, refusalReason, toggleAnnotation)
from sidepanel import (DROPDOWNS, TOOLTIP_DELAY_MS, capturedPieces, chatBubbleLift, chatItemRects, disabledReason,
                       drawChatList, drawCoachCard, drawEndGameText, drawLookBackBanner, drawPlayerStrip,
                       drawPuzzleInfo, drawReviewInfo, dropdownLabels, dropdownOptionRects, emptyListNote,
                       evenLabelSizes, graphPly, hintLabel, hintsLeft, lookBackText, materialBalance, menuItemRects,
                       mistakeInfoLines, mistakesNote, mistakesStatusLines, moveListLayout, moveListPly, moveNumber,
                       panelLayout, panelRows, practiceLabel, promptRects, puzzleInfoLines, resultCardLayout,
                       scrollForListDrag, scrollForPage, scrollForThumb, scrollbarPart, startsWithBlack, tooltipText)
from settingswindow import SETTINGS_BOX, drawSettingsWindow, settingValue, settingsClick, settingsKey, settingsPointer
from accountwindow import (ACCOUNT_AREAS, ACCOUNT_FORMS, ACCOUNT_LIST_ROWS, ACCOUNT_LIST_WHEEL, ACCOUNT_ROW_HEIGHT,
                           MIN_PASSWORD_LENGTH, RESET_LINK_SENT, USERNAME_CHARACTERS, accountFieldNames, accountLayout,
                           accountListLayout, accountRowCount, hashHasSignIn, resetLinkFromHash, validEmail)
from helpwindow import HELP_PAGES, helpClick, helpKey, helpLayout

# What the random numbers (the room codes, the player id of an online game) start from. The browser build doesn't seed
# them well by itself, so they are seeded here: from several clocks and the process, and not from the time in
# milliseconds alone, because two games started in the same millisecond (two players, or two processes on one
# machine) would then get the same player id, and each would take the other's messages for its own.
def entropySeed():
    try:
        extra = os.urandom(16).hex()
    except Exception:  # not everywhere
        extra = ""
    return "%d-%d-%d-%s" % (time.time_ns(), time.perf_counter_ns(), os.getpid(), extra)


random.seed(entropySeed())


SET_WHITE_AS_BOT = False
SET_BLACK_AS_BOT = True


GAME_TITLE = "Chess Playing AI"
# tools and tests that watch the game set this to a dict, and the frame keeps it up to date (see main()): the moves
# played, whose turn it is, the result, the room and the open question. None in the game itself: nothing is done.
GAME_VIEW = None
YOUR_MOVE_TITLE = "Your move · Chess Playing AI"  # while the player is away and it's their turn


# whether the opponent's move just gave the turn to the player (vs computer or online, not two players on one
# screen): there are more moves than last frame, and now it's the player's turn
def turnArrived(modeIndex, humanTurn, movesBefore, movesNow, gameOver):
    return modeIndex in (0, 2) and humanTurn and movesNow > movesBefore and not gameOver


LAYOUT_CHECK_MS = 500  # browser: how often the game checks whether the window turned (portrait <-> landscape)
HINT_STATUS = "Looking for a good move..."  # the status while a hint searches (dropHintStatus)


async def main():
    # initialize py game
    p.init()
    print("Main: v13.0 Loaded (Clocks, Hints, PGN)")
    # the desktop window's title and icon (before set_mode: some systems ignore an icon set afterwards)
    p.display.set_caption(GAME_TITLE)
    try:
        p.display.set_icon(p.transform.smoothscale(p.image.load("images1/wN.png"), (64, 64)))
    except Exception as e:
        print("Main: could not set the window icon:", e)
    # the layout follows the browser window's shape (portrait on an upright phone); desktop is always landscape
    setLayout(*layoutFor(browser.viewportSize()))
    screen = openWindow(uikit.LAYOUT.size)
    stockfish.engine.start()  # Stockfish loads in the background; until it answers, the game's own AI plays
    refitCanvas()
    boardSurface = screen.subsurface(uikit.LAYOUT.board)  # the board draws here in its own (0, 0) coordinates
    lastLayoutCheck = p.time.get_ticks()  # the window's shape is looked at again every LAYOUT_CHECK_MS

    clock = p.time.Clock()
    setUiTheme(settings.get('uiTheme'))  # the panel theme, board colors and pieces chosen in Settings last time
    setBoardTheme(settings.get('board'))
    applySoundSettings()
    applyLanguage(startingLanguage())
    screen.fill(p.Color(UI['panel']))
    # Creating gamestate object calling our constructor
    gs = GameState()
    # if a user makes a move we can ckeck if its in the list of valid moves
    validMoves = gs.getValidMoves()
    moveMade = False  # if user makes a valid moves and the gamestate changes then we should generate new set of valid move
    animate = False  # flag var for when we should animate a move
    loadImages()
    running = True
    squareSelected = ()  # keep tracks of last click
    # clicking to own piece and location where to move[(6,6),(4,4)]
    playerClicks = []
    gameOver = False  # gameover if checkmate, stalemate, draw, resignation or time out
    playerWhiteHuman = not SET_WHITE_AS_BOT
    playerBlackHuman = not SET_BLACK_AS_BOT
    # the computer's search while it thinks: {'task', 'gs', 'ply', 'started'}; it runs in the background on a
    # copy of the game, so the screen and the clocks keep updating
    aiSearch = None
    openDropdown = None  # name of the dropdown whose options are showing
    menuOpen = False  # the menu's items are showing
    boardFlipped = False  # the player turned the board around (F); flips whatever the automatic orientation is
    # dragging a piece: {'square', 'pressPos', 'active'}; armed by pressing on an own piece, active once the
    # pointer moved DRAG_THRESHOLD px with the button held (until then the press is an ordinary click)
    drag = None
    # the player's marks and arrows (right button): square -> color name, (start, end) -> color name
    boardRings = {}
    boardArrows = {}
    rightPressed = None  # (square, color name) where the right button went down on the board
    kingFlash = None  # (king's square, ticks) after a refused move, while the square pulses
    # the player's move chosen during the opponent's turn, played when their turn comes: (start, end) squares
    premove = None
    premoveCache = {'key': None, 'moves': []}  # the premove candidates of the current position (premoveMoves)

    currentModeIndex = 0 # 0: Local vs AI, 1: Local 2-Player, 2: Online Multiplayer
    sideIndex = 0  # vs AI: play as White, Black or Random
    clockIndex = 0  # index into CLOCK_OPTIONS
    multiplayerMode = False
    multiplayerRole = None
    roomCode = ""
    inputBoxActive = False
    # the room box's editing; roomCode stays the room's code, and the box follows it when it changes elsewhere
    roomField = TextField(maxLength=ROOM_CODE_LENGTH, allowed=ROOM_CODE_CHARACTERS, transform=str.upper,
                          onPaste=pasteRoomCode)
    myPlayerId = "".join(random.choices(string.ascii_letters + string.digits, k=10))
    networkConnected = False
    pendingPrompt = None  # {'kind': 'undo' | 'draw' | 'localDraw', 'text': ...} waiting for Accept / Decline
    # online games are synced by sending the whole game state; the newer (game, version) wins
    onlineGame = 0  # game number in the room, bumped by every new game
    onlineVersion = 0  # bumped by every change to the game: move, undo, resignation, draw
    hostWhite = True  # the host plays White in this game; a rematch swaps the colors (the state's 'hw')
    adoptedOnce = False  # a state of the room's game was adopted since we joined (until then we take the game as it is)
    joinAdopted = None  # (game, version) of the last state adopted while joining: nothing of ours has changed since
    undoAsked = False  # we asked the opponent to take moves back, and they haven't answered: their undo may come
    drawOffered = False  # we offered a draw, and they haven't answered: their acceptance may come
    onlineGameId = ""  # random id of the current game, shared by both players (rating reports are matched by it)
    liveGameId = None  # id of the online game we saw in progress; a game that was already over when we joined isn't saved again
    lastStateSent = 0  # ticks when we last sent our state
    lastStateHeard = 0  # ticks when we last heard a state matching ours
    lastHeartbeat = 0  # ticks of our last heartbeat, and how many in a row went unanswered (they come less often)
    quietHeartbeats = 0
    lastDuplicateWarning = -DUPLICATE_WARNING_MS  # ticks when we last said someone else has our place in the room
    hintUsedOnline = False  # a hint was shown in this online game: it isn't rated
    lastSyncReply = 0  # ticks when we last answered a player who is behind
    savedSession = net.load_session()  # last room and role, offered as Rejoin
    opponentInfo = None  # {'uid', 'name', 'rating'} of a signed-in online opponent
    opponentSeen = None  # ntfy server time of the opponent's latest message, None before they have sent any
    lastMessageSent = 0  # ticks when we last sent anything online
    stateOwed = None  # (reason, ticks): a heartbeat or sync reply held back by SEND_MIN_MS, sent when it has passed
    heartbeatSent = False  # a heartbeat went out since the frame last counted one
    chatOpen = False  # the quick chat's messages are showing (opened from the Chat button like the menu)
    lastChatSent = None  # ticks when we last sent a chat message (CHAT_INTERVAL_MS apart)
    chatBubbles = {}  # color -> (text, ticks): the chat message shown by that player's strip, for CHAT_BUBBLE_MS
    copyPending = None  # (ticks, room code) while the browser hasn't said whether the invite link was copied
    invitedRoom = None  # the friend's room from an invite link: Host makes a room of its own instead

    # player account (see account.py): the account window, and saving finished games to the account
    # 'signin' | 'register' | 'forgot' | 'newPassword' | 'profile' | 'games' | 'leaderboard' while the window is open
    accountView = None
    helpPage = None  # page of the How to play window (index into HELP_PAGES) while it's open
    settingsTab = None  # the Settings window's open tab ('board' or 'game'), None while it's closed
    lastSettingsTab = 'board'  # it opens on the tab it was closed on
    # tooltips: what the pointer is over (an id from pointerTarget), since when, and whether a click hid its tooltip
    hoverId = None
    hoverSince = 0
    tooltipHidden = False
    # the account forms' fields (login: email or username, to sign in); the forgot view uses email, newPassword password
    accountFields = {'username': TextField(maxLength=20, allowed=USERNAME_CHARACTERS), 'email': TextField(),
                     'login': TextField(), 'password': TextField(password=True)}
    accountFocus = 'login'  # the form field being typed into
    kbOn = browser.touchScreen()  # a phone or tablet: its on-screen keyboard types into the fields (browser.py)
    kbAck = 0  # the last typing from that keyboard the game has seen (see browser.keyboardSync)
    kbPublished = ""  # the fields last published to the page
    accountShowPassword = False  # the password field's Show / Hide
    accountMessage = ""  # error or notice shown in the account window
    accountTone = 'error'  # how it reads: 'error' or 'success'
    accountList = []  # saved games or leaderboard rows shown in the window
    accountScroll = 0  # the first saved game in view
    # pressing on the saved games: {'pos', 'scroll', 'active'} as listPress; accountThumb: dragging their scrollbar
    accountPress = None
    accountThumb = None
    # {'token', 'refresh', 'email'?} from a password reset link the page was opened with (browser)
    resetLink = None
    accountRequests = []  # running requests: (task, onDone, onError, shownInWindow)
    gameSaved = False  # the finished game was sent to the account
    savedGameId = None  # its id there, so finishing again after an undo updates it
    savingGame = None  # (the GameState, the task) of the last save sent, so a re-save of that game waits for its id
    gameLoaded = False  # loaded from a file or the account, so not saved again
    loadedNames = {}  # a loaded game's player names by color (its PGN headers), shown instead of the current setup
    ratingReported = False
    asyncio.ensure_future(account.restore())  # stays signed in from last time
    hintEnginePrepared = False  # stockfish.prepareHintEngine() was called for the signed-in player

    moveUndone = False
    positionHistory = [gs.getPositionKey()]  # one position key per ply, for threefold repetition
    moveLogScroll = 0  # move list rows scrolled back from the newest (0: new moves stay in view)
    gameResult = None  # (text, PGN result) when the game ended by resignation, agreement or time
    resultCardHidden = False  # the player clicked beside the result card to see the final position
    outcome = None  # (text, PGN result) once the game is over, worked out every frame
    hintMove = None  # suggested move shown on the board
    # the puzzle being solved (mode Puzzles): {'data': Puzzle, 'seen': moves of the game already judged, 'wait':
    # (ticks, 'reply' | 'undo' | 'show' | 'judge') for what happens next, 'failed', 'hinted', 'done'}; in mode Your
    # mistakes data is a mistakes.Mistake, and 'judging' is the search judging a move other than the best ('judge')
    puzzle = None
    # mode Your mistakes: the mistakes to practise, {'source': 'game' (Practice after an analysis) | 'account' | None
    # (signed out: none kept), 'items': those still to come, 'seen': keys of those shown (an account's list leaves them
    # out), 'loading', 'error', and from the account 'premium', 'locked' (only Premium brings them back), 'nextDue'}
    mistakeSet = None
    hintState = None  # 'requested' -> 'searching' -> 'running' (hintTask) -> None
    hintTask = None  # the hint's search, running in the background
    hintPly = 0  # the number of moves in the position the hint is for
    hintIdea = None  # {'text': str, 'san': str, 'open': bool} strategic hint from the coach
    hintIdeaTask = None  # background task fetching the coach's strategic explanation
    hintAlt = None  # {'move': Move, 'san': str, 'score': float, 'text': str}: the winning try, drawish positions
    hintAltTask = None  # background task: Stockfish's winning try (hintWinningTry), and the coach's words on it
    puzzleNext = None  # the puzzle the next reset starts (to try it again); None: the next one
    statusText = ""  # short message shown at the bottom of the board
    statusUntil = 0
    # after the game: stepping through the moves, and the AI's analysis of them
    # looking back, during the game or after it: the board shows an earlier position, read-only
    reviewPly = None  # number of moves shown on the board, None for the live (or final) position
    reviewGs = None  # the position at reviewPly
    wasGameOver = False  # the game was over last frame (a game that just ended leaves any looking back)
    reviewScroll = False  # scroll the move log to the shown move on the next draw
    analysis = None  # analysis plus the coach's parts ('coachTask', 'coach', 'explainTask', ...) from llm.py
    coachRect = None  # where the coach's card was drawn this frame (None: not showing); a click on it closes it
    coachClose = None  # what closes that card
    mistakeNotes = {}  # (a mistake's key, language) -> the coach's explanation of it, kept while the game runs
    moveList = moveListLayout(0, STRIP_HEIGHT, STRIP_HEIGHT + 100)  # the move list as last drawn (moveListLayout)
    # pressing on the move list: {'pos', 'scroll' (at the press), 'active'}; it scrolls the list once the pointer
    # moved DRAG_THRESHOLD px with the button held, else the release selects the move under the press
    listPress = None
    thumbGrab = None  # dragging the scrollbar's thumb: the pointer's y within the thumb
    graphHeld = False  # the button went down on the evaluation graph: dragging shows the move under the pointer

    timeControl = None  # (starting seconds, increment seconds) of the current game, None for no clock
    clocks = {'w': 0, 'b': 0}  # milliseconds left
    clockHistory = [dict(clocks)]  # clocks after each ply, so an undo can restore them
    lastClockTick = p.time.get_ticks()

    # sounds and alerts of the game as a whole
    endSoundPlayed = False  # 'game-end' plays once per game
    lowTimeWarned = set()  # the colors whose low clock was already heard this game
    caughtUp = False  # online: the first state adopted after connecting is catching up, not a game starting
    # online: this connection's id (on its sync_request), ntfy's time when that came back (None until then: what
    # arrives before it is the room's history), and the ticks when we connected
    joinId, joinedAt, connectedAt = None, None, 0
    windowFocused = True  # desktop: the window has the keyboard focus (WINDOWFOCUSLOST / WINDOWFOCUSGAINED)
    yourMoveAlert = False  # the title says "Your move" (the player was away when their turn came)
    movesSeen = 0  # moves in the game last frame, to notice the opponent's move

    def showStatus(text, duration=3000):
        nonlocal statusText, statusUntil
        statusText = text
        statusUntil = p.time.get_ticks() + duration

    # the hint's "looking" status goes with its search (not a newer message)
    def dropHintStatus():
        if statusText == HINT_STATUS:
            showStatus("", 0)

    # the marks and arrows belong to the position they were drawn on
    def clearAnnotations():
        nonlocal rightPressed
        boardRings.clear()
        boardArrows.clear()
        rightPressed = None

    # the dragged piece goes back to its square; deselect: also drop the selection (Esc, right button)
    def cancelDrag(deselect=False):
        nonlocal drag, squareSelected, playerClicks
        if drag is not None and deselect:
            squareSelected = ()
            playerClicks = []
        drag = None

    # leaves the review of a finished game and stops its analysis; the game is about to change
    def clearReview():
        nonlocal reviewPly, reviewGs, analysis
        if analysis is not None:
            if analysis['task'] is not None:
                analysis['task'].cancel()
            if analysis.get('coachTask') is not None:
                analysis['coachTask'].cancel()
            if analysis.get('explainTask') is not None:
                analysis['explainTask']['task'].cancel()
        reviewPly = None
        reviewGs = None
        analysis = None

    # shows the position after the first ply moves (the live or final position leaves the review)
    # works during the game too (looking back): the game goes on underneath, and any new move returns to it
    def reviewTo(ply):
        nonlocal reviewPly, reviewGs, reviewScroll, moveLogScroll, squareSelected, playerClicks
        ply = max(0, min(ply, len(gs.moveLog)))
        reviewScroll = True
        clearAnnotations()  # another position is shown
        squareSelected = ()  # nothing stays picked up while another position is shown
        playerClicks = []
        if ply == len(gs.moveLog):
            reviewPly = None
            reviewGs = None
            moveLogScroll = 0  # back to the latest moves
            return
        reviewPly = ply
        reviewGs = GameState.fromFen(puzzle['data'].fen) if puzzle is not None else GameState()
        for move in gs.moveLog[:ply]:
            reviewGs.makeMove(move)
        reviewGs.getValidMoves()  # sets the check flag for the red king square

    # searches every position of the finished game in the background; result fills in as it goes
    async def analyzeGame(result):
        try:
            log = list(gs.moveLog)
            board = GameState()
            moves = board.getValidMoves()
            history = [board.getPositionKey()]
            for i in range(len(log) + 1):
                score = terminalScore(board, moves, history)
                if score is None:
                    score, best, _ = await stockfish.analyzePosition(board, moves, config.ANALYSIS_SECONDS, history=history)
                    result['best'].append(best.getCode())
                    result['bestSan'].append(sanWithCheck(board, best, moves))
                else:
                    result['best'].append(None)
                    result['bestSan'].append(None)
                result['evals'].append(score if board.whiteToMove else -score)  # from White's point of view
                if i < len(log):
                    board.makeMove(board.findMoveByCode(log[i].getCode(), moves))
                    moves = board.getValidMoves()
                    history.append(board.getPositionKey())
        except Exception as e:
            print("Main: analysis failed:", e)
        result['done'] = True

    # cancels the computer's search; the game changed, so its answer wouldn't fit any more
    def stopAI():
        nonlocal aiSearch
        if aiSearch is not None:
            aiSearch['task'].cancel()
            aiSearch = None

    # puzzle mode: the puzzle (the next one unless data is given) with the opponent's first move played and the
    # player to move; in mode Your mistakes the next of the player's mistakes (none, while there is none to practise)
    def startPuzzle(data=None):
        nonlocal gs, validMoves, positionHistory, playerWhiteHuman, playerBlackHuman, puzzle, puzzleNext
        nonlocal moveMade, animate, timeControl, clocks, clockHistory
        puzzleNext = None
        timeControl = None
        if currentModeIndex == MISTAKES_MODE:
            data = data or nextMistake()
            if data is None:
                playerWhiteHuman, playerBlackHuman = True, False  # an empty board: White at the bottom
                return  # the panel and the move list say why
        data = data or puzzles.pick()
        if data is None:
            showStatus("No puzzles found")
            return
        gs, first = data.start()
        validMoves = gs.getValidMoves()
        positionHistory = [GameState.fromFen(data.fen).getPositionKey()]
        clocks = {'w': 0, 'b': 0}
        clockHistory = [dict(clocks)]
        playerWhiteHuman, playerBlackHuman = data.color == 'w', data.color == 'b'
        # why / whyOpen: the coach on this mistake (the asking task and its language), and its card
        puzzle = {'data': data, 'seen': 1, 'wait': None, 'failed': False, 'hinted': False, 'done': False,
                  'revealed': False, 'change': 0, 'hint': None, 'judging': None, 'why': None, 'whyOpen': False}
        if isinstance(data, mistakes.Mistake):  # the move played in the game, and the best one, as the panel says them
            if mistakeSet is not None:
                mistakeSet['seen'].add(data.key)
            for key, code in (('playedSan', data.played), ('bestSan', data.moves[1])):
                move = gs.findMoveByCode(code, validMoves)
                puzzle[key] = gs.getSan(move, validMoves) if move is not None else code
        moveMade = animate = True  # the opponent's move slides into place
        playSound(moveSoundName(first))

    # the next of the player's mistakes to practise, or None. Once the set is used up, the account's mistakes follow
    # Practice's (they come later: the first starts then); the account's are asked for once per set
    def nextMistake():
        if mistakeSet is not None and mistakeSet['items']:
            return mistakeSet['items'].pop(0)
        if mistakeSet is None or (mistakeSet['source'] == 'game' and account.signedIn):
            loadMistakes()
        return None

    # a new mistakeSet (see there), nothing from the account yet
    def newMistakeSet(source, items, seen, loading):
        return {'source': source, 'items': items, 'seen': seen, 'loading': loading, 'error': None,
                'premium': account.isPremium, 'locked': 0, 'nextDue': None}

    # asks the account for the mistakes to practise, leaving out those shown already (signed out none are kept)
    def loadMistakes():
        nonlocal mistakeSet
        mistakeSet = newMistakeSet('account' if account.signedIn else None, [],
                                   mistakeSet['seen'] if mistakeSet is not None else set(), account.signedIn)
        if not account.signedIn:
            return
        current = mistakeSet

        def loaded(data):
            found = [mistakes.fromRow(row) for row in data.get('mistakes') or []]
            locked = data.get('locked')
            current.update(loading=False, premium=data.get('premium') is True, nextDue=data.get('next_due'),
                           locked=locked if isinstance(locked, int) and locked > 0 else 0,
                           items=[m for m in found if m is not None and m.key not in current['seen']])
            if mistakeSet is current and currentModeIndex == MISTAKES_MODE and puzzle is None:
                resetGame()  # the first one

        def failed(message):
            current.update(loading=False, error=message)

        startRequest(account.listMistakes(), loaded, failed, inWindow=False)

    # the player's mistakes in the analyzed game (both sides' in a game of two players here), worked out once
    def gameMistakes():
        if analysis is None or not analysis['done']:
            return []
        if analysis.get('mistakes') is None:
            colors = 'wb' if currentModeIndex == 1 else myColor()
            opponent = "" if currentModeIndex == 1 else playerName('b' if colors == 'w' else 'w', forPgn=True)
            analysis['mistakes'] = mistakes.fromGame(gs.moveLog, analysis['best'], analysis['evals'],
                                                     moveMarks(analysis, gs.moveLog), colors, opponent)
        return analysis['mistakes']

    # signed in, the account keeps the mistakes of a game played here once it is analyzed (once per analysis); the
    # ids it gives them go on the mistakes, so practising them counts there too
    def keepMistakes():
        found = gameMistakes()
        if not found:
            return

        def kept(rows):
            ids = {(row['fen'], row['moves'], row['played']): row['id'] for row in rows}
            for mistake in found:
                mistake.id = ids.get(mistake.key, mistake.id)

        startRequest(account.saveMistakes([mistake.payload() for mistake in found]), kept,
                     lambda message: print("Main: the mistakes weren't kept -", message), inWindow=False)

    # Practice, after the analysis: the player's mistakes in this game as puzzles, in mode Your mistakes
    def practiseGame():
        nonlocal mistakeSet
        mistakeSet = newMistakeSet('game', list(gameMistakes()), set(), False)
        switchMode(MISTAKES_MODE)

    # Explain after the game: asks the coach about the shown move of the analyzed game (the answer is kept, per move
    # and language) and opens its card; a move it has answered already just opens the card
    def explainMove():
        ply = shownPly()
        if analysis is None or not analysis['done'] or ply < 1 or analysis.get('explainTask') is not None:
            return
        lang = i18n.language()
        if (ply, lang) in analysis['explained']:
            analysis['explainOpen'], analysis['coachOpen'] = ply, False
            return
        try:
            payload = explainMovePayload(gs.moveLog, analysis, ply, lang)
        except Exception as e:  # the analysis lists every position of the game, so this isn't expected
            print("Main: the move couldn't be described to the coach:", e)
            showStatus("Coach unavailable", 5000)
            return
        analysis['explainTask'] = {'ply': ply, 'lang': lang, 'task': asyncio.ensure_future(llm.explain(payload))}

    # Explain in Your mistakes: why the move played in the game was a mistake and what the best one does better
    def explainThisMistake():
        data = puzzle['data'] if puzzle is not None else None
        if not isinstance(data, mistakes.Mistake) or puzzle.get('why') is not None:
            return
        lang = i18n.language()
        if (data.key, lang) in mistakeNotes:
            puzzle['whyOpen'] = True
            return
        puzzle['why'] = {'lang': lang, 'task': asyncio.ensure_future(explainMistake(data, lang))}
        showStatus("Coach is thinking...", 30000)

    # the text of a finished question to the coach, or None: then the status slot says why (nothing when cancelled)
    def coachAnswer(task):
        try:
            text = task.result()
        except llm.LLMError as error:
            showStatus(coachErrorText(error), 5000)
            return None
        except asyncio.CancelledError:
            return None
        except Exception as e:
            print("Main: the coach failed:", e)
            showStatus("Coach unavailable", 5000)
            return None
        if not text:
            showStatus("Coach unavailable: no answer", 5000)
        return text or None

    def askCoach():
        if currentModeIndex in PUZZLE_MODES:
            explainThisMistake()
        else:
            explainMove()

    # the coach's card over the move list, when one shows: (its text, a note after its title, what closes it) or None.
    # The explanation of a move shows while that move is on the board, else the summary of the game; in Your
    # mistakes, the mistake's
    def coachCard():
        ideaOpen = hintIdea is not None and hintIdea.get('open')
        altOpen = hintAlt is not None and hintAlt.get('open')
        if not gameOver and (ideaOpen or altOpen):
            parts = [hintIdea['text']] if ideaOpen else []
            if altOpen:  # a drawish position: the winning try, after the idea of the hint
                parts.append(i18n.tr("To play for a win, try %s:" % hintAlt['san']) + " " + hintAlt['text'])

            def closeHintCard():
                for shown in (hintIdea, hintAlt):
                    if shown is not None:
                        shown['open'] = False
            return "\n\n".join(parts), (hintIdea['san'] if ideaOpen else hintAlt['hint']), closeHintCard
        if gameOver and analysis is not None:
            ply = analysis.get('explainOpen')
            text = analysis['explained'].get((ply, i18n.language())) if ply is not None and ply == shownPly() else None
            if text:
                number, dots, _ = moveNumber(ply - 1, startsWithBlack(gs))
                note = "%d.%s%s" % (number, dots, gs.moveLog[ply - 1].san or "")
                return text, note, lambda: analysis.update(explainOpen=None)
            if analysis.get('coachOpen') and analysis.get('coach'):
                return analysis['coach'], None, lambda: analysis.update(coachOpen=False)
        if puzzle is not None and puzzle.get('whyOpen'):
            text = mistakeNotes.get((puzzle['data'].key, i18n.language()))
            if text:
                return text, None, lambda: puzzle.update(whyOpen=False)
        return None

    # the coach's words on the hint and the winning try belong to the position the hint was for
    def dropHintExtras():
        nonlocal hintIdea, hintIdeaTask, hintAlt, hintAltTask
        if hintIdeaTask is not None:
            hintIdeaTask.cancel()
            hintIdeaTask = None
        if hintAltTask is not None:
            hintAltTask.cancel()
            hintAltTask = None
        hintIdea = hintAlt = None

    # the next puzzle is the same one when the player starts it over; in mode Your mistakes with none on the board,
    # the account is asked again (missed mistakes come back soon)
    def restartPuzzle():
        nonlocal puzzleNext, mistakeSet
        if puzzle is not None:
            puzzleNext = puzzle['data']
        elif currentModeIndex == MISTAKES_MODE:
            mistakeSet = None
        resetGame(startSound=False)

    # a puzzle is over, solved or not: see puzzles.finish (returns the rating's change). One of the player's mistakes
    # changes no rating; the account hears whether it was solved at the first try, with no hint
    def finishPuzzle(solved):
        data = puzzle['data']
        if not isinstance(data, mistakes.Mistake):
            return puzzles.finish(data, solved, hinted=puzzle['hinted'])
        if data.id is not None and account.signedIn:
            startRequest(account.mistakeResult(data.id, solved and not puzzle['hinted']), None,
                         lambda message: print("Main: the practice wasn't saved -", message), inWindow=False)
        return 0

    # the player's move was right (or mated): the opponent answers, or the puzzle is solved
    def puzzleCorrect(count):
        data = puzzle['data']
        if count >= len(data.moves) or gs.checkmate:
            puzzle['done'] = True
            if not puzzle['failed']:
                puzzle['change'] = finishPuzzle(True)  # the panel says how it went
            playSound('game-end')
        else:
            puzzle['wait'] = (p.time.get_ticks() + PUZZLE_REPLY_MS, 'reply')

    # not the move: it stays a moment, then comes back; the first mistake lowers the rating (message: what to say)
    def puzzleWrong(message=None):
        puzzle['wait'] = (p.time.get_ticks() + PUZZLE_UNDO_MS, 'undo')
        if puzzle['failed']:
            showStatus(message or "Not that one. Try again", 2500)
        else:
            puzzle['failed'] = True
            change = puzzle['change'] = finishPuzzle(False)
            if message is None:
                message = ("Not that one. Try again" if isinstance(puzzle['data'], mistakes.Mistake)
                           else "Not that one. Rating %+d. Try again" % change)
            showStatus(message, 3000)

    # the puzzle's moves are judged and answered once the move is on the board. In one of the player's mistakes the
    # move of the game is wrong at once, and another than the best is searched (judgeAlternative) while the board waits
    def puzzleStep():
        nonlocal moveMade, animate
        now = p.time.get_ticks()
        data = puzzle['data']
        if puzzle['wait'] is None and not puzzle['done'] and len(gs.moveLog) > puzzle['seen']:
            count = len(gs.moveLog)
            puzzle['seen'] = count
            expected, code = data.moves[count - 1], gs.moveLog[-1].getCode()
            if (code[:4] == expected[:4] and (len(expected) < 5 or code[4:5] == expected[4:5])) or gs.checkmate:
                puzzleCorrect(count)
            elif isinstance(data, mistakes.Mistake) and code == data.played:
                puzzleWrong("That's the move you played in the game. Try again")
            elif isinstance(data, mistakes.Mistake):
                puzzle['wait'] = (math.inf, 'judge')
                puzzle['judging'] = asyncio.ensure_future(judgeAlternative(data, [m.getCode() for m in gs.moveLog]))
                showStatus("Checking your move...", 60000)
            else:
                puzzleWrong()
        elif puzzle['wait'] is not None and puzzle['wait'][1] == 'judge':
            task = puzzle['judging']
            if task.done():
                puzzle['wait'] = puzzle['judging'] = None
                showStatus("", 0)
                if not task.cancelled() and task.exception() is None and task.result():
                    puzzle['alternative'] = True  # the panel names the best move too
                    puzzleCorrect(len(gs.moveLog))
                else:
                    puzzleWrong()
        elif puzzle['wait'] is not None and now >= puzzle['wait'][0]:
            kind = puzzle['wait'][1]
            puzzle['wait'] = None
            if kind in ('reply', 'show') and len(gs.moveLog) < len(data.moves):
                reply = gs.findMoveByCode(data.moves[len(gs.moveLog)], validMoves)
                if reply is not None:
                    playMove(reply)
                    puzzle['seen'] = len(gs.moveLog)
                    moveMade = animate = True
                    if kind == 'show' and len(gs.moveLog) < len(data.moves):
                        puzzle['wait'] = (now + PUZZLE_SHOW_MS, 'show')
            elif kind == 'undo':
                takeBack(1)
                puzzle['seen'] = len(gs.moveLog)

    # the two lines of the puzzle's panel row (puzzleInfoLines, mistakeInfoLines); in mode Your mistakes with none on
    # the board, why (mistakesStatusLines); None in puzzle mode with no puzzle
    def puzzleLines():
        if puzzle is None:
            return mistakesStatusLines(mistakeSet) if currentModeIndex == MISTAKES_MODE else None
        if isinstance(puzzle['data'], mistakes.Mistake):
            return mistakeInfoLines(puzzle, len(mistakeSet['items']) if mistakeSet is not None else 0)
        return puzzleInfoLines(puzzle, puzzles.current())

    # the hint shows the next move of the solution; a puzzle solved with a hint doesn't change the rating
    def puzzleHint():
        nonlocal hintMove
        ply = len(gs.moveLog)
        move = gs.findMoveByCode(puzzle['data'].moves[ply], validMoves)
        if move is None:
            return
        puzzle['hinted'] = True
        if puzzle['hint'] is not None and puzzle['hint'][0] == ply:  # the piece was shown: now the move
            hintMove = move
            showStatus("Hint: the move is shown", 3000)
        else:
            puzzle['hint'] = (ply, (move.startRow, move.startCol))
            if isinstance(puzzle['data'], mistakes.Mistake):  # no rating here
                showStatus("Hint: this piece moves. Hint again shows the move", 5000)
            else:
                showStatus("Hint: this piece moves. Hint again shows the move. Solving it with a hint doesn't "
                           "change your rating", 5000)

    # Skip gives the puzzle up: it counts as a miss unless it was failed already, and its solution is played out on the
    # board; the button then says Next puzzle, which is free
    def skipPuzzle():
        if puzzle is None:
            return
        if puzzle['done']:
            resetGame(startSound=False)
            return
        if puzzle['wait'] is not None and puzzle['wait'][1] in ('undo', 'judge'):
            if puzzle['judging'] is not None:
                puzzle['judging'].cancel()
                puzzle['judging'] = None
                showStatus("", 0)
            takeBack(1)  # a wrong move waiting to come back (or a move being judged) goes now
            puzzle['seen'] = len(gs.moveLog)
        if not puzzle['failed']:
            puzzle['change'] = finishPuzzle(False)
        puzzle['done'] = puzzle['revealed'] = True
        puzzle['wait'] = (p.time.get_ticks() + PUZZLE_SHOW_MS, 'show')

    # startSound: the player started this game (New game, Switch sides, Restart, a mode change, a room...), so it
    # plays 'game-start'; not online without a room, where there is no game
    def resetGame(startSound=False):
        nonlocal gs, validMoves, squareSelected, playerClicks, moveMade, animate, gameOver, moveUndone
        nonlocal positionHistory, gameResult, hintMove, hintState, pendingPrompt, moveLogScroll, resultCardHidden
        nonlocal playerWhiteHuman, playerBlackHuman, timeControl, lastClockTick
        nonlocal gameSaved, savedGameId, gameLoaded, ratingReported, boardFlipped, drag, kingFlash, premove
        nonlocal endSoundPlayed, lowTimeWarned, puzzle, undoAsked, drawOffered, hintUsedOnline, loadedNames
        clearReview()
        clearAnnotations()
        loadedNames = {}
        dropHintExtras()
        if puzzle is not None and puzzle['judging'] is not None:
            puzzle['judging'].cancel()
            showStatus("", 0)
        if puzzle is not None and puzzle.get('why') is not None:
            puzzle['why']['task'].cancel()
            showStatus("", 0)
        puzzle = None
        undoAsked = drawOffered = hintUsedOnline = False
        endSoundPlayed = False
        lowTimeWarned = set()
        drag = None
        kingFlash = None
        premove = None
        boardFlipped = False  # each game starts the usual way round
        gameSaved = False
        savedGameId = None
        gameLoaded = False
        ratingReported = False
        gs = GameState()
        validMoves = gs.getValidMoves()
        squareSelected = ()
        playerClicks = []
        moveMade = False
        animate = False
        gameOver = False
        moveUndone = False
        positionHistory = [gs.getPositionKey()]
        stopAI()
        gameResult = None
        resultCardHidden = False
        hintMove = None
        hintState = None
        pendingPrompt = None
        moveLogScroll = 0
        if currentModeIndex == 0:
            humanColor = random.choice('wb') if SIDE_OPTIONS[sideIndex] == "Random" else 'wb'[sideIndex]
            playerWhiteHuman = humanColor == 'w'
            playerBlackHuman = humanColor == 'b'
        elif currentModeIndex == 1:
            playerWhiteHuman = playerBlackHuman = True
        timeControl = CLOCK_OPTIONS[clockIndex][1]
        startClocks()
        lastClockTick = p.time.get_ticks()
        if currentModeIndex in PUZZLE_MODES:
            startPuzzle(puzzleNext)
            return
        if startSound and not (currentModeIndex == 2 and not networkConnected):
            playSound('game-start')

    # stops listening to the online room, if any, and forgets it
    def leaveRoom():
        nonlocal roomCode, networkConnected, multiplayerRole
        net.running = False
        roomCode = ""
        networkConnected = False
        multiplayerRole = None

    # the Mode list, and Practice: another mode starts a new game, and online play leaves its room
    def switchMode(index):
        nonlocal currentModeIndex, multiplayerMode, inputBoxActive
        currentModeIndex = index
        multiplayerMode = currentModeIndex == 2
        inputBoxActive = False
        leaveRoom()
        resetGame(startSound=True)

    # the result card's buttons: against the computer the player can also switch sides
    def resultButtons():
        if multiplayerMode and networkConnected:
            return ['rematch', 'new']  # a rematch swaps the colors; a new game keeps them
        return ['new', 'switch'] if currentModeIndex == 0 else ['new']

    # Restart button / r key: a new game, and in online play leaving the room so a new one can be hosted
    def restartGame():
        if multiplayerMode:
            leaveRoom()
        resetGame(startSound=True)

    # the open question answered (its Yes or No button, Enter or Esc); True when the caller should yield (joined a room)
    def answerPrompt(accepted):
        nonlocal pendingPrompt, gameResult, firstVisitHelp, roomCode
        prompt, kind = pendingPrompt, pendingPrompt['kind']
        pendingPrompt = None
        if kind == 'undo':
            if accepted:
                # the opponent's last move comes back, and our reply after it
                takeBackMoveOf('b' if ourColor() == 'w' else 'w')
                publishChange('undo')
            else:
                sendOnline({'type': 'undo_declined'})
        elif kind == 'draw':
            if accepted:
                gameResult = ('Draw by agreement', '1/2-1/2')
                publishChange('draw')
            else:
                sendOnline({'type': 'draw_declined'})
        elif kind == 'localDraw':
            if accepted:
                gameResult = ('Draw by agreement', '1/2-1/2')
            else:
                showStatus("Draw declined")
        elif kind == 'resign' and accepted and not gameOver:
            gameResult = resignationResult(myColor())
            if multiplayerMode and networkConnected:
                publishChange('resign')
        elif kind == 'restart' and accepted:
            if prompt.get('action'):
                prompt['action']()
            else:
                restartGame()
        elif kind == 'joinInvite' and accepted:  # opened from an invite link
            # How to play would cover the game just joined: it waits for a later visit (not seen)
            firstVisitHelp = False
            roomCode = prompt['room']
            connectOnline('client')
            return True
        return False

    # asks first when that would throw away a game in progress or leave an online room
    def askToRestart():
        nonlocal pendingPrompt
        if currentModeIndex in PUZZLE_MODES:
            restartPuzzle()
        elif multiplayerMode and networkConnected:
            pendingPrompt = {'kind': 'restart', 'text': "Leave this room?", 'yes': "Leave", 'no': "Stay",
                             'confirm': True}
        elif gs.moveLog and not gameOver:
            pendingPrompt = {'kind': 'restart', 'text': "Start a new game?", 'yes': "Restart", 'no': "Cancel",
                             'confirm': True}
        else:
            restartGame()

    # both clocks full for a new game of timeControl
    def startClocks():
        nonlocal clocks, clockHistory
        startMs = timeControl[0] * 1000 if timeControl else 0
        clocks = {'w': startMs, 'b': startMs}
        clockHistory = [dict(clocks)]

    # clocks run from the first move until the game ends
    def clockRunning():
        return (timeControl is not None and not gameOver and gameResult is None and len(gs.moveLog) > 0
                and (currentModeIndex != 2 or networkConnected))

    # the side to move pays for the time since the last charge
    def chargeClock():
        nonlocal lastClockTick
        now = p.time.get_ticks()
        if clockRunning():
            clocks['w' if gs.whiteToMove else 'b'] -= now - lastClockTick
        lastClockTick = now

    # side ran out of time: the game ends (and online, both sides hear of it)
    def flagFall(side):
        nonlocal gameResult, pendingPrompt
        clocks[side] = 0
        gameResult = timeoutResult(gs, side)
        pendingPrompt = None
        if multiplayerMode and networkConnected:
            # both sides usually see the flag fall and send the same result; if the flagged
            # player had moved in time, their newer move state replaces this one
            publishChange('timeout')

    # every move of the game (player, AI, opponent or loaded) goes through here
    # a piece the player is dragging stays in hand (picked up for a premove, it can be dropped as a move once the
    # opponent has moved); the frame's canDrag check lets go of it if it was captured
    def playMove(move, sound=True):
        nonlocal validMoves, hintMove, moveLogScroll, kingFlash
        lookedBack = reviewPly is not None
        clearReview()  # also returns from looking back
        clearAnnotations()
        dropHintExtras()
        kingFlash = None
        chargeClock()
        mover = move.pieceMoved[0]
        validMoves = gs.makeMoveWithSan(move, validMoves)
        if timeControl is not None:
            clocks[mover] += timeControl[1] * 1000
        del clockHistory[len(gs.moveLog):]
        clockHistory.append(dict(clocks))
        updatePositionHistory(gs, positionHistory)
        hintMove = None
        if lookedBack or moveLogScroll <= 0:
            moveLogScroll = 0  # the newest moves stay in view (and the list returns there after looking back)
        elif len(gs.moveLog) % 2 == 1:
            moveLogScroll += 1  # a new row: the rows the player scrolled back to stay where they are
        if sound:
            playSound(moveSoundName(move))
        if len(gs.moveLog) <= 16:
            opening = chessAi.detectOpening(gs)
            if opening:
                showStatus(opening, 3500)

    # undo plies and restore everything tied to them
    def takeBack(plies):
        nonlocal moveMade, animate, gameOver, moveUndone, squareSelected, playerClicks
        nonlocal gameResult, hintMove, hintState, clocks, lastClockTick, gameSaved, resultCardHidden, drag, kingFlash
        nonlocal premove, pendingPrompt
        clearReview()
        clearAnnotations()
        dropHintExtras()
        if pendingPrompt and pendingPrompt['kind'] in ('draw', 'localDraw', 'resign'):
            pendingPrompt = None  # an offer or a resignation about a position that's gone
        drag = None
        kingFlash = None
        premove = None  # it was chosen for a position that's gone
        stopAI()
        resultCardHidden = False  # when the game ends again, its result shows again
        gameSaved = False  # if the game is finished again, its saved copy is updated
        for _ in range(plies):
            gs.undoMove()
        updatePositionHistory(gs, positionHistory)
        del clockHistory[len(gs.moveLog) + 1:]
        clocks = dict(clockHistory[-1])
        lastClockTick = p.time.get_ticks()
        moveMade = True
        animate = False
        gameOver = False
        moveUndone = True
        squareSelected = ()
        playerClicks = []
        gameResult = None
        hintMove = None
        hintState = None

    # takes back the last move of color, and the reply after it, so it's color's turn again
    # returns False when color hasn't moved yet
    def takeBackMoveOf(color):
        plies = 0
        for move in reversed(gs.moveLog):
            plies += 1
            if move.pieceMoved[0] == color:
                takeBack(plies)
                return True
        return False

    # Undo button / z key outside online play
    def playerUndo():
        if currentModeIndex in PUZZLE_MODES:
            return
        if currentModeIndex == 0:
            # take back the AI's reply too, so it's the player's turn again
            takeBackMoveOf('w' if playerWhiteHuman else 'b')
        elif gs.moveLog:
            takeBack(1)

    def sendOnline(message):
        """Sends a message to the room; False when it was held back."""
        nonlocal lastMessageSent
        now = p.time.get_ticks()
        # ntfy.sh free tier rate-limits to roughly 1 message per 5 s; moves and game-changing events are
        # always sent, but low-priority messages (a ping, a state re-sent as a heartbeat or a sync reply) are
        # held back when we sent something very recently, to avoid a burst of requests that triggers a 429
        mtype = message.get('type', '')
        lowPriority = mtype == 'ping' or (mtype == 'state' and message.get('reason') in ('heartbeat', 'sync'))
        if lowPriority and now - lastMessageSent < SEND_MIN_MS:
            return False
        lastMessageSent = now
        message.update({'game': onlineGame, 'version': onlineVersion, 'role': multiplayerRole, 'sender': myPlayerId})
        if account.signedIn:  # lets the opponent show our name and report the result for ratings
            message['player'] = {'uid': account.profile['id'], 'name': account.username,
                                 'rating': account.profile['rating']}
        asyncio.ensure_future(net.send(message))
        return True

    # the whole game, so a player who missed messages or rejoined can rebuild it. A heartbeat or sync reply held
    # back by SEND_MIN_MS is owed, not dropped (a sync_request is asked only once): the frame sends it later
    def sendState(reason):
        nonlocal lastStateSent, stateOwed, heartbeatSent
        sent = sendOnline({
            'type': 'state',
            'reason': reason,
            'gid': onlineGameId,
            'moves': " ".join(move.getCode() for move in gs.moveLog),
            'tc': list(timeControl) if timeControl else None,
            'clocks': dict(clocks) if timeControl else None,
            'result': list(gameResult) if gameResult else None,
            'hw': hostWhite,
        })
        if sent:
            lastStateSent = p.time.get_ticks()
            stateOwed = None
            heartbeatSent = heartbeatSent or reason == 'heartbeat'
        elif stateOwed is None:
            stateOwed = (reason, p.time.get_ticks())

    # our state for a player who is behind, at most once per SYNC_REPLY_MS (now: ticks)
    def replySync(now):
        nonlocal lastSyncReply
        if now - lastSyncReply > SYNC_REPLY_MS:
            sendState('sync')
            lastSyncReply = now

    # after every local change to an online game
    def publishChange(reason):
        nonlocal onlineVersion
        onlineVersion += 1
        sendState(reason)

    # online, Undo asks the opponent; their undo may come until they answer
    def askUndo():
        nonlocal undoAsked
        sendOnline({'type': 'undo_request'})
        undoAsked = True
        showStatus("Undo request sent")

    # a quick chat message (an index into QUICK_CHAT), shown by our own strip too
    def sendChat(index):
        nonlocal lastChatSent
        lastChatSent = p.time.get_ticks()
        sendOnline({'type': 'chat', 'id': index})
        chatBubbles[myColor()] = (QUICK_CHAT[index], lastChatSent)

    # Copy link: the host's invite link goes on the clipboard (on desktop it points at the public site)
    def copyInviteLink():
        nonlocal copyPending
        copyPending = None
        copied = browser.copyText(inviteUrl(browser.siteUrl(), roomCode))
        if copied is None:  # the browser answers later (copyResult, polled each frame)
            copyPending = (p.time.get_ticks(), roomCode)
        else:
            showCopyResult(copied, roomCode)

    def showCopyResult(copied, code):
        if copied:
            showStatus("Invite link copied: send it to your friend")
        else:
            showStatus("Couldn't copy the link: share the room code %s" % code, 6000)

    def newOnlineGameId():
        return "".join(random.choices(string.ascii_letters + string.digits, k=12))

    def startOnlineGame(swapColors=False):  # a new game in the same room, keeping the time control
        nonlocal onlineGame, onlineVersion, onlineGameId, timeControl, hostWhite
        keptTimeControl = timeControl
        resetGame(startSound=True)
        if swapColors:  # a rematch: each plays the other color
            hostWhite = not hostWhite
            showStatus("Rematch: you play " + ("White" if ourColor() == 'w' else "Black"))
            rememberSide()
        onlineGame += 1
        onlineVersion = 0
        onlineGameId = newOnlineGameId()
        timeControl = keptTimeControl
        startClocks()
        sendState('new_game')

    def connectOnline(role):
        nonlocal multiplayerRole, networkConnected, onlineGame, onlineVersion, onlineGameId, savedSession, lastStateHeard
        nonlocal opponentInfo, opponentSeen, caughtUp, chatOpen, joinId, joinedAt, connectedAt, hostWhite, adoptedOnce
        nonlocal joinAdopted, stateOwed
        multiplayerRole = role
        stateOwed = None  # it was for the last room
        hostWhite = True
        adoptedOnce = False
        joinAdopted = None
        opponentInfo = None
        opponentSeen = None
        caughtUp = False
        chatOpen = False
        chatBubbles.clear()  # they belonged to the last room
        net.set_topic(roomCode)
        print(f"DEBUG: I am {role.upper()}. Full Network Topic: [{net.topic}]")
        networkConnected = True
        resetGame(startSound=True)
        onlineGame = 0
        onlineVersion = 0
        onlineGameId = newOnlineGameId()  # replaced by the opponent's when we catch up with their game
        lastStateHeard = p.time.get_ticks()
        net.save_session(roomCode, role)
        savedSession = {'room': roomCode, 'role': role, 'color': 'w' if role == 'host' else 'b'}
        # the opponent answers with the current game, so a rejoining player catches up; it comes back to us after
        # the room's history (joinedAt)
        joinId, joinedAt, connectedAt = newOnlineGameId(), None, p.time.get_ticks()
        sendOnline({'type': 'sync_request', 'join': joinId})

    # rebuilds the game from a newer state: undo back to the common moves, then play the rest
    # judgeState has found the state fine. joining: nothing of ours to keep, so the game is taken as it is; once the
    # game is going, the colors, the time control and the game id belong to a new game, and the opponent's clock
    # may only be what it could be
    def adoptState(state, joining=False):
        nonlocal onlineGame, onlineVersion, onlineGameId, timeControl, clocks, gameResult, moveMade, animate
        nonlocal lastClockTick, pendingPrompt, squareSelected, playerClicks, caughtUp, hostWhite, validMoves
        nonlocal adoptedOnce, undoAsked, drawOffered, joinAdopted
        codes = str(state.get('moves') or "").split()
        newGame = state['game'] != onlineGame
        trusted = newGame or joining or (not codes and not gs.moveLog)
        swapped = trusted and (state.get('hw') is not False) != hostWhite
        if trusted:
            hostWhite = state.get('hw') is not False  # older games had the host as White
            if swapped:
                rememberSide()
        adoptedOnce = True
        if newGame:
            # the opponent started the next game; catching up after joining isn't a start (joining already was one)
            resetGame(startSound=not codes and caughtUp)
        caughtUp = True
        mine = [move.getCode() for move in gs.moveLog]
        common = 0
        while common < min(len(mine), len(codes)) and mine[common] == codes[common]:
            common += 1
        undone = len(mine) - common
        if undone:
            takeBack(undone)
            validMoves = gs.getValidMoves()  # takeBack leaves the old ones, and the moves below are played from these
            undoAsked = False

        tc = state.get('tc')
        if trusted:
            timeControl = (int(tc[0]), int(tc[1])) if isinstance(tc, list) and len(tc) == 2 else None
        added = 0
        for code in codes[common:]:
            move = gs.findMoveByCode(code, validMoves)
            if move is None:
                print(f"Main: State has an illegal move {code}, stopping there")
                break
            playMove(move, sound=(common + added == len(codes) - 1))  # one sound, for the last move
            added += 1

        stateClocks = state.get('clocks')
        if timeControl is not None and isinstance(stateClocks, dict):
            if trusted:
                clocks = {'w': int(stateClocks.get('w', 0)), 'b': int(stateClocks.get('b', 0))}
                if joining:  # a rejoin: the game went on since the state was sent, at the side to move's cost
                    clocks = clocksAfterWait(clocks, codes, state.get('_time'), net.server_time, state.get('result'))
            else:  # our own clock is ours, and the opponent's can't have grown by more than their increment
                opponent = 'b' if ourColor() == 'w' else 'w'
                cap = clocks[opponent] + timeControl[1] * 1000 + CLOCK_SLACK_MS
                clocks = {ourColor(): clocks[ourColor()], opponent: min(int(stateClocks.get(opponent, 0)), cap)}
            clockHistory[-1] = dict(clocks)
        lastClockTick = p.time.get_ticks()
        result = state.get('result')
        gameResult = (str(result[0]), str(result[1])) if isinstance(result, list) and len(result) == 2 else None
        if gameResult is not None:
            drawOffered = False
        onlineGame = state['game']
        onlineVersion = state['version']
        if trusted:
            onlineGameId = str(state.get('gid') or "")[:32]
        if joining:
            joinAdopted = (onlineGame, onlineVersion)
        # a request raised about an earlier position is over once the game has moved on
        if pendingPrompt is not None and pendingPrompt.get('at') not in (None, (onlineGame, onlineVersion)):
            pendingPrompt = None

        moveMade = True
        animate = added == 1 and undone == 0 and not newGame  # the usual case: the opponent's move
        squareSelected = ()
        playerClicks = []
        if undone or newGame:
            pendingPrompt = None
        if newGame and not codes and swapped:
            showStatus("Rematch: you play " + ("White" if ourColor() == 'w' else "Black"))
        elif newGame and not codes:
            showStatus("New game started")
        elif state.get('reason') == 'undo':
            showStatus("Undo accepted")
        elif undone or added > 1 or (newGame and codes):
            showStatus("Caught up with the game (move %d)" % (len(gs.moveLog) // 2 + 1))

    # our color in an online game: the host plays White unless a rematch swapped the colors
    def ourColor():
        return 'w' if (multiplayerRole == 'host') == hostWhite else 'b'

    # Rejoin says which color we played last: a rematch changes it
    def rememberSide():
        if savedSession is not None and multiplayerRole is not None:
            savedSession['color'] = ourColor()
            net.save_session(roomCode, multiplayerRole, ourColor())

    def myColor():
        if currentModeIndex == 2:
            return ourColor()
        if currentModeIndex in (0,) + PUZZLE_MODES:
            return 'w' if playerWhiteHuman else 'b'
        return 'w' if gs.whiteToMove else 'b'  # local game: the side to move

    def playerName(color, forPgn=False):
        if currentModeIndex in PUZZLE_MODES and puzzle is not None:
            mistake = isinstance(puzzle['data'], mistakes.Mistake)  # the game's opponent, and no ratings
            if (color == 'w') == playerWhiteHuman:
                return "You" if mistake else "You (%d)" % puzzles.current()['rating']
            if mistake:
                return puzzle['data'].opponent or "Opponent"
            return "Puzzle (%d)" % puzzle['data'].rating
        if loadedNames.get(color) and currentModeIndex in (0, 1):
            return loadedNames[color]
        if currentModeIndex == 0:
            if (color == 'w') == playerWhiteHuman:
                if account.signedIn:
                    return account.username
                return "Player" if forPgn else "You"
            return "Computer (" + LEVEL_OPTIONS[chessAi.LEVEL] + ")"
        if currentModeIndex == 2 and networkConnected:
            # signed-in players are shown by name and rating
            if color == myColor():
                info = {'name': account.username, 'rating': account.profile['rating']} if account.signedIn else None
            else:
                info = opponentInfo
            if info:
                return info['name'] if forPgn else "%s (%d)" % (info['name'], info['rating'])
            if forPgn:
                return "Host" if color == 'w' else "Guest"
            return "You" if color == myColor() else "Opponent"
        return "White" if color == 'w' else "Black"

    # an online room nobody else has joined yet: no message from the opponent's role and no moves
    def opponentAbsent():
        return currentModeIndex == 2 and networkConnected and opponentSeen is None and not gs.moveLog

    # which controls can be clicked right now
    def controlStates():
        inProgress = not gameOver
        online = currentModeIndex == 2
        alone = opponentAbsent()
        arrows = {'first': shownPly() > 0, 'prev': shownPly() > 0, 'next': shownPly() < len(gs.moveLog),
                  'last': shownPly() < len(gs.moveLog)}
        if currentModeIndex in PUZZLE_MODES:
            # explain: one of the player's mistakes, once it was tried (or given up): it tells the best move
            return {'hint': puzzle is not None and not puzzle['done'] and humanTurn, 'skip': puzzle is not None,
                    'explain': (puzzle is not None and isinstance(puzzle['data'], mistakes.Mistake)
                                and (puzzle['failed'] or puzzle['done']) and puzzle.get('why') is None),
                    'undo': False, 'save': False, 'load': False, 'analyze': False, **arrows}
        return {
            'hint': (inProgress and humanTurn and (not online or networkConnected) and hintState is None
                     and hintsLeft() > 0),
            'resign': inProgress and (not online or networkConnected) and not alone,
            'draw': inProgress and (not online or networkConnected) and pendingPrompt is None and not alone,
            'undo': not online or (networkConnected and len(gs.moveLog) > 0 and pendingPrompt is None),
            'save': len(gs.moveLog) > 0,
            'load': not online,
            'join': len(roomCode) == ROOM_CODE_HOST_LENGTH,
            'chat': chatReady(p.time.get_ticks(), lastChatSent) and not alone,
            'analyze': analysis is None and len(gs.moveLog) > 0,
            'practice': bool(gameMistakes()),
            'explain': (analysis is not None and analysis['done'] and shownPly() > 0
                        and analysis.get('explainTask') is None),
            **arrows,
        }

    def shownPly():  # number of moves of the position on the board
        return len(gs.moveLog) if reviewPly is None else reviewPly

    def reasonDisabled(name):
        if currentModeIndex in PUZZLE_MODES:
            if name in ('undo', 'save', 'load'):
                return "Not in puzzles"
            if name in ('hint', 'skip') and puzzle is None:
                return "No mistakes to practise" if currentModeIndex == MISTAKES_MODE else "No puzzles found"
            if name == 'hint':
                return "The puzzle is solved" if puzzle is not None and puzzle['done'] else "Wait for your turn"
            if name == 'explain':
                if puzzle is None:
                    return "No mistakes to practise"
                return "The coach is thinking..." if puzzle.get('why') is not None else "Try the puzzle first"
        coachBusy = analysis is not None and analysis.get('explainTask') is not None
        return disabledReason(name, gameOver=gameOver, coachBusy=coachBusy, online=currentModeIndex == 2, connected=networkConnected,
                              humanTurn=humanTurn, hintsLeft=hintsLeft(), hintBusy=hintState is not None,
                              prompt=pendingPrompt is not None,
                              analysis=None if analysis is None else 'done' if analysis['done'] else 'running',
                              moves=len(gs.moveLog), atStart=shownPly() == 0, atEnd=shownPly() == len(gs.moveLog),
                              roomCode=roomCode if len(roomCode) == ROOM_CODE_HOST_LENGTH else '', chatWait=not chatReady(p.time.get_ticks(), lastChatSent),
                              alone=opponentAbsent())

    # what the pointer is over, topmost first: (id, tooltip text or None, clickable)
    # the id restarts the tooltip's delay when it changes; clickable gives the hand cursor
    def pointerTarget(pos, layout, states):
        if drag is not None and drag['active']:  # a hand holds the dragged piece, wherever it is
            return 'drag', None, True
        if thumbGrab is not None or (listPress is not None and listPress['active']):
            return 'scrolling', None, True  # and the scrolled list
        pos = windowPos(pos)  # in an open window's own coordinates
        if accountView:  # an open window takes all the pointing
            if accountThumb is not None or (accountPress is not None and accountPress['active']):
                return 'scrolling', None, True
            busy = accountBusy()
            for name, rect in reversed(list(accountRects().items())):  # later rects lie on top (Show on its field)
                if name not in ACCOUNT_AREAS and rect.collidepoint(pos):
                    if name.startswith('field:'):
                        return 'account:' + name, None, 'ibeam' if not busy else False
                    if name.startswith('row:') and accountView != 'games':
                        return None, None, False  # the leaderboard's rows only show
                    return 'account:' + name, None, not busy or name == 'close'
            if accountView == 'games' and scrollbarPart(accountListGeometry(), pos):
                return 'account:scrollbar', None, True
            return None, None, False
        if helpPage is not None:
            rects = helpLayout()
            for name, enabled in (('prev', helpPage > 0), ('close', True), ('next', helpPage < len(HELP_PAGES) - 1)):
                if rects[name].collidepoint(pos):
                    return 'help:' + name, None, enabled
            return None, None, False
        if settingsTab:
            return settingsPointer(settingsTab, pos)
        if openDropdown in layout:  # and so does an open dropdown (a click elsewhere only closes it)
            for i, optRect in enumerate(dropdownOptionRects(layout[openDropdown], len(dropdownLabels(openDropdown)))):
                if optRect.collidepoint(pos):
                    return 'option:%d' % i, None, True
            return None, None, False
        if menuOpen and 'menu' in layout:  # like a dropdown; disabled items say why
            for name, rect in menuItemRects(layout['menu']).items():
                if rect.collidepoint(pos):
                    if states.get(name, True):
                        return 'menu:' + name, tooltipText(name), True
                    return 'menu:' + name, reasonDisabled(name), False
            return ('menu', None, True) if layout['menu'].collidepoint(pos) else (None, None, False)
        if chatOpen and 'chat' in layout:  # and the quick chat's list
            for index, rect in chatItemRects(layout['chat']).items():
                if rect.collidepoint(pos):
                    return 'chat:%d' % index, None, True
            return ('chat', None, True) if layout['chat'].collidepoint(pos) else (None, None, False)
        if pendingPrompt:
            promptBox, acceptRect, declineRect = promptRects()
            for name, rect in (('yes', acceptRect), ('no', declineRect)):
                if rect.collidepoint(pos):
                    return 'prompt:' + name, None, True
            if promptBox.collidepoint(pos):  # nothing under the prompt can be clicked
                return None, None, False
        if gameOver and reviewPly is None and not resultCardHidden:
            rects = resultCardLayout(outcome[0], resultButtons())[2]
            for name in resultButtons():
                if rects[name].collidepoint(pos):
                    return 'result:' + name, None, True
        for name, rect in layout.items():
            if rect.collidepoint(pos):
                if name in ('roomInfo', 'puzzleInfo'):
                    return None, None, False
                if name == 'room':  # a text field: the I-beam, and its tooltip
                    return name, tooltipText(name), 'ibeam'
                if states.get(name, True):
                    return name, tooltipText(name, multiplayerMode and networkConnected, account.signedIn,
                                             currentModeIndex in PUZZLE_MODES,
                                             puzzle is not None and puzzle['done']), True
                return name, reasonDisabled(name), False
        if not onBoard(pos):  # the moves in the log show their position, during the game too
            if scrollbarPart(moveList, pos):
                return 'scrollbar', None, True
            ply = moveListPly(moveList, pos)
            if ply is not None:
                return 'ply:%d' % ply, None, True
        if onBoard(pos) and not gameOver and reviewPly is not None:
            return 'lookBack', None, True  # looking back: a click returns to the game
        if onBoard(pos) and not gameOver and reviewPly is None and (currentModeIndex != 2 or networkConnected):
            row, col = boardSquare(pos, flip_board)
            if humanTurn:
                # the player's own pieces that can move, and where the selected one can go
                movable = any(move.startRow == row and move.startCol == col for move in validMoves)
                target = ownPieceSelected(gs, squareSelected) and any(
                    (move.startRow, move.startCol) == squareSelected and move.endRow == row and move.endCol == col
                    for move in validMoves)
            elif premoveTurn():  # the same for a premove, and the premoved piece (a click cancels it)
                moves = premoveCandidates()
                movable = (any(move.startRow == row and move.startCol == col for move in moves)
                           or (premove is not None and premove[0] == (row, col)))
                target = squareSelected != () and any(
                    (move.startRow, move.startCol) == squareSelected and move.endRow == row and move.endCol == col
                    for move in moves)
            else:
                movable = target = False
            if movable or target:
                return 'square:%d%d' % (row, col), None, True
        return None, None, False

    def buildPgnText():  # returns (PGN text, result)
        outcome = getOutcome(gs, positionHistory, gameResult)
        result = outcome[1] if outcome else '*'
        headers = [("Event", "Casual game"), ("Site", "Chess-Playing-AI"), ("Date", time.strftime("%Y.%m.%d")),
                   ("Round", "-"), ("White", playerName('w', True)), ("Black", playerName('b', True)),
                   ("Result", result)]
        if timeControl:
            headers.append(("TimeControl", "%d+%d" % timeControl))
        return pgn.buildPgn(gs.moveLog, headers, result), result

    def savePgnFile():
        text, _ = buildPgnText()
        showStatus(pgn.savePgn(text, time.strftime("chess-%Y%m%d-%H%M%S.pgn")))

    def loadPgnText(text):
        nonlocal moveMade, moveUndone, clocks, clockHistory, gameResult, gameLoaded, endSoundPlayed, loadedNames
        headers, sans = pgn.parsePgn(text)
        if headers.get('SetUp') == '1' or 'FEN' in headers:
            showStatus("Games from a custom start position aren't supported")
            return
        resetGame()
        # the names the game was played under ("Computer (Very Hard)"), not today's settings
        loadedNames = {color: headers[tag].strip() for color, tag in (('w', 'White'), ('b', 'Black'))
                       if headers.get(tag, '').strip() not in ('', '?')}
        loaded = 0
        for san in sans:
            move = gs.findMoveBySan(san, validMoves)
            if move is None:
                break
            playMove(move, sound=False)
            loaded += 1
        if loaded < len(sans):
            showStatus("Stopped at move %d: can't play %s" % (loaded // 2 + 1, sans[loaded]), 5000)
        else:
            showStatus("Loaded %d moves" % loaded)
            # a game that ended by resignation or agreement is over too, so it can be reviewed (Undo resumes it)
            result = headers.get('Result')
            names = {'1-0': "White won", '0-1': "Black won", '1/2-1/2': "Draw"}
            if result in names and getOutcome(gs, positionHistory, None) is None:
                gameResult = (names[result] + " (PGN result)", result)
        # clocks start fresh from the loaded position
        clocks = dict(clockHistory[0])
        clockHistory = [dict(clocks) for _ in range(len(gs.moveLog) + 1)]
        moveMade = True
        moveUndone = True  # let the position show before the AI replies
        gameLoaded = True
        endSoundPlayed = getOutcome(gs, positionHistory, gameResult) is not None  # a finished game ends quietly

    # what a menu item does once it's chosen
    def menuAction(name):
        nonlocal helpPage, settingsTab, boardFlipped
        if name == 'save':
            savePgnFile()
        elif name == 'load':
            message = pgn.requestPgnLoad()
            if message:
                showStatus(message)
        elif name == 'flip':
            boardFlipped = not boardFlipped
        elif name == 'language':  # the next language of the list
            codes = [code for code, _ in i18n.LANGUAGES]
            code = codes[(codes.index(i18n.language()) + 1) % len(codes)]
            settings.put('language', code)
            applyLanguage(code)
            showStatus("Language: " + dict(i18n.LANGUAGES)[code])
        elif name == 'settings':
            settingsTab = lastSettingsTab
        elif name == 'help':
            helpPage = 0

    # --- moving with the mouse: two clicks or a drag, and the right button's marks and arrows

    # the player's move from start to end (the second click, or where a dragged piece was dropped), with the
    # promotion piece asked first; slide: animate it (a dropped piece is already there)
    # returns 'played', 'cancelled' (the promotion picker was closed), 'refused' (it would leave the king in
    # check: says so and flashes the king) or None (the piece can't go there at all)
    # promotion: the piece a promotion becomes without asking (a premove promotes to a queen)
    async def tryMove(start, end, slide=True, promotion=None):
        nonlocal squareSelected, playerClicks, moveMade, animate, kingFlash
        move = Move(start, end, gs.board)
        for candidate in validMoves:
            if move == candidate:
                if candidate.isPawnPromotion:
                    choice = promotion or await pawnPromotionPopup(boardSurface, candidate.pieceMoved[0],
                                                                   candidate.endRow, candidate.endCol, flip_board)
                    if choice is None:  # cancelled: the player picks another move
                        squareSelected = ()
                        playerClicks = []
                        return 'cancelled'
                    # the clocks stood still while the piece was chosen: the time it took is charged now, and a
                    # flag that fell meanwhile ends the game before the move (and its increment) could save it
                    chargeClock()
                    side = 'w' if gs.whiteToMove else 'b'
                    if clockRunning() and clocks[side] <= 0:
                        flagFall(side)
                        squareSelected = ()
                        playerClicks = []
                        return 'timeout'
                    candidate.promotionChoice = choice
                playMove(candidate)
                if multiplayerMode and networkConnected:
                    print(f"Main: Sending move {candidate.getCode()}")
                    publishChange('move')
                moveMade = True
                animate = slide
                squareSelected = ()
                playerClicks = []
                return 'played'
        reason = refusalReason(gs, start, end)
        if reason:
            showStatus(reason)
            kingFlash = (gs.whiteKinglocation if gs.whiteToMove else gs.blackKinglocation, p.time.get_ticks())
            return 'refused'
        return None

    # a press on square can pick its piece up: the player's own piece in the live position, on their turn or
    # (for a premove) while the opponent is to move
    def canDrag(square):
        if gameOver or reviewPly is not None or (currentModeIndex == 2 and not networkConnected):
            return False
        color = gs.board[square[0]][square[1]][0]
        if humanTurn:
            return color == ('w' if gs.whiteToMove else 'b')
        return bool(premoveTurn()) and color == myColor()

    # the dragged piece let go at pos: a legal move is played there (no slide), or during the opponent's turn
    # chosen as the premove; otherwise it goes back, still selected
    async def dropPiece(pos):
        nonlocal drag, squareSelected, playerClicks
        start = drag['square']
        drag = None
        if onBoard(pos):
            end = boardSquare(pos, flip_board)
            if end != start:
                if not humanTurn:
                    if premoveTurn() and setPremove(start, end):
                        return
                elif await tryMove(start, end, slide=False) in ('played', 'cancelled', 'timeout'):
                    return
        squareSelected = start
        playerClicks = [start]

    # --- premoves: while the opponent is to move, the player picks their next move; it's played when their turn comes

    # premoves can be chosen now: switched on, the opponent (the computer, or online the other player) to move
    def premoveTurn():
        return bool(settings.get('premoves') and not humanTurn and not gameOver and gameResult is None
                    and reviewPly is None and (currentModeIndex == 0 or (currentModeIndex == 2 and networkConnected)))

    # the moves a premove can be (premoveMoves), worked out once per position
    def premoveCandidates():
        key = (id(gs), len(gs.moveLog), gs.getPositionKey())
        if premoveCache['key'] != key:
            premoveCache['key'] = key
            premoveCache['moves'] = premoveMoves(gs)
        return premoveCache['moves']

    # makes start -> end the premove (replacing any other) when the piece could go there; returns whether it did
    def setPremove(start, end):
        nonlocal premove, squareSelected, playerClicks
        if not any((move.startRow, move.startCol) == start and (move.endRow, move.endCol) == end
                   for move in premoveCandidates()):
            return False
        premove = (start, end)
        squareSelected = ()
        playerClicks = []
        return True

    # a left click on square during the opponent's turn; returns 'set', 'cancelled', 'selected' or None
    def choosePremove(square):
        nonlocal squareSelected, playerClicks
        if premove is not None and premove[0] == square:  # the premoved piece again: cancels it
            cancelPremove()
            return 'cancelled'
        if squareSelected != () and squareSelected != square and setPremove(squareSelected, square):
            return 'set'
        if square != squareSelected and gs.board[square[0]][square[1]][0] == myColor():
            squareSelected = square
            playerClicks = [square]
            return 'selected'
        squareSelected = ()
        playerClicks = []
        return None

    # a premove, or a piece picked up for one, that Esc or the right button would cancel
    def premovePending():
        return premove is not None or (premoveTurn() and squareSelected != ())

    def cancelPremove():
        nonlocal premove, squareSelected, playerClicks
        premove = None
        if not humanTurn:
            squareSelected = ()
            playerClicks = []

    # the right button went down at location; returns True when it was taken (the rest of the click is skipped)
    # it first cancels a drag in progress, then a premove (then draws nothing); on the board it starts a mark or arrow
    def rightPress(location):
        nonlocal rightPressed
        rightPressed = None
        if drag is not None:
            cancelDrag(deselect=drag['active'])
            return True
        if onBoard(location) and premovePending():  # cancels the premove instead of drawing
            cancelPremove()
            return True
        if onBoard(location) and not (gameOver and reviewPly is None and not resultCardHidden):
            rightPressed = (boardSquare(location, flip_board), annotationColor(p.key.get_mods()))
            return True
        return False  # e.g. over the result card: a click like any other

    # released on the square it went down on: a ring there; on another square: an arrow between them
    def rightRelease(location):
        nonlocal rightPressed
        if rightPressed is None:
            return
        start, color = rightPressed
        rightPressed = None
        if not onBoard(location):
            return
        end = boardSquare(location, flip_board)
        if end == start:
            toggleAnnotation(boardRings, start, color)
        else:
            toggleAnnotation(boardArrows, (start, end), color)

    # --- account

    def startRequest(coroutine, onDone=None, onError=None, inWindow=True):
        nonlocal accountMessage
        accountRequests.append((asyncio.ensure_future(coroutine), onDone, onError, inWindow))
        if inWindow:
            accountMessage = "Please wait..."

    def accountBusy():
        return any(entry[3] for entry in accountRequests)

    def setAccountMessage(text, tone='error'):
        nonlocal accountMessage, accountTone
        accountMessage, accountTone = text, tone

    def openAccountView(view):
        nonlocal accountView, accountFocus, accountList, accountScroll, accountShowPassword, accountPress, accountThumb
        accountView = view
        setAccountMessage("")
        accountList = []
        accountScroll = 0
        accountPress = accountThumb = None
        accountShowPassword = False
        if view in ACCOUNT_FORMS:
            accountFocus = accountFieldNames(view)[0]
            if view == 'signin' and not accountFields['login'].value:
                accountFields['login'].setValue(accountFields['email'].value)  # e.g. right after registering
            if view == 'forgot' and not accountFields['email'].value and validEmail(accountFields['login'].value):
                accountFields['email'].setValue(accountFields['login'].value.strip())  # the email they signed in with
        elif view == 'profile':
            startRequest(account.loadStats())
        elif view == 'games':
            startRequest(account.listGames(), onDone=showAccountList)
        elif view == 'leaderboard':
            startRequest(account.leaderboard(), onDone=showAccountList)

    def showAccountList(rows):
        nonlocal accountList
        accountList = rows

    def accountListGeometry():
        return accountListLayout(accountView, len(accountList), accountScroll)

    # the window's layout as drawn (the profile's height follows its rows of results)
    def accountRects():
        return accountLayout(accountView, accountRowCount(accountView, account, accountList), accountScroll)

    # the open window's box, in the board-sized frame the windows are laid out in; None while none is open
    def windowBox():
        if accountView:
            return accountRects()['box']
        if helpPage is not None:
            return helpLayout()['box']
        if settingsTab:
            return SETTINGS_BOX
        return None

    # a canvas point in the open window's own coordinates (portrait shows the windows scaled up); else unchanged
    def windowPos(pos):
        box = windowBox()
        return pos if box is None else toWindow(pos, box)

    # the text field keys and pastes go to, if any: the focused account field, or the room box
    def focusedField():
        if accountView in ACCOUNT_FORMS:
            return None if accountBusy() else accountFields[accountFocus]
        if accountView or helpPage is not None or settingsTab:
            return None
        if inputBoxActive and currentModeIndex == 2 and not networkConnected:
            return roomField
        return None

    # the text fields a phone's on-screen keyboard can type into now, by id, where they are on the canvas
    def keyboardFields(panel):
        fields = {}
        if accountView in ACCOUNT_FORMS:
            rects, box = accountRects(), windowBox()
            for name in accountFieldNames(accountView):
                mode, caps, auto = KEYBOARD_KINDS[name]
                if name == 'password' and accountView in ('register', 'newPassword'):
                    auto = 'new-password'  # a new one: the phone offers to make and keep it
                fields['account:' + name] = keyboardSpec(fromWindow(rects['field:' + name], box), accountFields[name],
                                                         mode, caps, auto,
                                                         hidden=accountFields[name].password and not accountShowPassword)
        elif not (accountView or helpPage is not None or settingsTab):
            if 'room' in panel and currentModeIndex == 2 and not networkConnected:
                fields['room'] = keyboardSpec(panel['room'], roomField, *KEYBOARD_KINDS['room'])
        return fields

    # applies what was typed on the phone's keyboard to the field it was typed in (like typed or pasted text)
    def applyKeyboardInput():
        nonlocal kbAck, roomCode, inputBoxActive, accountFocus
        message = browser.keyboardTake()
        if not message:
            return
        kbAck = message.get('rev', kbAck)
        fieldId, value = str(message.get('id') or ""), message.get('value', "")
        if fieldId == 'room' and currentModeIndex == 2 and not networkConnected and not (
                accountView or helpPage is not None or settingsTab):
            inputBoxActive = True
            roomField.replace(value, message.get('caret'))
            roomCode = roomField.value
            if message.get('enter'):
                inputBoxActive = False  # as Enter does at a keyboard
        elif fieldId.startswith('account:') and accountView in ACCOUNT_FORMS and not accountBusy():
            name = fieldId[len('account:'):]
            if name in accountFieldNames(accountView):
                accountFocus = name
                if accountFields[name].replace(value, message.get('caret')) and accountTone == 'error':
                    setAccountMessage("")  # the error was about what they're now changing
                if message.get('enter'):
                    submitAccountForm()

    def submitAccountForm():
        password = accountFields['password'].value
        if accountView == 'signin':
            login = accountFields['login'].value.strip()
            if not login or not password:
                setAccountMessage("Enter your email or username and password")
                return
            startRequest(account.signIn(login, password), onDone=lambda _: signedIn())
        elif accountView == 'register':
            startRequest(account.register(accountFields['email'].value.strip(), password,
                                          accountFields['username'].value.strip()), onDone=registered)
        elif accountView == 'forgot':
            email = accountFields['email'].value.strip()
            if not validEmail(email):
                setAccountMessage("That doesn't look like an email address")
                return
            startRequest(account.recover(email, browser.siteUrl()),
                         onDone=lambda _: setAccountMessage(RESET_LINK_SENT, 'success'))
        elif accountView == 'newPassword':
            if len(password.strip()) < MIN_PASSWORD_LENGTH:
                setAccountMessage("Passwords need at least %d characters" % MIN_PASSWORD_LENGTH)
            elif resetLink is None:
                setAccountMessage("This reset link has expired, ask for a new one")
            else:
                startRequest(account.setPassword(resetLink['token'], password, resetLink['refresh']),
                             onDone=lambda _: passwordSaved())

    # the account window shows the outcome, unless the player closed it while the request ran (it stays closed)
    def signedIn():
        accountFields['password'].setValue("")
        if accountView is not None:
            openAccountView('profile')
        showStatus("Signed in as " + account.username)

    def registered(isSignedIn):
        accountFields['password'].setValue("")
        if isSignedIn:
            if accountView is not None:
                openAccountView('profile')
            showStatus("Welcome, " + account.username)
        elif accountView is not None:
            openAccountView('signin')
            setAccountMessage("Check your email to confirm the account, then sign in", 'success')
        else:
            showStatus("Check your email to confirm the account, then sign in", 8000)

    # the new password from a reset link is saved: the link's sign-in is kept
    def passwordSaved():
        nonlocal resetLink
        resetLink = None
        accountFields['password'].setValue("")
        if account.signedIn:
            openAccountView('profile')
            showStatus("Password changed. Signed in as " + account.username)
        else:
            openAccountView('signin')
            setAccountMessage("Password changed. Sign in with the new password", 'success')

    def openSavedGame(row):
        if currentModeIndex == 2:
            setAccountMessage("Leave online play to open a saved game")
            return

        def opened(text):
            nonlocal accountView, currentModeIndex
            accountView = None
            if currentModeIndex in PUZZLE_MODES:  # a game, not a puzzle: against the computer or two players here
                currentModeIndex = 0 if row.get('mode') == 'ai' else 1
            loadPgnText(text)
        startRequest(account.loadGame(row['id']), onDone=opened)

    def handleAccountClick(location):
        nonlocal accountView, accountFocus, accountShowPassword, accountScroll, accountPress, accountThumb
        rects = accountRects()
        clicked = None
        for name, rect in rects.items():
            if name not in ACCOUNT_AREAS and rect.collidepoint(location):
                clicked = name
        if accountBusy() and clicked != 'close':
            return
        if accountView == 'games' and 'list' in rects and rects['list'].collidepoint(location):
            # the saved games: the scrollbar, or a press that opens a game when let go (a drag scrolls)
            listLayout = accountListGeometry()
            part = scrollbarPart(listLayout, location)
            if part == 'thumb':
                accountThumb = location[1] - listLayout['thumb'].y
            elif part:
                accountScroll = listLayout['scroll'] + (-1 if part == 'before' else 1) * listLayout['visible']
            else:
                accountPress = {'pos': location, 'scroll': listLayout['scroll'], 'active': False}
            return
        if clicked is None:
            return
        if clicked.startswith('field:'):
            accountFocus = clicked[len('field:'):]
            placeCaret(accountFields[accountFocus], rects[clicked], location[0], accountShowPassword)
        elif clicked == 'toggle:password':
            accountShowPassword = not accountShowPassword
        elif clicked == 'submit':
            submitAccountForm()
        elif clicked == 'switch':
            openAccountView({'signin': 'register', 'register': 'signin', 'forgot': 'signin',
                             'newPassword': 'forgot'}[accountView])
        elif clicked in ('games', 'leaderboard', 'forgot'):
            openAccountView(clicked)
        elif clicked == 'back':
            openAccountView('profile')
        elif clicked == 'signOut':
            account.signOut()
            openAccountView('signin')
            showStatus("Signed out")
        elif clicked == 'close':
            accountView = None

    def handleAccountKey(e):
        nonlocal accountView, accountFocus, accountScroll
        if e.key == p.K_ESCAPE:
            accountView = None
            return
        if accountView == 'games':  # the keys scroll the saved games
            steps = {p.K_UP: -1, p.K_DOWN: 1, p.K_PAGEUP: -ACCOUNT_LIST_ROWS['games'],
                     p.K_PAGEDOWN: ACCOUNT_LIST_ROWS['games'], p.K_HOME: -len(accountList), p.K_END: len(accountList)}
            if e.key in steps:
                accountScroll = accountListGeometry()['scroll'] + steps[e.key]
            return
        if accountView not in ACCOUNT_FORMS or accountBusy():
            return
        fields = accountFieldNames(accountView)
        if e.key == p.K_TAB:  # Shift+Tab goes back
            step = -1 if getattr(e, 'mod', 0) & p.KMOD_SHIFT else 1
            accountFocus = fields[(fields.index(accountFocus) + step) % len(fields)]
            accountFields[accountFocus].end()
        elif e.key in (p.K_RETURN, p.K_KP_ENTER):
            submitAccountForm()
        else:
            before = accountFields[accountFocus].value
            accountFields[accountFocus].handleKey(e, browser.clipboardText)
            if accountFields[accountFocus].value != before and accountTone == 'error':
                setAccountMessage("")  # the error was about what they're now changing

    # a finished game goes to the account; an online game's result is also reported for ratings
    def saveFinishedGame():
        nonlocal ratingReported, savingGame
        text, result = buildPgnText()
        mode = ['ai', 'local', 'online'][currentModeIndex]
        color = None if mode == 'local' else myColor()
        game = {'mode': mode, 'result': result, 'pgn': text, 'color': color,
                'ai_level': chessAi.LEVEL if mode == 'ai' else None,
                'opponent': playerName('b' if color == 'w' else 'w', True) if color else ""}
        if savedGameId is not None:
            game['id'] = savedGameId
        board = gs  # the game being saved: a new one (resetGame) is a new GameState
        earlier = savingGame[1] if savingGame is not None and savingGame[0] is board else None

        async def save():
            # finished again (after an undo) while this game's first save was on its way: wait for that one's id,
            # so this save updates the game instead of adding it twice
            if earlier is not None and 'id' not in game:
                try:
                    game['id'] = await earlier
                except Exception:  # that save failed: this one adds the game
                    pass
            return await account.saveGame(game)
        task = asyncio.ensure_future(save())
        savingGame = (board, task)

        def saved(gameId):
            nonlocal savedGameId
            if gs is board:  # not when a new game started meanwhile: its save would update this one
                savedGameId = gameId
            showStatus("Game saved to your account")
        startRequest(task, onDone=saved, inWindow=False,
                     onError=lambda message: showStatus("Couldn't save the game: " + message))

        # a game with a hint in it isn't rated (the opponent can't tell that we used one), so it's not reported
        if mode == 'online' and opponentInfo and result != '*' and not ratingReported and not hintUsedOnline:
            ratingReported = True
            mine, theirs = account.profile['id'], opponentInfo['uid']
            white, black = (mine, theirs) if color == 'w' else (theirs, mine)
            ratingBefore = account.profile['rating']

            def reported(outcome):
                rated, pending, reason = outcome
                if rated:
                    rating = account.profile['rating']
                    showStatus("Your rating: %d (%+d)" % (rating, rating - ratingBefore), 5000)
                elif pending:
                    showStatus("Result sent; ratings change when your opponent confirms it", 5000)
                elif reason == 'daily limit':
                    showStatus("Not rated: you already played 3 rated games against this player today", 5000)
            startRequest(account.reportOnline(white, black, onlineGameId, " ".join(m.getCode() for m in gs.moveLog),
                                              result),
                         onDone=reported, inWindow=False,
                         onError=lambda message: showStatus("Couldn't report the result: " + message))

    # the page was opened from a password reset email (browser): Supabase put a sign-in for it after the #. The
    # link leaves the address bar at once (kept in resetLink), so its tokens can't be copied or shown from there;
    # so does a new account's confirmation link (it signs in the same way)
    hashText = browser.locationHash()
    linkInfo = resetLinkFromHash(hashText)
    if linkInfo or hashHasSignIn(hashText):
        browser.clearLocationHash()
    if linkInfo and 'token' in linkInfo:
        resetLink = linkInfo
        openAccountView('newPassword')
    elif linkInfo:  # an expired or used link
        openAccountView('signin')
        setAccountMessage(linkInfo['error'])

    # the page was opened from an invite link (browser): online setup with the room filled in, and a Join prompt;
    # the link's ?room= leaves the address bar, so a reload doesn't ask again
    invited = browser.queryParam('room')
    if invited is not None:
        browser.removeQueryParam('room')
        invitedCode = roomCodeFromText(invited)
        if invitedCode:
            currentModeIndex = 2
            multiplayerMode = True
            resetGame()
            roomCode = invitedRoom = invitedCode
            pendingPrompt = {'kind': 'joinInvite', 'text': "Join room %s as Black?" % invitedCode, 'yes': "Join",
                             'no': "Cancel", 'room': invitedCode}

    # the first visit opens How to play, but not over a password reset (skipped until a later visit) or an invite
    # link's Join prompt (it waits until that is answered, and after Join it waits for a later visit); closing it in any
    # way marks it seen
    firstVisitHelp = not settings.get('seenHelp') and not linkInfo
    helpWasOpen = False

    while running:
        if helpPage is not None:  # opened by hand while the first visit's waited: it doesn't open again
            firstVisitHelp = False
        if firstVisitHelp and not (pendingPrompt and pendingPrompt['kind'] == 'joinInvite') and not accountView:
            firstVisitHelp = False
            helpPage = 0
        if helpWasOpen and helpPage is None:
            settings.put('seenHelp', True)
        helpWasOpen = helpPage is not None

        # browser: the window turned (portrait <-> landscape), so the game lays itself out again for its new shape;
        # the game goes on, and only what was held or open on the old layout lets go (a turn within portrait keeps
        # the canvas: the page fits it to the window)
        if p.time.get_ticks() - lastLayoutCheck >= LAYOUT_CHECK_MS:
            lastLayoutCheck = p.time.get_ticks()
            kind, height = layoutFor(browser.viewportSize())
            if kind != uikit.LAYOUT.kind:
                setLayout(kind, height)
                screen = openWindow(uikit.LAYOUT.size)
                refitCanvas()
                boardSurface = screen.subsurface(uikit.LAYOUT.board)
                drag = listPress = thumbGrab = accountPress = accountThumb = openDropdown = rightPressed = None
                graphHeld = menuOpen = chatOpen = False

        if multiplayerMode and networkConnected:
            now = p.time.get_ticks()
            opponentRole = 'client' if multiplayerRole == 'host' else 'host'
            incoming = net.get_messages()
            if joinedAt is None:  # our sync_request came back: everything before it was the room's history
                for msg in incoming:
                    if (msg.get('sender') == myPlayerId and msg.get('join') == joinId
                            and isinstance(msg.get('_time'), (int, float))):
                        joinedAt = msg['_time']
                if joinedAt is None and now - connectedAt > JOIN_ECHO_MS:
                    joinedAt = net.server_time
            messages = [msg for msg in incoming if msg.get('sender') != myPlayerId]
            for msg in messages:
                # someone else with our role, now (not a replay of our own earlier visit): their games would never
                # match ours (judgeState only believes the opponent's side)
                if (msg.get('role') == multiplayerRole and joinedAt is not None and isinstance(msg.get('_time'), (int, float))
                        and msg['_time'] >= joinedAt and net.server_time - msg['_time'] <= CHAT_FRESH_SECONDS
                        and now - lastDuplicateWarning > DUPLICATE_WARNING_MS):
                    lastDuplicateWarning = now
                    showStatus("Someone else is in this room as the host: your games won't match"
                               if multiplayerRole == 'host' else
                               "Someone else is in this room as the guest: your games won't match", 6000)
                print(f"Main: Received message type='{msg.get('type')}' from {msg.get('role')} sender={msg.get('sender', '???')}")
                if msg.get('role') == opponentRole and msg.get('_time') is not None:
                    opponentSeen = max(opponentSeen or 0, msg['_time'])  # server time of their latest message
                if msg.get('role') == opponentRole:
                    opponentInfo = onlinePlayerInfo(msg.get('player')) or opponentInfo

            # game states: a replay after joining can deliver many, so only the newest one is used. The room is
            # public: a state counts only when it comes from the opponent's side and judgeState finds it a step the
            # opponent can really have taken
            # (the room's history can arrive over several frames: a state from it still counts as joining while
            # nothing of ours has changed since the last one, or an early one would shut out the later ones)
            nothingTaken = not adoptedOnce and not gs.moveLog and onlineVersion == 0
            unchanged = joinAdopted == (onlineGame, onlineVersion)
            view = {'game': onlineGame, 'moves': [move.getCode() for move in gs.moveLog], 'result': gameResult,
                    'color': ourColor(), 'joining': nothingTaken, 'undoAsked': undoAsked, 'drawOffered': drawOffered,
                    'clocks': clocks}
            joining = nothingTaken
            newest = None
            candidates = sorted((msg for msg in messages
                                 if msg.get('type') == 'state' and msg.get('role') == opponentRole
                                 and isinstance(msg.get('game'), int) and isinstance(msg.get('version'), int)
                                 and wellFormedState(msg)),
                                key=lambda msg: (msg['game'], msg['version']), reverse=True)
            for msg in candidates:
                if (msg['game'], msg['version']) < (onlineGame, onlineVersion):
                    newest = msg  # older than ours: they are behind
                    joining = False
                    break
                view['joining'] = joiningState(nothingTaken, unchanged, joinedAt, msg.get('_time'))
                problem = judgeState(msg, view)
                if problem is None:
                    newest = msg
                    joining = view['joining']
                    break
                print("Main: Ignoring a state that %s" % problem)
            if newest is not None:
                theirs = (newest['game'], newest['version'])
                mine = (onlineGame, onlineVersion)
                sameGame = (str(newest.get('gid') or "")[:32] == onlineGameId
                            and str(newest.get('moves') or "") == " ".join(move.getCode() for move in gs.moveLog)
                            and (newest.get('result') or None) == (list(gameResult) if gameResult else None)
                            and (newest.get('tc') or None) == (list(timeControl) if timeControl else None))
                # our time-out against them is undone by their move, whoever is the host
                theirMoveBeatsOurFlag = (timeoutLoser(gameResult) == ('b' if ourColor() == 'w' else 'w')
                                         and len(str(newest.get('moves') or "").split()) > len(gs.moveLog))
                if theirs > mine or (theirs == mine and not sameGame
                                     and (multiplayerRole == 'client' or theirMoveBeatsOurFlag)):
                    # newer, or the same version told differently: the host's account wins
                    adoptState(newest, joining)
                    lastStateHeard = now
                elif theirs == mine and sameGame:
                    lastStateHeard = now
                else:
                    # they are behind (a message was lost, or they rejoined), or told our version differently and
                    # ours wins: send them the game
                    replySync(now)

            # requests and offers only count when they come from the opponent about the current position,
            # which also skips stale ones replayed after joining
            for msg in messages:
                mtype = msg.get('type')
                if mtype == 'sync_request':
                    replySync(now)
                    continue
                if mtype == 'chat':  # any time in the room, but only fresh ones from the opponent
                    index = incomingChat(msg, opponentRole, net.server_time, joinedAt)
                    if index is not None:
                        chatBubbles['b' if ourColor() == 'w' else 'w'] = (QUICK_CHAT[index], now)
                    continue
                current = (msg.get('role') == opponentRole and msg.get('game') == onlineGame
                           and msg.get('version') == onlineVersion)
                if not current or not sentAfterJoin(joinedAt, msg.get('_time')):
                    continue  # (a request from the room's history is stale: the game has gone on since)
                if mtype == 'undo_request':
                    pendingPrompt = {'kind': 'undo', 'text': "Opponent requested an undo",
                                     'at': (onlineGame, onlineVersion)}
                elif mtype == 'undo_declined':
                    undoAsked = False
                    showStatus("Opponent declined the undo")
                elif mtype == 'draw_offer':
                    if gameResult is None:
                        pendingPrompt = {'kind': 'draw', 'text': "Opponent offers a draw",
                                         'at': (onlineGame, onlineVersion)}
                elif mtype == 'draw_declined':
                    drawOffered = False
                    showStatus("Opponent declined the draw")
            # the room's history has been heard: a state adopted from now on is the game going on (a new game
            # the opponent starts plays its sound)
            if joinedAt is not None:
                caughtUp = True

        humanTurn = (gs.whiteToMove and playerWhiteHuman) or (
            not gs.whiteToMove and playerBlackHuman)
        if multiplayerMode and networkConnected:
            humanTurn = gs.whiteToMove == (ourColor() == 'w')
        if currentModeIndex in PUZZLE_MODES:  # not while the opponent's answer, a wrong move's undo or a judging is due
            humanTurn = (puzzle is not None and not puzzle['done'] and puzzle['wait'] is None and humanTurn)
        # Black at the bottom for the online guest, and when playing Black against the AI
        flip_board = (multiplayerMode and networkConnected and ourColor() == 'b') or \
            (currentModeIndex in (0,) + PUZZLE_MODES and playerBlackHuman and not playerWhiteHuman)
        flip_board = flip_board != boardFlipped  # Flip board (F) turns it around from there
        canRejoin = currentModeIndex == 2 and not networkConnected and savedSession is not None
        guest = currentModeIndex == 2 and networkConnected and multiplayerRole == 'client'  # no Copy link

        # "Your move": the opponent moved while the player is away (a hidden tab, or another window in front);
        # the title says so until they're back or the turn passes
        away = browser.pageHidden() if browser.inBrowser() else not windowFocused
        playable = humanTurn and not (currentModeIndex == 2 and not networkConnected)
        # a premove answers for the player later in this frame; if it is dropped, the next frame calls them
        premoveDue = premove is not None and playable
        if (not premoveDue and turnArrived(currentModeIndex, playable, movesSeen, len(gs.moveLog), gameOver)
                and away and not yourMoveAlert):
            yourMoveAlert = True
            browser.setTitle(i18n.tr(YOUR_MOVE_TITLE))
            playSound('notify')
        elif yourMoveAlert and (not away or not humanTurn or gameOver):
            yourMoveAlert = False
            browser.setTitle(i18n.tr(GAME_TITLE))
        if not premoveDue:
            movesSeen = len(gs.moveLog)

        # online: while waiting for the opponent (or after the game), keep re-sending our state so a
        # lost message can't leave both players waiting for each other
        if multiplayerMode and networkConnected:
            if max(lastStateSent, lastStateHeard) > lastHeartbeat:
                quietHeartbeats = 0  # a change of ours, or an answer: back to the quick pace
            interval = heartbeatInterval(quietHeartbeats, gameOver)
            if stateOwed is not None and p.time.get_ticks() - lastMessageSent >= SEND_MIN_MS:
                if lastStateSent > stateOwed[1]:
                    stateOwed = None  # a state went out since: it says the same
                else:
                    sendState(stateOwed[0])
            if (stateOwed is None and (gameOver or not humanTurn)
                    and p.time.get_ticks() - max(lastStateSent, lastStateHeard) > interval):
                sendState('heartbeat')
            if heartbeatSent:  # counted when it really goes out, so a held-back one doesn't count as a change
                heartbeatSent = False
                lastHeartbeat = lastStateSent
                quietHeartbeats += 1
            # a player who has sent nothing for a while (say, thinking about a move) says they're still here,
            # so the opponent can tell them apart from a player who left
            if p.time.get_ticks() - lastMessageSent > PRESENCE_MS:
                sendOnline({'type': 'ping'})

        # a drag ends when the position can't be played any more (the game ended, a window opened, ...)
        if drag is not None and (not canDrag(drag['square']) or menuOpen or chatOpen or openDropdown or accountView
                                 or helpPage is not None or settingsTab):
            drag = None
        # and an open dropdown, the menu or the chat list closes when a window opens (H or F1 opens How to play)
        if accountView or helpPage is not None or settingsTab:
            openDropdown, menuOpen, chatOpen = None, False, False
        if kingFlash is not None and p.time.get_ticks() - kingFlash[1] > KING_FLASH_MS:
            kingFlash = None

        if roomField.value != roomCode:  # the room changed elsewhere (Host, Rejoin, another mode)
            roomField.setValue(roomCode)
        if copyPending is not None:  # the browser's answer to Copy link (no answer in time counts as a failure)
            copied = browser.copyResult()
            if copied is not None or p.time.get_ticks() - copyPending[0] > COPY_WAIT_MS:
                showCopyResult(bool(copied), copyPending[1])
                copyPending = None
        # in the browser a paste (Ctrl+V) arrives as the page's paste event; desktop reads the clipboard in handleKey
        if kbOn:
            applyKeyboardInput()
        pasted = browser.takePastedText()
        if pasted and focusedField() is not None:
            focusedField().paste(pasted)
            roomCode = roomField.value

        clickedNow = False  # a click in this frame
        for e in p.event.get():
            if e.type in (p.MOUSEBUTTONDOWN, p.MOUSEBUTTONUP) and e.button == 1:
                MOUSE_HELD[0] = e.type == p.MOUSEBUTTONDOWN  # buttons look pressed while it's held
            if e.type == p.MOUSEBUTTONDOWN:
                tooltipHidden = clickedNow = True  # a click hides the tooltip until the pointer moves to something else
            if e.type == p.QUIT:
                running = False
            elif e.type == WINDOW_FOCUS_LOST:
                windowFocused = False
            elif e.type == WINDOW_FOCUS_GAINED:
                windowFocused = True
            # Mouse Handler
            elif e.type == p.MOUSEWHEEL:
                if accountView:  # the window's list scrolls (wheel up: newer games, at the top)
                    if accountView == 'games':
                        accountScroll = accountListGeometry()['scroll'] - e.y * ACCOUNT_LIST_WHEEL
                elif not onBoard(pointerPos()):
                    moveLogScroll += e.y  # wheel up scrolls back through older moves
            elif e.type == p.MOUSEMOTION:
                pos = p.mouse.get_pos()
                if not getattr(e, 'buttons', (1,))[0]:  # let go where we didn't hear it (outside the window)
                    listPress, thumbGrab, graphHeld = None, None, False
                    accountPress = accountThumb = None
                if accountThumb is not None:  # the saved games, like the move list below (in the window's coordinates)
                    accountScroll = firstRowForThumb(accountListGeometry(), windowPos(pos)[1] - accountThumb)
                elif accountPress is not None:
                    dy = windowPos(pos)[1] - accountPress['pos'][1]
                    if (not accountPress['active']
                            and math.hypot(windowPos(pos)[0] - accountPress['pos'][0], dy) > DRAG_THRESHOLD):
                        accountPress['active'] = True
                    if accountPress['active']:  # the list moves with the pointer: up shows older games
                        accountScroll = accountPress['scroll'] - round(dy / ACCOUNT_ROW_HEIGHT)
                if thumbGrab is not None:
                    moveLogScroll = scrollForThumb(moveList, pos[1] - thumbGrab)
                elif listPress is not None:
                    dy = pos[1] - listPress['pos'][1]
                    if not listPress['active'] and math.hypot(pos[0] - listPress['pos'][0], dy) > DRAG_THRESHOLD:
                        listPress['active'] = True  # a drag: it scrolls, and the release selects nothing
                    if listPress['active']:
                        moveLogScroll = scrollForListDrag(listPress['scroll'], dy)
                elif graphHeld:
                    graphRect = panelLayout(currentModeIndex, networkConnected, canRejoin, gameOver,
                                            analysis is not None, guest).get('graph')
                    if graphRect is not None and graphPly(graphRect, len(gs.moveLog), pos[0]) != shownPly():
                        reviewTo(graphPly(graphRect, len(gs.moveLog), pos[0]))
                if drag is not None and not getattr(e, 'buttons', (1,))[0]:
                    # the button was let go where we didn't hear it (outside the window): the piece goes back
                    if drag['active']:
                        squareSelected, playerClicks = drag['square'], [drag['square']]
                    drag = None
                elif drag is not None and not drag['active']:
                    if math.hypot(pos[0] - drag['pressPos'][0], pos[1] - drag['pressPos'][1]) > DRAG_THRESHOLD:
                        drag['active'] = True
                        squareSelected = drag['square']  # picked up again if the press had deselected it
                        playerClicks = [squareSelected]
            elif e.type == p.MOUSEBUTTONUP:
                if e.button == 1 and (accountPress is not None or accountThumb is not None):
                    # a tap on a saved game opens it; a drag only scrolled
                    if accountPress is not None and not accountPress['active'] and accountView == 'games':
                        for rect, index in accountListGeometry()['cells']:
                            if rect.collidepoint(accountPress['pos']) and not accountBusy():
                                openSavedGame(accountList[index])
                    accountPress = accountThumb = None
                if e.button == 1:
                    if listPress is not None and not listPress['active']:
                        # a tap on a move shows the position after it (during the game: looking back)
                        ply = moveListPly(moveList, listPress['pos'])
                        if ply is not None:
                            reviewTo(ply + 1)
                    listPress, thumbGrab, graphHeld = None, None, False
                if e.button == 1 and drag is not None:
                    if drag['active']:
                        await dropPiece(pointerPos())
                    else:
                        drag = None  # a plain click: the press already did everything
                elif e.button == 3:
                    rightRelease(pointerPos())
            elif e.type == p.MOUSEBUTTONDOWN:
                if e.button in (4, 5):  # wheel also fires button events; handled by MOUSEWHEEL
                    continue
                location = pointerPos()
                # the right button: a drag is cancelled, then a premove (rightPress), marks and arrows on the board;
                # elsewhere a click as before
                if e.button == 3 and drag is not None:
                    rightPress(location)
                    continue
                if accountView:  # the account window takes every click while it's open
                    if e.button == 1:
                        handleAccountClick(windowPos(location))
                    continue
                if helpPage is not None:  # and so does the How to play window
                    helpPage = helpClick(helpPage, windowPos(location))
                    continue
                if settingsTab:  # and the Settings window
                    settingsTab = settingsClick(windowPos(location), settingsTab)
                    lastSettingsTab = settingsTab or lastSettingsTab
                    continue
                layout = panelLayout(currentModeIndex, networkConnected, canRejoin, gameOver, analysis is not None, guest)

                # an open dropdown takes the click: choose an option or close it
                if openDropdown:
                    name = openDropdown
                    openDropdown = None
                    if name not in layout:
                        continue
                    chosen = None
                    for i, optRect in enumerate(dropdownOptionRects(layout[name], len(dropdownLabels(name)))):
                        if optRect.collidepoint(location):
                            chosen = i
                    if chosen is None:
                        continue
                    # a change that throws away a game in progress (or leaves an online room) asks first
                    def applyChoice(name=name, chosen=chosen):
                        nonlocal sideIndex, clockIndex, mistakeSet
                        if name == 'side':
                            sideIndex = chosen
                            resetGame(startSound=True)
                        elif name == 'clock':
                            clockIndex = chosen
                            resetGame(startSound=True)
                        elif name == 'mode':
                            if chosen == MISTAKES_MODE:
                                mistakeSet = None  # the account's mistakes (Practice brings the game's)
                            switchMode(chosen)

                    if name == 'level':
                        chessAi.LEVEL = chosen
                        continue
                    if name == 'side':
                        changes = chosen != sideIndex or SIDE_OPTIONS[chosen] == "Random"
                    elif name == 'clock':
                        changes = chosen != clockIndex
                    else:
                        changes = name == 'mode' and chosen != currentModeIndex
                    if not changes:
                        continue
                    leavesRoom = name == 'mode' and multiplayerMode and networkConnected
                    losesGame = (bool(gs.moveLog) and not gameOver and currentModeIndex not in PUZZLE_MODES
                                 and gameResult is None)
                    if leavesRoom:
                        pendingPrompt = {'kind': 'restart', 'text': "Leave this room?", 'yes': "Leave", 'no': "Stay",
                                         'confirm': True, 'action': applyChoice}
                    elif losesGame and name == 'mode':  # another mode: the game is left, not restarted
                        pendingPrompt = {'kind': 'restart', 'text': "Leave this game?", 'yes': "Leave",
                                         'no': "Stay", 'confirm': True, 'action': applyChoice}
                    elif losesGame:
                        pendingPrompt = {'kind': 'restart', 'text': "Start a new game?", 'yes': "Restart",
                                         'no': "Cancel", 'confirm': True, 'action': applyChoice}
                    else:
                        applyChoice()
                    continue

                # an open menu takes the click too: run an item or close it
                if menuOpen:
                    menuOpen = False
                    chosen = None
                    for name, rect in menuItemRects(layout['menu']).items():
                        if rect.collidepoint(location):
                            chosen = name
                    if chosen is None:
                        continue
                    if not controlStates().get(chosen, True):
                        reason = reasonDisabled(chosen)
                        if reason:
                            showStatus(reason)
                        continue  # the menu closes, so the reason in the status slot isn't half hidden behind it
                    menuAction(chosen)
                    continue

                # and so does the quick chat's list: send a message or close it
                if chatOpen:
                    chatOpen = False
                    if 'chat' not in layout:
                        continue
                    for index, rect in chatItemRects(layout['chat']).items():
                        if rect.collidepoint(location) and chatReady(p.time.get_ticks(), lastChatSent):
                            sendChat(index)
                    continue

                if e.button == 3 and rightPress(location):
                    continue

                if pendingPrompt:
                    promptBox, acceptRect, declineRect = promptRects()
                    if acceptRect.collidepoint(location) or declineRect.collidepoint(location):
                        accepted = acceptRect.collidepoint(location)
                        if answerPrompt(accepted):
                            await asyncio.sleep(0)  # yield so poll task can start
                        continue
                    if promptBox.collidepoint(location):  # the rest of its box hides the moves under it
                        continue

                if coachRect is not None and coachRect.collidepoint(location):  # the coach's card: a click closes it
                    coachClose()
                    continue

                clicked = None
                for name, rect in layout.items():
                    if rect.collidepoint(location):
                        clicked = name
                inputBoxActive = clicked == 'room'
                if inputBoxActive:
                    placeCaret(roomField, layout['room'], location[0], size=scaled(FIELD_TEXT_SIZE))
                if clicked is not None and not controlStates().get(clicked, True):
                    reason = reasonDisabled(clicked)  # the same reason as its tooltip, for touch screens too
                    if reason:
                        showStatus(reason)
                    continue

                if clicked in ('mode', 'level', 'side', 'clock'):
                    openDropdown = clicked
                elif clicked == 'undo':
                    if multiplayerMode and networkConnected:
                        askUndo()
                    else:
                        playerUndo()
                elif clicked == 'restart':
                    askToRestart()
                elif clicked == 'skip':
                    skipPuzzle()
                elif clicked == 'hint' and currentModeIndex in PUZZLE_MODES:
                    puzzleHint()
                elif clicked == 'hint':
                    hintState = 'requested'
                    showStatus(HINT_STATUS, 10000)
                elif clicked == 'resign':
                    # one click would lose the game, so it asks first
                    pendingPrompt = {'kind': 'resign', 'text': "Resign this game?", 'yes': "Resign", 'no': "Cancel",
                                     'confirm': True}
                elif clicked == 'draw':
                    if currentModeIndex == 0:
                        # the computer's view of the position: a short Stockfish search when it is free, or else
                        # its own count of the material (scoreBoard is positive when White is better)
                        aiSign = 1 if playerBlackHuman else -1
                        score = await stockfish.evaluate(gs, DRAW_EVAL_SECONDS)
                        if score is not None:
                            score = score if gs.whiteToMove else -score  # for White, like scoreBoard
                        else:
                            score = chessAi.scoreBoard(gs)
                        if aiSign * score < AI_DRAW_ACCEPT_SCORE:
                            gameResult = ('Draw by agreement', '1/2-1/2')
                        else:
                            showStatus("The computer declines the draw")
                    elif currentModeIndex == 1:
                        offering = "White" if gs.whiteToMove else "Black"
                        pendingPrompt = {'kind': 'localDraw', 'text': offering + " offers a draw"}
                    else:
                        sendOnline({'type': 'draw_offer'})
                        drawOffered = True
                        showStatus("Draw offer sent")
                elif clicked == 'account':
                    openAccountView('profile' if account.signedIn else 'signin')
                elif clicked == 'menu':
                    menuOpen = True
                elif clicked == 'chat':
                    chatOpen = True
                elif clicked == 'invite':
                    copyInviteLink()
                elif clicked == 'host':
                    # a new room, unless one was typed in (the invite's room has its host: the friend)
                    if not roomCode or roomCode == invitedRoom:
                        roomCode = ''.join(random.choices(ROOM_CODE_HOST_CHARACTERS, k=ROOM_CODE_HOST_LENGTH))
                    connectOnline('host')
                    await asyncio.sleep(0)  # yield so poll task can start
                elif clicked == 'join':
                    connectOnline('client')
                    await asyncio.sleep(0)  # yield so poll task can start
                elif clicked == 'rejoin':
                    roomCode = savedSession['room']
                    connectOnline(savedSession['role'])
                    showStatus("Rejoining room " + roomCode)
                    await asyncio.sleep(0)  # yield so poll task can start

                elif clicked == 'analyze':
                    # 'mistakes': the player's, as puzzles (gameMistakes), 'kept': sent to the account
                    # coachTask / coach / coachOpen: the coach's summary of the game; explainTask (ply, language, task),
                    # explained ((ply, language) -> text) and explainOpen (the ply whose card shows): the shown move
                    analysis = {'evals': [], 'best': [], 'bestSan': [], 'done': False, 'task': None,
                                'mistakes': None, 'kept': False, 'coachTask': None, 'coach': None,
                                'coachError': None, 'explainTask': None, 'explained': {}, 'explainOpen': None}
                    analysis['task'] = asyncio.ensure_future(analyzeGame(analysis))
                elif clicked == 'practice':
                    practiseGame()
                elif clicked == 'explain':
                    askCoach()
                elif clicked == 'graph':  # shows the position at that point; dragging keeps following
                    graphHeld = e.button == 1
                    reviewTo(graphPly(layout['graph'], len(gs.moveLog), location[0]))
                elif clicked == 'first':
                    reviewTo(0)
                elif clicked == 'prev':
                    reviewTo(shownPly() - 1)
                elif clicked == 'next':
                    reviewTo(shownPly() + 1)
                elif clicked == 'last':
                    reviewTo(len(gs.moveLog))
                elif clicked is None and not onBoard(location):
                    # the move list: the scrollbar, or a press that selects a move on release (or scrolls if dragged)
                    if e.button != 1:
                        continue
                    part = scrollbarPart(moveList, location)
                    if part == 'thumb':
                        thumbGrab = location[1] - moveList['thumb'].y
                    elif part:
                        moveLogScroll = scrollForPage(moveList, part)
                    elif moveList['area'].collidepoint(location):
                        listPress = {'pos': location, 'scroll': moveList['scroll'], 'active': False}

                elif clicked is None:  # board click
                    if e.button == 1:
                        clearAnnotations()  # a left click on the board wipes the marks and arrows
                    if currentModeIndex == 2 and not networkConnected:  # no game until there is a room
                        showStatus("Host or join a room to start a game")
                        continue
                    if gameOver:
                        if reviewPly is not None:
                            continue  # stepping through the moves; the board isn't playable
                        if resultCardHidden:
                            resultCardHidden = False  # another click brings the result card back
                            continue
                        # the result card's buttons start the next game; a click beside them hides the card
                        _, _, cardRects = resultCardLayout(outcome[0], resultButtons())
                        if 'rematch' in cardRects and cardRects['rematch'].collidepoint(location):
                            startOnlineGame(swapColors=True)
                        elif 'new' in cardRects and cardRects['new'].collidepoint(location):
                            if multiplayerMode and networkConnected:
                                startOnlineGame()
                            else:
                                resetGame(startSound=True)
                        elif 'switch' in cardRects and cardRects['switch'].collidepoint(location):
                            sideIndex = 1 if playerWhiteHuman else 0  # "Play as" changes to the other color
                            resetGame(startSound=True)
                        else:
                            resultCardHidden = True
                        continue
                    if reviewPly is not None:  # looking back during the game: a click returns to it, nothing more
                        reviewTo(len(gs.moveLog))
                        continue
                    row, col = boardSquare(location, flip_board)
                    drag = None  # a new press; it may pick a piece up again below
                    if premoveTurn():  # the opponent is to move: the click chooses the premove
                        chosen = choosePremove((row, col))
                        if e.button == 1 and chosen != 'set' and canDrag((row, col)):
                            drag = {'square': (row, col), 'pressPos': location, 'active': False}
                        continue
                    # if user clicked on same square twice
                    if squareSelected == (row, col):
                        squareSelected = ()  # deselect
                        playerClicks = []  # clear player clicks
                    else:
                        squareSelected = (row, col)
                        # append player both clicks (place and destination)
                        playerClicks.append(squareSelected)
                    result = None
                    # after second click (at destination)
                    if len(playerClicks) == 2:
                        if not humanTurn:
                            print("Main: Wait for opponent turn.")
                            squareSelected = ()
                            playerClicks = []
                            continue
                        start = playerClicks[0]
                        result = await tryMove(start, playerClicks[1])
                        if result == 'refused':  # the piece stays selected, to try another square
                            squareSelected = start
                            playerClicks = [start]
                        elif result is None:  # the second click starts a new selection
                            playerClicks = [squareSelected]
                    # pressing on an own piece arms a drag: it starts once the pointer moves with the button held
                    if e.button == 1 and result is None and canDrag((row, col)):
                        drag = {'square': (row, col), 'pressPos': location, 'active': False}

            # Key Handler
            elif e.type == p.KEYDOWN:
                if accountView:
                    handleAccountKey(e)
                    continue
                if helpPage is not None:
                    helpPage = helpKey(helpPage, e.key)
                    continue
                if settingsTab:
                    settingsTab = settingsKey(settingsTab, e.key)
                    lastSettingsTab = settingsTab or lastSettingsTab
                    continue
                if openDropdown and e.key == p.K_ESCAPE:
                    openDropdown = None
                    continue
                if drag is not None and e.key == p.K_ESCAPE:  # Esc puts a dragged piece back
                    cancelDrag(deselect=drag['active'])
                    continue
                if menuOpen or chatOpen:  # any key closes the menu or the chat list; Esc does nothing else
                    menuOpen = chatOpen = False
                    if e.key == p.K_ESCAPE:
                        continue
                if e.key == p.K_ESCAPE and premovePending():
                    cancelPremove()
                    continue
                if focusedField() is roomField:
                    if e.key in (p.K_RETURN, p.K_KP_ENTER, p.K_ESCAPE):
                        inputBoxActive = False
                    else:  # room codes become part of the ntfy topic name, which allows only ROOM_CODE_CHARACTERS
                        roomField.handleKey(e, browser.clipboardText)
                        roomCode = roomField.value
                    continue

                if pendingPrompt and e.key in (p.K_RETURN, p.K_KP_ENTER, p.K_ESCAPE):  # Yes / No to the open question
                    if answerPrompt(e.key != p.K_ESCAPE):
                        await asyncio.sleep(0)  # yield so poll task can start
                    continue
                if e.mod & (p.KMOD_CTRL | p.KMOD_ALT | p.KMOD_META):
                    continue  # the browser's or the system's shortcut (Ctrl+F finds, Ctrl+H is history), not the game's

                # the arrow keys step through the moves: during the game to look back (End returns), and after it
                if e.key in (p.K_LEFT, p.K_RIGHT, p.K_HOME, p.K_END, p.K_UP, p.K_DOWN):
                    if e.key in (p.K_LEFT, p.K_UP):
                        reviewTo(shownPly() - 1)
                    elif e.key in (p.K_RIGHT, p.K_DOWN):
                        reviewTo(shownPly() + 1)
                    elif e.key == p.K_HOME:
                        reviewTo(0)
                    else:
                        reviewTo(len(gs.moveLog))
                    continue

                if e.key == p.K_ESCAPE and coachRect is not None:  # closes the coach's card
                    coachClose()
                    continue
                if e.key in (p.K_h, p.K_F1):  # How to play (it closes an open dropdown, as a click would)
                    helpPage, openDropdown = 0, None
                    continue
                if e.key == p.K_e and 'explain' in sum(panelRows(currentModeIndex, networkConnected, canRejoin, gameOver,
                                                                 analysis is not None, guest), []):
                    # Explain, as the button does: or why it can't be asked
                    if controlStates().get('explain'):
                        askCoach()
                    elif reasonDisabled('explain'):
                        showStatus(reasonDisabled('explain'))
                    continue
                if e.key == p.K_f:  # Flip board, as in the menu
                    menuAction('flip')
                    continue
                if e.key == p.K_z:  # undo when z is pressed
                    if multiplayerMode and networkConnected:
                        if controlStates()['undo']:
                            askUndo()
                        continue
                    playerUndo()
                if e.key == p.K_r:  # reset board when 'r' is pressed
                    if multiplayerMode and networkConnected:
                        # a local reset would desync the online game (and the host's would win the sync)
                        showStatus("Click the board after the game for a new one, or Restart to leave the room")
                        continue
                    askToRestart()

        # clocks: charge the side to move and check for a flag fall
        chargeClock()
        if clockRunning():
            side = 'w' if gs.whiteToMove else 'b'
            # online, the opponent's clock is only our view of it, and their move may still be on its way: their
            # flag falls on our screen once it has been out of time for a moment; ours falls at once
            grace = ONLINE_FLAG_GRACE_MS if multiplayerMode and networkConnected and side != ourColor() else 0
            if clocks[side] <= -grace:
                flagFall(side)
            # a warning tick when a clock of a player on this device goes under 10 s
            if currentModeIndex == 2:
                humanColors = myColor()
            else:
                humanColors = ('w' if playerWhiteHuman else '') + ('b' if playerBlackHuman else '')
            for color in lowTimeSides(clocks, humanColors, lowTimeWarned):
                lowTimeWarned.add(color)
                playSound('low-time')

        # a PGN file the player picked (arrives later in the browser)
        if currentModeIndex != 2:
            loadedText = pgn.takeLoadedPgn()
            if loadedText:
                loadPgnText(loadedText)

        # AI move finder: starts the search in the background, and plays its move once it is done
        aiTurn = (currentModeIndex == 0 and not gameOver and gameResult is None and not humanTurn and not moveUndone
                  and validMoves)
        if aiSearch is not None and (not aiTurn or aiSearch['gs'] is not gs or aiSearch['ply'] != len(gs.moveLog)):
            stopAI()  # the position it was searching is gone
        if aiTurn and aiSearch is None:
            board = copyGame(gs)
            aiSearch = {'task': asyncio.ensure_future(stockfish.findBestMove(board, board.getValidMoves(),
                                                                   history=list(positionHistory))),
                        'gs': gs, 'ply': len(gs.moveLog), 'started': p.time.get_ticks()}
        elif aiTurn and aiSearch['task'].done() and p.time.get_ticks() - aiSearch['started'] >= config.AI_MIN_THINK_MS:
            task = aiSearch['task']
            aiSearch = None
            try:
                found = task.result()
            except Exception as e:
                print("Main: AI search failed:", e)
                found = None
            AIMove = gs.findMoveByCode(found.getCode(), validMoves) if found is not None else None
            if AIMove is None:
                AIMove = findRandomMoves(validMoves)
            playMove(AIMove)  # promotes to a queen, which is what the AI always picks
            moveMade = True
            animate = True
            squareSelected = ()
            playerClicks = []

        # the premove: once the opponent's move is in (and shown), it's played if it's still legal, else dropped
        if premove is not None and humanTurn and not moveMade and not (currentModeIndex == 2 and not networkConnected):
            chosen, premove = premove, None
            if settings.get('premoves') and getOutcome(gs, positionHistory, gameResult) is None:
                if reviewPly is not None:
                    reviewTo(len(gs.moveLog))  # back to the game first
                if resolvePremove(chosen, validMoves) is not None:
                    await tryMove(chosen[0], chosen[1], promotion='Q')
                else:
                    showStatus(PREMOVE_DROPPED)

        # once a player is signed in (a form, or the session from last time), the hint engine is saved on the device
        # the first time and loaded, so their hints don't wait for its download
        # (not while the sign-in's own requests are out: the download of the engine's 100+ MB would slow them down)
        if account.signedIn and not hintEnginePrepared and not accountRequests:
            hintEnginePrepared = True
            stockfish.prepareHintEngine()

        # hint: wait one frame so the "Looking..." message is on screen during the search
        if hintState == 'requested':
            hintState = 'searching'
        elif hintState == 'searching':
            # the search runs as a task, so the game keeps drawing and answering clicks meanwhile
            if humanTurn and not gameOver and gameResult is None and validMoves:
                hintState = 'running'
                hintPly = len(gs.moveLog)
                board = copyGame(gs)  # a copy: the player may move on while it searches
                moves = board.getValidMoves()
                hintTask = asyncio.ensure_future(stockfish.searchHintPosition(
                    board, moves, stockfish.hintSeconds(board, moves), history=list(positionHistory)))
            else:
                hintState = None
                dropHintStatus()
        if hintTask is not None and (hintState != 'running' or len(gs.moveLog) != hintPly or gameOver):
            hintTask.cancel()  # the game moved on (a move, undo, a new game): the hint is for another position
            hintTask = None
            dropHintStatus()
            if hintState == 'running':
                hintState = None
        elif hintTask is not None and hintTask.done():
            task, hintTask, hintState = hintTask, None, None
            evalScore = 0.0
            try:
                evalScore, suggestion, _ = task.result()
            except Exception as error:
                print("Main: hint search failed: %s" % error)
                suggestion = None
            if suggestion is not None:  # found on a copy: the move of the game's own list
                suggestion = gs.findMoveByCode(suggestion.getCode(), validMoves)
            if humanTurn and not gameOver and gameResult is None and validMoves:
                if suggestion is None:
                    suggestion = findRandomMoves(validMoves)
                hintMove = suggestion
                san = gs.getSan(suggestion, validMoves)
                unrated = multiplayerMode and networkConnected and account.signedIn  # it would have been rated
                if multiplayerMode and networkConnected:
                    hintUsedOnline = True
                if account.isPremium:  # unlimited: the day's count is left alone
                    showStatus("Hint: %s" % san + (" - this game won't be rated" if unrated else ""), 4000)
                else:
                    hints.use()
                    showStatus("Hint: %s (%d left today)" % (san, hints.remaining())
                               + (" - this game won't be rated" if unrated else ""), 4000)
                historySans = [m.san for m in gs.moveLog if m.san]
                lang = i18n.language()
                if llm.enabled():
                    if hintIdeaTask is not None:
                        hintIdeaTask.cancel()
                    payload = llm.hint_payload(lang, gs.toFen(), san, historySans, evalScore)
                    hintIdeaTask = asyncio.ensure_future(llm.explain(payload))
                # a drawish position: Stockfish also looks for a move with better winning chances (the coach, when
                # there is one, explains it)
                if hintAltTask is not None:
                    hintAltTask.cancel()
                hintAltTask = hintAlt = None
                if stockfish.isDrawish(evalScore):
                    hintAltTask = asyncio.ensure_future(hintWinningTry(
                        copyGame(gs), list(positionHistory), suggestion, san, evalScore, historySans, lang))

        # genetare new set of valid move if valid move is made
        if moveMade:
            updatePositionHistory(gs, positionHistory)
            if animate:
                await animateMove(gs.moveLog[-1], boardSurface, gs.board, clock, flip_board)
            validMoves = gs.getValidMoves()
            moveMade = False
            animate = False
            moveUndone = False

        if currentModeIndex in PUZZLE_MODES and puzzle is not None:
            puzzleStep()
        outcome = None if currentModeIndex in PUZZLE_MODES else getOutcome(gs, positionHistory, gameResult)
        gameOver = outcome is not None
        if GAME_VIEW is not None:
            shownCard = coachCard()  # the coach's card: (text, note) or None
            GAME_VIEW.update(moves=[move.getCode() for move in gs.moveLog], whiteToMove=gs.whiteToMove,
                             coach=shownCard[:2] if shownCard else None,
                             shownPly=shownPly(),
                             humanTurn=humanTurn, over=gameOver, result=outcome, online=bool(
                                 multiplayerMode and networkConnected), room=roomCode, game=onlineGame,
                             version=onlineVersion, color=ourColor() if multiplayerMode and networkConnected else None,
                             prompt=pendingPrompt['kind'] if pendingPrompt else None,
                             status=statusText if p.time.get_ticks() < statusUntil else "", frames=p.time.get_ticks(),
                             puzzle=puzzleLines(),
                             hintMove=hintMove.getCode() if hintMove is not None else None,
                             hintAlt=hintAlt['move'].getCode() if hintAlt is not None else None,
                             hintPiece=puzzle['hint'][1] if puzzle is not None and puzzle['hint'] else None)
        if gameOver and pendingPrompt and pendingPrompt['kind'] in ('draw', 'localDraw', 'resign'):
            pendingPrompt = None  # offers and resigning end with the game; an undo or leaving the room still can
        if gameOver or not settings.get('premoves'):
            premove = None
        if gameOver and not wasGameOver and reviewPly is not None:
            reviewTo(len(gs.moveLog))  # the game ended while looking back (e.g. on time): show the result
        # the end of the game is heard once; not for a finished game that was loaded, or an online game that was
        # already over when we joined
        if gameOver and not endSoundPlayed:
            endSoundPlayed = True
            if currentModeIndex != 2 or liveGameId == onlineGameId:
                playSound('game-end')
        wasGameOver = gameOver

        # account requests that finished since the last frame
        for entry in [entry for entry in accountRequests if entry[0].done()]:
            accountRequests.remove(entry)
            task, onDone, onError, inWindow = entry
            try:
                result = task.result()
            except Exception as e:
                message = str(e) if isinstance(e, AccountError) else "Something went wrong: %s" % e
                if onError:
                    onError(message)
                elif inWindow:
                    setAccountMessage(message)
                else:
                    showStatus(message)
                continue
            if inWindow:
                accountMessage = ""
            if onDone:
                onDone(result)

        # a game finished while signed in is saved to the account; an online game only when we saw it in
        # progress, so joining a room whose game already ended (or rejoining it) doesn't save it again
        if multiplayerMode and networkConnected and not gameOver:
            liveGameId = onlineGameId
        # Coaching is optional and runs only after Stockfish has finished. The LLM receives analysis evidence,
        # not authority to choose a move; failures are surfaced once without affecting the game.
        if (gameOver and analysis is not None and analysis['done'] and analysis.get('coachTask') is None
                and not gameLoaded):
            marksForCoach = moveMarks(analysis, gs.moveLog)
            analysis['coachTask'] = asyncio.ensure_future(llm.explain_game(
                [move.getCode() for move in gs.moveLog], analysis['bestSan'], analysis['evals'],
                marksForCoach, outcome[0] if outcome else "", i18n.language()))
        if (analysis is not None and analysis.get('coachTask') is not None
                and analysis['coachTask'].done() and analysis.get('coach') is None
                and analysis.get('coachError') is None):
            try:
                analysis['coach'] = analysis['coachTask'].result()
                if analysis['coach']:
                    analysis['coachOpen'] = True  # shown as a card over the move list until it's closed
            except llm.LLMError as error:
                analysis['coachError'] = str(error)
                showStatus(coachErrorText(error), 5000)
        # the coach's answer about the shown move: kept for the move and the language, and its card opens when the
        # player is still looking at that move
        if analysis is not None and analysis.get('explainTask') is not None and analysis['explainTask']['task'].done():
            asked, analysis['explainTask'] = analysis['explainTask'], None
            text = coachAnswer(asked['task'])
            if text:
                analysis['explained'][(asked['ply'], asked['lang'])] = text
                if shownPly() == asked['ply']:
                    analysis['explainOpen'], analysis['coachOpen'] = asked['ply'], False
        # and about one of the player's mistakes
        if puzzle is not None and puzzle.get('why') is not None and puzzle['why']['task'].done():
            asked, puzzle['why'] = puzzle['why'], None
            if statusText == "Coach is thinking...":  # not a newer message
                showStatus("", 0)
            text = coachAnswer(asked['task'])
            if text:
                mistakeNotes[(puzzle['data'].key, asked['lang'])] = text
                puzzle['whyOpen'] = True
        # strategic hint explanation from the coach
        if hintIdeaTask is not None and hintIdeaTask.done():
            task, hintIdeaTask = hintIdeaTask, None
            try:
                text = task.result()
                if text and hintMove is not None and not gameOver and reviewPly is None:
                    hintIdea = {'text': text, 'san': gs.getSan(hintMove, validMoves) if validMoves else "", 'open': True}
            except (asyncio.CancelledError, Exception):
                pass
        # and, in a drawish position, Stockfish's winning try with the coach's explanation of it
        if hintAltTask is not None and hintAltTask.done():
            task, hintAltTask = hintAltTask, None
            try:
                found = task.result()
                if found and hintMove is not None and not gameOver and reviewPly is None:
                    hintAlt = found
            except (asyncio.CancelledError, Exception):
                pass
        if (gameOver and not gameSaved and not gameLoaded and account.signedIn and gs.moveLog
                and (currentModeIndex != 2 or liveGameId == onlineGameId)):
            gameSaved = True
            saveFinishedGame()
        # and once its analysis is done, the player's mistakes in it (to practise as puzzles later)
        if (gameOver and analysis is not None and analysis['done'] and not analysis['kept'] and account.signedIn
                and not gameLoaded and (currentModeIndex != 2 or liveGameId == onlineGameId)):
            analysis['kept'] = True
            keepMistakes()

        # arrows: the hint, and after the game the better move instead of an analysed mistake
        marks = moveMarks(analysis, gs.moveLog) if analysis else {}
        arrows = []
        # a hint is for the game in progress (it may end by resigning), in the live position
        if hintMove is not None and not gameOver and reviewPly is None:
            arrows.append(((hintMove.startRow, hintMove.startCol), (hintMove.endRow, hintMove.endCol)))
            if hintAlt is not None:  # the winning try, in another color
                alt = hintAlt['move']
                arrows.append(((alt.startRow, alt.startCol), (alt.endRow, alt.endCol), ALT_ARROW_COLOR))
        if gameOver and shownPly() - 1 in marks and analysis['best'][shownPly() - 1]:
            arrows.append(codeSquares(analysis['best'][shownPly() - 1]))
        # and the player's own (right button), in their colors
        arrows += [(start, end, ANNOTATION_COLORS[color]) for (start, end), color in boardArrows.items()]
        rings = [(square, ANNOTATION_COLORS[color]) for square, color in boardRings.items()]
        # a puzzle's hint, first step: the piece to move, until it is moved or the move is shown
        if (puzzle is not None and puzzle['hint'] is not None and puzzle['hint'][0] == len(gs.moveLog)
                and hintMove is None and not puzzle['done'] and reviewPly is None):
            rings.append((puzzle['hint'][1], ARROW_COLOR))
        # the board shows the reviewed position while looking back (during the game, or after it)
        shownGs = reviewGs if reviewGs is not None else gs
        dragging = drag is not None and drag['active']
        lookingBack = reviewGs is not None and not gameOver
        if reviewGs is not None:
            boardview.drawGameState(boardSurface, reviewGs, [], (), flip_board, arrows, rings=rings)
            if lookingBack:
                drawLookBackBanner(boardSurface, lookBackText(gs.moveLog, reviewPly, browser.touchScreen(),
                                                              startsWithBlack(gs)))
        else:
            # the premove's squares, or the piece picked up for one and where it could go
            premoveShown = {'squares': list(premove) if premove else [], 'moves': []}
            if premoveTurn() and squareSelected != ():
                premoveShown['squares'].append(squareSelected)
                premoveShown['moves'] = [move for move in premoveCandidates()
                                         if (move.startRow, move.startCol) == squareSelected]
            boardview.drawGameState(boardSurface, gs, validMoves, squareSelected, flip_board, arrows,
                          hidden=drag['square'] if dragging else None, rings=rings,
                          flash=(kingFlash[0], p.time.get_ticks() - kingFlash[1]) if kingFlash else None,
                          premove=premoveShown if premoveShown['squares'] else None)

        # side panel (in portrait everything around the board)
        layout = panelLayout(currentModeIndex, networkConnected, canRejoin, gameOver, analysis is not None, guest)
        if kbOn:  # tell the page where the text fields are (and their text), for the phone's keyboard
            state = json.dumps({'fields': keyboardFields(layout), 'ack': kbAck}, sort_keys=True)
            if state != kbPublished:
                kbPublished = state
                browser.keyboardSync(state)
        for rect in uikit.LAYOUT.panelFill:
            p.draw.rect(screen, p.Color(UI['panel']), rect)
        # the player strips, a slot for status messages, and after the game the review info (see panelAreas)
        areas = panelAreas(min(rect.y for rect in layout.values()), gameOver)
        infoRect, statusRect = areas['info'], areas['status']
        stripY = areas['bottomStrip'].y
        # the move list; after the game and while looking back the shown move is highlighted (and kept in view)
        highlighted = shownPly() - 1 if gameOver or lookingBack else None
        moveList = moveListLayout(len(gs.moveLog), areas['list'][0], areas['list'][1], moveLogScroll,
                                  highlighted if reviewScroll else None, startsWithBlack(gs))
        moveLogScroll = moveList['scroll']
        figurines = settingValue('figurines')
        sidepanel.drawMoveList(screen, moveList, gs.moveLog, highlighted, marks, thumbGrab is not None, figurines)
        # nothing to list yet: say how to begin (or why no mistake is shown); in landscape a prompt lies over the
        # list, so the note would show cut off around it
        if not gs.moveLog and not gameOver and not (pendingPrompt and uikit.LAYOUT.kind != 'portrait'):
            note = (mistakesNote(mistakeSet, account.signedIn) if currentModeIndex == MISTAKES_MODE
                    else emptyListNote(currentModeIndex, networkConnected, guest, browser.touchScreen(),
                                       ourColor() if multiplayerMode and networkConnected else None,
                                       opponentSeen is not None, playerBlackHuman and not playerWhiteHuman))
            sidepanel.drawEmptyListNote(screen, areas['list'], note)
        reviewScroll = False
        if gameOver:  # the shown position, its evaluation and the analysis, and the evaluation graph
            drawReviewInfo(screen, infoRect, gs.moveLog, shownPly(), analysis, marks, shownGs.checkmate, outcome[0],
                           figurines, startsWithBlack(gs))
            if 'graph' in layout:
                sidepanel.drawEvalGraph(screen, layout['graph'], analysis['evals'], len(gs.moveLog), marks, shownPly(),
                              analysis['done'])
        # the coach's explanation is too long for the status slot: a card over the move list, until it's closed
        coachRect = coachClose = None
        card = coachCard()
        if card is not None:
            listTop, listBottom = areas['list']
            portrait = uikit.LAYOUT.kind == 'portrait'
            if portrait:  # the list alone is too small on a phone: from the bottom strip down, up over the board
                listTop = uikit.LAYOUT.board.bottom
            coachRect = p.Rect(uikit.LAYOUT.panel.x + scaled(10), listTop + scaled(4), uikit.LAYOUT.panel.width - scaled(20),
                               max(listBottom - listTop - scaled(8), scaled(40)))
            coachRect = sidepanel.coachCardRect(card[0], coachRect,
                                                uikit.LAYOUT.board.y + scaled(10) if portrait else None)
            drawCoachCard(screen, coachRect, card[0], card[1])
            coachClose = card[2]
        taken = capturedPieces(shownGs)
        balance = materialBalance(shownGs.board)
        # during the game the clocks keep running while looking back; after it they show the reviewed move's times
        sideToMove = 'w' if (shownGs if gameOver else gs).whiteToMove else 'b'
        shownClocks = (clockHistory[reviewPly] if gameOver and reviewPly is not None and reviewPly < len(clockHistory)
                       else clocks)
        notes = {}  # a note after a player's name
        if aiSearch is not None:
            notes['w' if gs.whiteToMove else 'b'] = "thinking" + "." * (1 + p.time.get_ticks() // 400 % 3)
        if multiplayerMode and networkConnected:
            notes['b' if myColor() == 'w' else 'w'] = presenceStatus(multiplayerRole, opponentSeen, net.server_time,
                                                                     net.last_status)[2]
        stripSpans = {}  # color -> the strip's free span after the name (portrait's chat bubbles go there)
        gameLive = not gameOver and (currentModeIndex != 2 or networkConnected)  # a game whose turn to show
        for color, y in ((('w' if flip_board else 'b'), areas['topStrip'].y), (('b' if flip_board else 'w'), stripY)):
            stripSpans[color] = drawPlayerStrip(screen, y, color, playerName(color), taken[color],
                                                balance if color == 'w' else -balance,
                                                shownClocks[color] if timeControl else None,
                                                clockRunning() and sideToMove == color, notes.get(color),
                                                toMove=gameLive and (gs.whiteToMove == (color == 'w')))

        mouse_pos = pointerPos()
        states = controlStates()
        labels = {
            'mode': "Mode: " + MODE_OPTIONS[currentModeIndex],
            'level': "AI: " + LEVEL_OPTIONS[chessAi.LEVEL],
            'side': "Play as: " + SIDE_OPTIONS[sideIndex],
            'clock': "Clock: " + CLOCK_OPTIONS[clockIndex][0],
            'hint': hintLabel(hints.remaining(), account.isPremium, gameOver),
            'host': "Host (White)",
            'join': "Join (Black)",
            'menu': "",  # drawn as three lines
            'resign': "Resign",
            'draw': "Offer Draw",
            'undo': "Undo",
            'restart': "Restart",
            # a long name is cut, so it can't shrink the labels of the row's other buttons
            'account': (account.username if len(account.username or "") <= ACCOUNT_LABEL_CHARACTERS
                        else account.username[:ACCOUNT_LABEL_CHARACTERS - 3] + "...") if account.username
                        else "Sign in",
            'invite': "Copy link",
            'chat': "Chat",
            'first': "", 'prev': "", 'next': "", 'last': "",  # drawn as arrow icons
        }
        labels['analyze'] = "Analyze game"  # once the analysis starts its graph takes the button's place
        labels['practice'] = practiceLabel(len(gameMistakes()))
        labels['explain'] = "Explain"
        if currentModeIndex in PUZZLE_MODES:
            labels['hint'] = ("Show move" if puzzle is not None and puzzle['hint'] is not None
                              and puzzle['hint'][0] == len(gs.moveLog) and hintMove is None else "Hint")
            labels['skip'] = "Next puzzle" if puzzle is not None and puzzle['done'] else "Skip"
        if savedSession:
            lastColor = savedSession.get('color') or ('w' if savedSession['role'] == 'host' else 'b')
            labels['rejoin'] = "Rejoin %s as %s" % (savedSession['room'], "White" if lastColor == 'w' else "Black")
        labelSizes = evenLabelSizes(panelRows(currentModeIndex, networkConnected, canRejoin, gameOver,
                                              analysis is not None, guest), layout, labels)
        # under an open menu, dropdown or window the panel's buttons don't light up: the click goes to the overlay
        chatOpen = chatOpen and 'chat' in layout  # the list goes with its button (leaving the room)
        overlayOpen = menuOpen or chatOpen or openDropdown or accountView or helpPage is not None or settingsTab
        panelMouse = (-1, -1) if overlayOpen or dragging else mouse_pos  # nor under a dragged piece
        for name, rect in layout.items():
            if name == 'room':
                uikit.drawTextField(screen, rect, roomField, inputBoxActive and not overlayOpen, placeholder="Room code",
                              radius=BUTTON_RADIUS, size=scaled(FIELD_TEXT_SIZE))
            elif name == 'graph':
                pass  # drawn with the review info above
            elif name == 'puzzleInfo':
                lines = puzzleLines()
                if lines is not None:
                    drawPuzzleInfo(screen, rect, lines)
            elif name == 'roomInfo':
                textObj = get_text_surface(f"Room: {roomCode}", scaled(20), UI['text'], True)
                textLoc = rect.move(rect.width / 2 - textObj.get_width() / 2, 0)
                screen.blit(textObj, textLoc)
                # Connection Indicator (Traffic Light System)
                if "HEALTHY" in net.last_status or "READY" in net.last_status:
                    dot_color = p.Color(UI['success'])
                elif "CONNECTING" in net.last_status or "INITIALIZING" in net.last_status or "RETRYING" in net.last_status:
                    dot_color = p.Color(UI['warning'])
                else:
                    dot_color = p.Color(UI['error'])
                p.draw.circle(screen, dot_color, (textLoc.x + textObj.get_width() + scaled(15),
                                                  textLoc.y + textObj.get_height() / 2), scaled(6))
                # whether the opponent is there (the connection details go to the console)
                presenceText, presenceColor = presenceStatus(multiplayerRole, opponentSeen, net.server_time,
                                                             net.last_status)[:2]
                presenceObj = uikit.get_fitting_text(presenceText, rect.width, scaled(16), UI[presenceColor], False)
                screen.blit(presenceObj, (rect.centerx - presenceObj.get_width() / 2, rect.y + scaled(24)))
            else:
                arrow = None
                if name in DROPDOWNS:
                    arrow = 'up' if openDropdown == name else 'down'
                opened = (name == 'menu' and menuOpen) or (name == 'chat' and chatOpen)
                uikit.drawButton(screen, rect, labels[name], states.get(name, True), panelMouse, arrow, size=labelSizes[name],
                           color=UI['buttonPressed'] if opened else None)
                if name in ('first', 'prev', 'next', 'last'):
                    drawNavIcon(screen, rect, name)
                elif name == 'menu':
                    drawMenuIcon(screen, rect)

        # quick chat messages by their senders' strips (only in a room; they fade after CHAT_BUBBLE_MS)
        for color, (text, since) in list(chatBubbles.items()):
            if not (multiplayerMode and networkConnected) or p.time.get_ticks() - since >= config.CHAT_BUBBLE_MS:
                del chatBubbles[color]
                continue
            atTop = color == ('w' if flip_board else 'b')
            statusShown = statusText and p.time.get_ticks() < statusUntil
            # landscape: over the move list, the lower strip's bubble rising over the status slot and the review
            # info above it; portrait: inside the strip, after the name, so neither covers the board
            if uikit.LAYOUT.kind == 'portrait':
                sidepanel.drawChatBubble(screen, text, areas['topStrip'].y if atTop else stripY, atTop,
                               p.time.get_ticks() - since, span=stripSpans[color])
            else:
                sidepanel.drawChatBubble(screen, text, areas['topStrip'].y if atTop else stripY, atTop,
                               p.time.get_ticks() - since, 0 if atTop else chatBubbleLift(areas, statusShown, gameOver))

        # the dragged piece follows the pointer, over the board and the panel but under the overlays (in a desktop
        # window's black bars it stays at the picture's edge)
        if dragging:
            drawDraggedPiece(screen, gs.board[drag['square'][0]][drag['square'][1]], p.mouse.get_pos())

        if gameOver and reviewPly is None and not resultCardHidden:
            drawEndGameText(screen, outcome[0], resultButtons(), mouse_pos)

        # overlays: the status message, the Accept / Decline prompt, windows and open dropdown options or menu (on
        # top); a window covers the status slot (in portrait it lies across the middle of a window)
        if statusText and p.time.get_ticks() < statusUntil:
            uikit.drawStatus(screen, statusRect, statusText)
        if pendingPrompt:
            panel_rect, acceptBtn, denyBtn = promptRects()
            p.draw.rect(screen, p.Color(UI['strip']), panel_rect, border_radius=WINDOW_RADIUS)
            p.draw.rect(screen, p.Color(UI['windowBorder']), panel_rect, 2, border_radius=WINDOW_RADIUS)
            textObj = uikit.get_fitting_text(pendingPrompt['text'], panel_rect.width - 20, scaled(20), UI['text'])
            screen.blit(textObj, (panel_rect.centerx - textObj.get_width() / 2, panel_rect.y + scaled(12)))
            # a confirmation shows its action in red (it can't be taken back); an offer's Accept is green;
            # the way out is a neutral gray
            confirm = pendingPrompt.get('confirm', False)
            uikit.drawButton(screen, acceptBtn, pendingPrompt.get('yes', "Accept"), True, mouse_pos,
                       color=UI['confirm'] if confirm else UI['button'], size=uikit.LAYOUT.labelSize)
            uikit.drawButton(screen, denyBtn, pendingPrompt.get('no', "Decline"), True, mouse_pos, color=UI['neutral'],
                       size=uikit.LAYOUT.labelSize)
        # the windows draw in their own coordinates (scaled up in portrait: drawWindow)
        windowMouse = windowPos(mouse_pos)
        if accountView:
            if accountView in ('games', 'leaderboard'):
                accountScroll = accountListGeometry()['scroll']  # the wheel and drags may go past either end
            scrolling = accountThumb is not None or (accountPress is not None and accountPress['active'])
            drawWindow(screen, windowBox(), lambda surface: accountwindow.drawAccountWindow(
                surface, accountView, accountFields, accountFocus, accountMessage, accountBusy(), account, accountList,
                (-1, -1) if scrolling else windowMouse, accountTone, accountScroll, accountShowPassword,
                accountThumb is not None, (resetLink or {}).get('email')))
        if helpPage is not None:
            drawWindow(screen, windowBox(), lambda surface: helpwindow.drawHelpWindow(surface, helpPage, windowMouse))
        if settingsTab:
            drawWindow(screen, windowBox(), lambda surface: drawSettingsWindow(surface, windowMouse, settingsTab))
        if openDropdown in layout:
            options = dropdownLabels(openDropdown)
            current = {'mode': currentModeIndex, 'level': chessAi.LEVEL, 'side': sideIndex,
                       'clock': clockIndex}[openDropdown]
            for i, optRect in enumerate(dropdownOptionRects(layout[openDropdown], len(options))):
                uikit.drawButton(screen, optRect, options[i], True, mouse_pos,
                           color=UI['selectedOption'] if i == current else None, size=uikit.LAYOUT.labelSize)
                if i == current and optRect.width > scaled(120):  # a narrow column shows it by its color
                    uikit.drawCheckMark(screen, optRect)
        if menuOpen:
            drawMenu(screen, layout['menu'], states, mouse_pos)
        if chatOpen:
            drawChatList(screen, layout['chat'], mouse_pos)

        # the pointer: a hand over anything clickable, and the tooltip of the control it rests on
        target, tip, clickable = pointerTarget(mouse_pos, layout, states)
        if target != hoverId:
            # a tap arrives and clicks in the same frame: what it clicked keeps its tooltip hidden too
            hoverId, hoverSince, tooltipHidden = target, p.time.get_ticks(), clickedNow
        setCursor('ibeam' if clickable == 'ibeam' else 'hand' if clickable else 'arrow')
        if tip and not tooltipHidden and p.time.get_ticks() - hoverSince >= TOOLTIP_DELAY_MS:
            uikit.drawTooltip(screen, tip, mouse_pos)

        clock.tick(MAX_FPS)
        await asyncio.sleep(0) # Essential for WASM performance/UI responsiveness
        p.display.flip()
        await asyncio.sleep(0)


setLayout('landscape')  # the live LAYOUT (see uikit.Layout): here, as it reads constants from all the game's modules


# if we import main then main function wont run it will run only while running this file
if __name__ == "__main__":
    asyncio.run(main())

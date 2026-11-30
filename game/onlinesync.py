"""The online game's checks, as pure functions: whether a received state is well formed and a step the opponent
can really have taken (judgeState), presence, heartbeats, chat and room codes. See CLAUDE.md, Online sync protocol."""
import re
from engine import GameState
import config
from config import (CHAT_FRESH_SECONDS, HEARTBEAT_BACKOFFS, HEARTBEAT_MS, OPPONENT_GONE_SECONDS, QUICK_CHAT,
                    ROOM_CODE_CHARACTERS, ROOM_CODE_LENGTH, TIMEOUT_GRACE_MS)
from gamerules import resignationResult, timeoutResult


# the room code in pasted text: an invite link's ?room=..., or the text itself (only the room code's characters)
def roomCodeFromText(text):
    text = str(text or "").strip()
    found = re.search(r'[?&#]room=([^&#\s]*)', text)
    if found:
        text = found.group(1)
    elif re.search(r'[a-z]+://|www\.', text, re.IGNORECASE):
        return ""  # some other link: there's no code in it
    return "".join(ch for ch in text.upper() if ch in ROOM_CODE_CHARACTERS)[:ROOM_CODE_LENGTH]


# pasting into the room box: a link replaces what's there with its room code, other text goes in at the caret
def pasteRoomCode(field, text):
    code = roomCodeFromText(text)
    if re.search(r'[?&#]room=', str(text or "")):
        field.setValue(code)
    else:
        field.insert(code)


# the opponent's {'uid', 'name', 'rating'} from a message's 'player' field, or None when it has none or it doesn't
# make sense (a name keeps only the characters usernames have)
def onlinePlayerInfo(player):
    if not isinstance(player, dict) or not player.get('uid'):
        return None
    rating = player.get('rating') or 0
    if isinstance(rating, bool) or not isinstance(rating, (int, float)) or not -1e6 < rating < 1e6:
        return None  # also NaN and infinity
    name = "".join(ch for ch in str(player.get('name') or "") if ch in accountwindow.USERNAME_CHARACTERS)[:20]
    return {'uid': str(player['uid'])[:64], 'name': name or "?", 'rating': int(rating)}


# whether a received state can be adopted: a time control of two whole seconds counts (or none), clocks in ms,
# a result of two printable texts, the moves a text (a modified client's message would otherwise stop the game)
def wellFormedState(msg):
    def number(x, low):
        return not isinstance(x, bool) and isinstance(x, (int, float)) and low <= x < 1e12  # not NaN or infinity
    tc, clocks, result = msg.get('tc'), msg.get('clocks'), msg.get('result')
    if tc is not None and not (isinstance(tc, list) and len(tc) == 2 and all(number(x, 0) for x in tc)):
        return False
    if clocks is not None and not (isinstance(clocks, dict) and all(number(clocks.get(c, 0), -1e12) for c in 'wb')):
        return False
    if result is not None and not (isinstance(result, list) and len(result) == 2
                                   and all(isinstance(x, str) and len(x) <= 100 and x.isprintable() for x in result)):
        return False
    return isinstance(msg.get('moves') or "", str) and isinstance(msg.get('hw', True), bool)


# how long to wait before the next heartbeat: it doubles for every HEARTBEAT_BACKOFFS heartbeats in a row that nobody
# answered, so a long wait doesn't use up the message service's limits; after the game it is twice that
def heartbeatInterval(quiet, gameOver):
    return HEARTBEAT_MS * 2 ** min(quiet, HEARTBEAT_BACKOFFS) * (2 if gameOver else 1)


# the color that lost on time in a result, or None when it isn't one
def timeoutLoser(result):
    if result and result[0] == "White wins on time":
        return 'b'
    if result and result[0] == "Black wins on time":
        return 'w'
    return None


def isNumber(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


# whether a state is taken as it is (judgeState's 'joining'): when nothing of the game has been taken yet, and also
# for the rest of the room's history, until our own sync_request comes back (joinedAt; sent: the state's server time),
# as long as nothing of ours has changed since the last state adopted. The history can arrive over several frames,
# and an early state of it adopted first must not shut out the later ones that hold our own moves.
def joiningState(nothingTaken, unchanged, joinedAt, sent):
    if nothingTaken:
        return True
    return bool(unchanged and isNumber(sent) and (joinedAt is None or sent <= joinedAt))


# whether a message was sent after we joined the room (our sync_request came back at joinedAt): a request or an
# offer from before it belongs to the room's history, and the game has gone on since
def sentAfterJoin(joinedAt, sent):
    return isNumber(joinedAt) and isNumber(sent) and sent > joinedAt


# clocks (ms) of a state sent at server time `sent`, at server time `now` (seconds): the side to move has been
# paying since. A game that hasn't begun or has ended has no running clock.
def clocksAfterWait(clocks, codes, sent, now, result):
    if not codes or result or not isNumber(sent) or not isNumber(now) or now <= sent:
        return clocks
    side = 'w' if len(codes) % 2 == 0 else 'b'
    waited = clocks.copy()
    waited[side] = max(0, waited[side] - int((now - sent) * 1000))
    return waited


# Why a state from the opponent can't be taken as the next step of the game, or None when it can. Anyone who has the
# room's code can post to it, and the opponent has their own interest, so a state counts only when the opponent can
# really have caused it: its moves are legal; what it adds to the game (or the new game) is the opponent's own moves;
# it takes moves back only if we asked; and its result is the opponent resigning, a draw we offered, or a time-out
# the clocks show. view describes our game: 'game', 'moves' (codes), 'result' (or None), 'color' (ours), 'joining'
# (we have taken nothing of the game yet, so there is nothing to protect), 'undoAsked', 'drawOffered', 'clocks'.
def judgeState(state, view):
    codes = str(state.get('moves') or "").split()
    fresh = state['game'] != view['game']  # the next game: what we had is over
    mine = [] if fresh else view['moves']
    joining = view['joining']
    loose = fresh or joining
    opponent = 'b' if view['color'] == 'w' else 'w'
    board = GameState()
    for code in codes:
        move = board.findMoveByCode(code, board.getValidMoves())
        if move is None:
            return "has an illegal move (%s)" % code
        board.makeMove(move)
    common = 0
    while common < min(len(mine), len(codes)) and mine[common] == codes[common]:
        common += 1
    if not joining:
        if len(mine) > common and not view['undoAsked']:
            return "takes moves back that nobody agreed to"
        for ply in range(common, len(codes)):
            if ('w' if ply % 2 == 0 else 'b') != opponent:
                return "plays a move of ours"
    result = state.get('result')
    claimed = (str(result[0]), str(result[1])) if isinstance(result, list) and len(result) == 2 else None
    current = view['result']
    if claimed is None:
        # a game that ended stays ended; only a time-out against the opponent is undone, by their move
        if current is not None and not loose and not (timeoutLoser(current) == opponent and len(codes) > len(mine)):
            return "ends the end of the game"
        return None
    if current is not None and claimed == tuple(current) and not fresh and codes == mine:
        return None  # the game exactly as we have it (their heartbeat after a draw or our resignation): nothing new
    if current is not None and claimed != current and not loose:
        return "changes the result of the game"
    if claimed == resignationResult(opponent) or (joining and claimed == resignationResult(view['color'])):
        return None
    if claimed == ('Draw by agreement', '1/2-1/2'):
        return None if view['drawOffered'] or joining else "claims a draw we never agreed to"
    stateClocks = state.get('clocks') if isinstance(state.get('clocks'), dict) else None
    for flagged in 'wb':
        if claimed == timeoutResult(board, flagged):
            if joining:
                return None
            if flagged == view['color']:
                clock = view['clocks'].get(flagged, 0)
            else:
                clock = stateClocks.get(flagged, 1e9) if stateClocks else 1e9
            if clock <= TIMEOUT_GRACE_MS:
                return None
    return "claims a result nobody can have caused (%s)" % claimed[0]


# what the online status line says: (text, palette key of its color, note for the opponent's name or None)
# role: ours; opponentSeen: server time of the opponent's latest message (None before any); serverTime: the latest
# server time of any message in the room, ours included (we ping when quiet, so it keeps up); networkStatus: net.last_status
def presenceStatus(role, opponentSeen, serverTime, networkStatus):
    if "HEALTHY" not in networkStatus and "READY" not in networkStatus:
        return "Connecting to the server...", 'warning', None
    if opponentSeen is None:
        if role == 'host':
            return "Waiting for your opponent: send the link or the code", 'textDim', "not here yet"
        return "Waiting for the host to answer...", 'textDim', "not here yet"
    silent = serverTime - opponentSeen
    if silent <= OPPONENT_GONE_SECONDS:
        return "Opponent connected", 'success', None
    return "Opponent silent for %d min: they may have left" % max(1, silent // 60), 'error', "may have left"


COPY_WAIT_MS = 3000  # browser: how long Copy link waits for the clipboard's answer before saying it failed


# the link that opens the game with the room's Join prompt (site: browser.siteUrl(), the public site on desktop)
def inviteUrl(site, code):
    return site + ('&' if '?' in site else '?') + 'room=' + code


# the QUICK_CHAT index a received message shows, or None: only a chat from the opponent's role with a known id,
# sent within CHAT_FRESH_SECONDS of the room's latest server time and of when we joined (joinedAt; None while
# we haven't heard our own sync_request back: until then the room's history is still arriving)
def incomingChat(msg, opponentRole, serverTime, joinedAt):
    if msg.get('type') != 'chat' or msg.get('role') != opponentRole:
        return None
    index, sent = msg.get('id'), msg.get('_time')
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < len(QUICK_CHAT):
        return None
    if not isNumber(sent) or not isinstance(serverTime, (int, float)):
        return None
    if not isinstance(joinedAt, (int, float)) or sent < joinedAt - CHAT_FRESH_SECONDS:
        return None
    return index if serverTime - sent <= CHAT_FRESH_SECONDS else None


# whether another chat message may go out now (ticks), the last one having gone at lastSent (None: none yet)
def chatReady(now, lastSent):
    return lastSent is None or now - lastSent >= config.CHAT_INTERVAL_MS


# modules that use this one at import time: imported last, so this one is complete by then
import accountwindow  # noqa: E402

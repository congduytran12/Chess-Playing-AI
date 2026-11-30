"""The hint that plays for a win against Impossible (searchWinningHint) and its experiments: an opponent model that
predicts the computer's reply (predictor), steering toward what it misjudges, and keeping pieces on in a level position.
tools/hint_match.py measures them (policies win, exploit, steer, keep, keep-game). None beat the game's plain hint, so
the game doesn't use this module (see tools/hint_match_results.md). Imported with game/ on the path."""
import atexit

import chessAi
import stockfish
from stockfish import (ALTERNATIVE_LINES, ALTERNATIVE_MARGIN, LEVEL_ELO, PIECE_WEIGHT, REPETITION_MARGIN, alternativeHolds, checkAlternativeDetailed, moveCodes, nonRepetitionMoves, searchHintPosition, stockfishChoice)

# the opponent model of the hint that plays for a win (searchWinningHint): the computer's own build and settings, kept
# apart from stockfish.engine so a prediction never touches the computer's hash; it starts on the first hint that uses it
predictor = stockfish.Engine(channel='predict')
atexit.register(lambda: predictor.close())


# --- the hint that plays for a win (searchWinningHint): Stockfish against Stockfish draws most games, so of the moves
# that lose (almost) nothing against the best one, the hint prefers the one most likely to win, and steers away from
# the rules that end a game in a draw (repetition, 50 moves, stalemate). Every move it prefers over the best one is
# searched again on its own first. The constants are tuned with tools/hint_match.py.
PHASE_MARGIN = {'opening': 0.20, 'middlegame': 0.30, 'endgame': 0.15, 'pawns': 0.05}  # pawns below the best move
WINNING_EVAL, CLEAR_EVAL, LOSING_EVAL = 2.0, 1.0, -1.5  # convert a win (margin 0), keep an edge (half), swindle (1.5x)
VERIFY_SLACK = 0.15  # a verified alternative may score this much more below the best than the margin
KEEP_EDGE = 0.5  # with the best move this far ahead, an alternative must stay above KEEP_EDGE_FLOOR when verified
KEEP_EDGE_FLOOR = 0.2
DRAW_VALUE = 0.35  # a draw counts this much of a win (a draw is what Stockfish against Stockfish gets anyway)
SWITCH_MIN = 12  # per mille: another move is played only when it beats the best move by this much
MAX_VERIFY = 2  # alternatives searched again on their own
VERIFY_FRACTION = 0.4  # ... each for this share of the hint's seconds
REPEAT_PENALTY = 25  # per mille, for a move that brings back a position already seen (when not behind)
DRIFT_PLIES, DRIFT_BONUS_MAX = 40, 40  # plies without a pawn move or capture before a pawn move earns a bonus
QUEEN_TRADE_PENALTY = 10  # per mille, for trading queens in a level middlegame (without keep: see keepPenalty)
# --- keeping winning chances on the board (searchWinningHint's keep): Stockfish's chances assume an equal opponent, so
# they barely mind a trade in a level position, but against a weaker one every trade removes chances to go wrong, and
# the draws are dead endings. In a level position a move that starts a trade (a capture the expected reply takes back)
# pays per PIECE_WEIGHT of the piece traded, a pawn trade in an ending pays its own, and a move into a known drawish
# ending (drawishEnding) pays more. A recapture never pays: it only finishes a trade the opponent started.
KEEP_LEVEL = (-0.1, 0.6)  # pawns: the best move's score range in which trades are avoided (not behind, not winning)
# candidates' chances barely differ in a level position (their utility within a few per mille), so a trade must pay
# more than SWITCH_MIN on its own for a move that doesn't start one to be played instead
KEEP_TRADE_BASE = SWITCH_MIN + 4  # per mille, for starting any piece trade
SIMPLIFY_PER_WEIGHT = {'opening': 8, 'middlegame': 8, 'endgame': 5, 'pawns': 0}  # per mille per PIECE_WEIGHT beyond 1
PAWN_TRADE_PENALTY = SWITCH_MIN + 4  # per mille, for starting a pawn trade in an ending
DRAWISH_PENALTY = 25  # per mille, for a move (and its expected reply) into a drawish ending


def _pawns(gs):
    """{'w': [files of White's pawns], 'b': [...]}."""
    found = {'w': [], 'b': []}
    for row in gs.board:
        for col, square in enumerate(row):
            if square[1:] == 'p':
                found[square[0]].append(col)
    return found


def drawishEnding(gs):
    """Whether the position is an ending that is hard to win against good defence: bishops of opposite colours
    (and nothing else besides pawns, at most one pawn apart), rooks only with equal pawns all on one wing, or no pawns
    at all with equal pieces."""
    pieces = {'w': [], 'b': []}
    for r, row in enumerate(gs.board):
        for c, square in enumerate(row):
            if square != '--' and square[1] not in 'Kp':
                pieces[square[0]].append((square[1], (r + c) % 2))
    pawns = _pawns(gs)
    kinds = {side: sorted(kind for kind, _ in pieces[side]) for side in pieces}
    if kinds['w'] == kinds['b'] == ['B']:
        return pieces['w'][0][1] != pieces['b'][0][1] and abs(len(pawns['w']) - len(pawns['b'])) <= 1
    if kinds['w'] == kinds['b'] and kinds['w'] and set(kinds['w']) == {'R'}:
        files = pawns['w'] + pawns['b']
        return len(pawns['w']) == len(pawns['b']) and (all(f <= 3 for f in files) or all(f >= 4 for f in files))
    if not pawns['w'] and not pawns['b'] and kinds['w'] and kinds['b']:
        weight = {side: sum(PIECE_WEIGHT.get(kind, 0) for kind in kinds[side]) for side in kinds}
        return weight['w'] == weight['b']
    return False


def keepPenalty(gs, move, expected, phase):
    """The penalty (per mille) for move in a level position under keep: starting a trade (a capture that the
    expected reply, a code or None, takes back on the same square; never a recapture), by the piece traded, and moving
    (with that reply) into a drawishEnding the position isn't in already. gs is played on and set back."""
    last = gs.moveLog[-1] if gs.moveLog else None
    recapture = (last is not None and last.pieceCaptured != '--'
                 and (last.endRow, last.endCol) == (move.endRow, move.endCol))
    alreadyDrawish = drawishEnding(gs)
    gs.makeMove(move)
    try:
        reply = gs.findMoveByCode(expected, gs.getValidMoves()) if expected else None  # None unless legal
        if reply is not None:
            gs.makeMove(reply)
            try:
                drawish = drawishEnding(gs)
            finally:
                gs.undoMove()
        else:
            drawish = drawishEnding(gs)
    finally:
        gs.undoMove()
        gs.getValidMoves()
    penalty = 0
    if (move.pieceCaptured != '--' and not recapture and reply is not None
            and (reply.endRow, reply.endCol) == (move.endRow, move.endCol)):
        kind = move.pieceCaptured[1]
        if kind == 'p':
            penalty += PAWN_TRADE_PENALTY if phase in ('endgame', 'pawns') else 0
        else:
            penalty += KEEP_TRADE_BASE + SIMPLIFY_PER_WEIGHT[phase] * (PIECE_WEIGHT.get(kind, 1) - 1)
    return penalty + (DRAWISH_PENALTY if drawish and not alreadyDrawish else 0)


def materialWeight(gs):
    """Both sides' pieces by PIECE_WEIGHT (a full set weighs 12 a side)."""
    return sum(PIECE_WEIGHT.get(square[1], 0) for row in gs.board for square in row if square != '--')


def gamePhase(gs):
    if len(gs.moveLog) < 20 and gs.startFen is None:
        return 'opening'
    weight = materialWeight(gs)
    if weight == 0:
        return 'pawns'
    return 'endgame' if weight < 14 else 'middlegame'


def winMargin(phase, best):
    """How far below the best move's score (pawns) another move may score and still be played to win."""
    margin = PHASE_MARGIN[phase]
    if best >= WINNING_EVAL:
        return 0.0
    if best >= CLEAR_EVAL:
        return margin / 2
    if best <= LOSING_EVAL:
        return min(ALTERNATIVE_MARGIN, margin * 1.5)
    return margin


def drawValue(best):
    return 0.5 if best < -REPETITION_MARGIN else DRAW_VALUE  # behind, a draw is worth its usual half


def utility(wdl, best):
    """A move's worth in per mille from its (win, draw, loss) chances: wins, plus draws at drawValue."""
    return wdl[0] + drawValue(best) * wdl[1]


def quietPlies(gs):
    """Plies since the last pawn move or capture (the 50-move rule's count)."""
    count = 0
    for move in reversed(gs.moveLog):
        if move.pieceMoved[1] == 'p' or move.pieceCaptured != '--':
            break
        count += 1
    return count


def endsInDraw(gs, move, history):
    """Whether playing move ends the game in a draw: stalemate, too little material, 50 moves, or a third repetition.
    gs is played on and set back."""
    gs.makeMove(move)
    try:
        if not gs.getValidMoves():
            return not gs.inCheck
        return (gs.insufficientMaterial() or gs.fiftyMoveRuleReached()
                or list(history).count(gs.getPositionKey()) >= 2)
    finally:
        gs.undoMove()
        gs.getValidMoves()


def allowsRepetitionClaim(gs, move, history):
    """Whether, after move, the opponent has a reply that repeats a position a third time (the computer claims such a
    draw when playing on scores worse than REPETITION_MARGIN). gs is played on and set back."""
    gs.makeMove(move)
    try:
        seen = list(history) + [gs.getPositionKey()]
        for reply in gs.getValidMoves():
            gs.makeMove(reply)
            repeated = seen.count(gs.getPositionKey()) >= 2
            gs.undoMove()
            if repeated:
                return True
        return False
    finally:
        gs.undoMove()
        gs.getValidMoves()


def candidateWorth(cand, best, quiet):
    """A candidate's worth for pickWinningMove (per mille), and its draw-adjusted wdl."""
    wdl = cand['wdl'] or (0, 1000, 0)
    if cand.get('endsInDraw') or (cand.get('allowsClaim') and (cand.get('verified') if cand.get('verified')
                                                               is not None else cand['multiScore']) > REPETITION_MARGIN):
        wdl = (0, 1000, 0)
    worth = utility(wdl, best)
    if cand.get('repeats') and best >= 0:
        worth -= REPEAT_PENALTY
    if 'keepPenalty' in cand:  # keep: replaces the queen trade rule
        if KEEP_LEVEL[0] <= best <= KEEP_LEVEL[1]:
            worth -= cand['keepPenalty']
    elif cand.get('tradesQueens') and abs(best) <= 0.5 and cand.get('phase') == 'middlegame':
        worth -= QUEEN_TRADE_PENALTY
    if cand.get('pawnPush') and quiet >= DRIFT_PLIES and best >= -0.3:
        worth += min(DRIFT_BONUS_MAX, 10 + (quiet - DRIFT_PLIES) / 2)
    return worth + cand.get('trapBonus', 0) + cand.get('misjudgeBonus', 0), wdl


def pickWinningMove(cands, phase, quiet=0):
    """The move to play among cands (dicts: 'code', 'multiScore' (pawns, from the multi-line search), 'wdl', 'isBest'
    for the best line, 'verified' (pawns, its own search; None: not searched again), and flags 'endsInDraw',
    'allowsClaim', 'repeats', 'tradesQueens', 'pawnPush', 'trapBonus'). Another move than the best is played only when
    it is within winMargin of the best, searched again and still safe (alternativeHolds), and worth SWITCH_MIN more.
    (the chosen candidate, its worth, the best one's worth)."""
    best = next(c for c in cands if c.get('isBest'))
    top = best['multiScore']
    margin = winMargin(phase, top)
    bestWorth, _ = candidateWorth(dict(best, phase=phase), top, quiet)
    chosen, chosenWorth = best, bestWorth
    for cand in cands:
        if cand is best or cand['multiScore'] < top - margin or abs(cand['multiScore']) >= chessAi.MATE_THRESHOLD:
            continue
        verified = cand.get('verified')
        if not alternativeHolds(verified, top, min(ALTERNATIVE_MARGIN, margin + VERIFY_SLACK)):
            continue
        if top >= KEEP_EDGE and verified <= KEEP_EDGE_FLOOR:
            continue  # never give an edge away for equality
        worth, _ = candidateWorth(dict(cand, phase=phase), top, quiet)
        if worth >= chosenWorth + (SWITCH_MIN if chosen is best else 0) and worth >= bestWorth + SWITCH_MIN:
            chosen, chosenWorth = cand, worth
    return chosen, chosenWorth, bestWorth


MULTI_FRACTION = 0.6  # the multi-line search for alternatives gets this share of the hint's seconds
# searchWinningHint's shares of the hint's seconds: 'full' as measured by tools/hint_match.py (about 2.4x in all),
# 'game' fitting a hint in the game (1.3x: the main search, the multi-line search, one search of an alternative)
HINT_BUDGETS = {'full': {'main': 1.0, 'multi': MULTI_FRACTION, 'verify': VERIFY_FRACTION, 'checks': MAX_VERIFY},
                'game': {'main': 0.70, 'multi': 0.35, 'verify': 0.25, 'checks': 1}}

# --- the opponent model: at Impossible the computer plays Stockfish's best move at full strength for its level's
# seconds, so asking the same engine (predictor) the same question predicts its reply. Of the moves the hint may play,
# one after which the computer's predicted reply is a mistake (by the hint engine's judgement) earns a bonus: a
# two-ply look ahead against the opponent actually there, where Stockfish's own search assumes perfect replies.
# Safety is unchanged: the margin and the search of its own still decide what may be played at all.
PREDICT_LEVELS = {len(chessAi.LEVELS) - 1}  # levels whose replies are predictable (a strength-limited Stockfish's aren't)
PREDICT_LINES = 3  # the best move and alternatives within the margin whose replies are predicted
PREDICT_FRACTION = 1.0  # of the computer's own seconds per prediction (all of it: the same search as the computer's)
EXPLOIT_FRACTION = 0.15  # of the hint's seconds, to search the position after a move and its predicted reply
EXPLOIT_MIN = 0.3  # pawns the predicted reply must give away before it counts as a mistake (above two searches' noise)
EXPLOIT_MAX = 150  # per mille: the largest bonus


async def predictReply(gs, move, level, history=(), fraction=PREDICT_FRACTION):
    """The computer's predicted reply (a Move) to move at level, by the predictor and findBestMove's rules
    (stockfishChoice), or None: the move ends the game or the predictor can't answer. gs is played on and set back."""
    if not await predictor.ready(0):
        return None
    gs.makeMove(move)
    try:
        validMoves = gs.getValidMoves()
        if not validMoves:
            return None
        if len(validMoves) == 1:
            return validMoves[0]
        seen = list(history) + [gs.getPositionKey()]
        candidates = nonRepetitionMoves(gs, validMoves, seen)
        chosen = await stockfishChoice(predictor, gs, validMoves, candidates, level,
                                       chessAi.LEVELS[level][1] * fraction)
        return chosen[0] if chosen else None
    finally:
        gs.undoMove()
        gs.getValidMoves()


async def searchAfterReply(gs, move, reply, seconds, history=()):
    """The hint engine's (score in pawns, (win, draw, loss) per mille or None) for the side playing move, after move
    and reply; (None, None) when it can't search. A reply that ends the game is scored by the rules (mate, stalemate,
    a third repetition with history, 50 moves, too little material), not searched. gs is played on and set back."""
    gs.makeMove(move)
    made = 1
    try:
        seen = list(history) + [gs.getPositionKey()]
        gs.makeMove(reply)
        made = 2
        if not gs.getValidMoves():
            return ((-chessAi.CHECKMATE, (0, 0, 1000)) if gs.inCheck else (chessAi.STALEMATE, (0, 1000, 0)))
        if seen.count(gs.getPositionKey()) >= 2 or gs.fiftyMoveRuleReached() or gs.insufficientMaterial():
            return 0.0, (0, 1000, 0)
        found = await stockfish.hintEngine.go(moveCodes(gs), seconds, start=gs.startFen)
        if not found or found[1] is None:
            return None, None
        return found[1], stockfish.hintEngine.lastWdl
    finally:
        for _ in range(made):  # only the moves made: one of them can raise
            gs.undoMove()
        gs.getValidMoves()


def exploitBonus(cand, best):
    """The bonus (per mille) cand earns from the computer's predicted reply: the gain in worth (utility) from the
    position after cand to the one after the reply, when the reply is not the one Stockfish's own line expects
    ('expected') and gives away at least EXPLOIT_MIN pawns against cand's own score (its search of its own when it had
    one), at most EXPLOIT_MAX; 0 without a prediction."""
    after, afterWdl = cand.get('afterScore'), cand.get('afterWdl')
    if after is None or afterWdl is None or (cand.get('expected') is not None
                                             and cand.get('predicted') == cand['expected']):
        return 0
    own = cand['verified'] if cand.get('verified') is not None else cand['multiScore']
    if after - own < EXPLOIT_MIN:
        return 0
    gain = utility(afterWdl, best) - utility(cand['wdl'] or (0, 1000, 0), best)
    return max(0, min(EXPLOIT_MAX, round(gain)))


# --- steering toward positions the computer misjudges: its engine (the Lite build, a smaller net, a shorter search)
# sees some positions differently from the hint engine. Of the moves the hint may play, one whose position the
# computer's engine rates clearly worse for the hint than the hint engine does earns a bonus: the computer heads for it
# or lets it happen while misjudging it. Unlike predictReply this needs no exact prediction, only the computer's view.
MISJUDGE_PHASES = ('opening', 'middlegame')
MISJUDGE_LINES = 4  # the best move and alternatives within the margin that the computer's engine looks at
MISJUDGE_FRACTION = 0.1  # of the computer's own seconds, for its quick look at the position after a move
MISJUDGE_MIN = 0.1  # pawns the computer's engine must underrate the position by (13% of candidates, measured)
MISJUDGE_WEIGHT = 100  # per mille per pawn beyond MISJUDGE_MIN
MISJUDGE_MAX = 60  # per mille: the largest bonus


async def computerView(gs, move, level):
    """The computer's engine's score (pawns) of the position after move, for the side playing it, from a quick
    search (MISJUDGE_FRACTION of its level's seconds), or None. gs is played on and set back."""
    gs.makeMove(move)
    try:
        if not gs.getValidMoves():
            return None
        found = await predictor.go(moveCodes(gs), chessAi.LEVELS[level][1] * MISJUDGE_FRACTION, LEVEL_ELO[level],
                                   start=gs.startFen)
        return -found[1] if found and found[1] is not None else None
    finally:
        gs.undoMove()
        gs.getValidMoves()


def misjudgeBonus(cand):
    """The bonus (per mille) for a move whose position the computer's engine ('computerView') rates below the hint
    engine's own score of it (its search of its own when it had one) by more than MISJUDGE_MIN, at most MISJUDGE_MAX."""
    view = cand.get('computerView')
    if view is None or abs(view) >= chessAi.MATE_THRESHOLD:
        return 0
    own = cand['verified'] if cand.get('verified') is not None else cand['multiScore']
    if abs(own) >= chessAi.MATE_THRESHOLD:
        return 0
    return max(0, min(MISJUDGE_MAX, round(MISJUDGE_WEIGHT * (own - view - MISJUDGE_MIN))))


async def searchWinningHint(gs, validMoves, seconds, history=(), opponent=None, steer=False, keep=False,
                            budget='full'):
    """The hint that plays for a win. The best move comes from the hint's usual search (searchHintPosition, the full
    seconds, so it is never weaker than the plain hint); unless the game is already won, a multi-line search
    (ALTERNATIVE_LINES, with win/draw/loss chances, MULTI_FRACTION of the seconds) offers alternatives, scored against
    the best by their distance from that search's own top line; the ones that could beat the best move are searched
    again on their own (at most MAX_VERIFY), then pickWinningMove chooses. opponent: the computer's level when the hint
    is for a game against it; at PREDICT_LEVELS the computer's predicted replies add their bonus (exploitBonus), and
    with steer (in MISJUDGE_PHASES) so does the computer's misjudging of the position after a move (misjudgeBonus);
    with keep, trades and drawish endings in a level position cost their keepPenalty. gs is
    a copy the caller owns. {'move', 'score', 'best' (Stockfish's top move), 'bestScore', 'wdl', 'reason': 'best',
    'winning', 'exploit', 'steer', 'keep', 'drift' or 'draw', 'predicted' (the computer's predicted reply to the move, a
    code, or None), 'trapBonus', 'misjudgeBonus', 'keepPenalty' (of the move played), 'spentSeconds' (the hint
    engine's seconds asked)}. budget: HINT_BUDGETS' shares of seconds for its searches."""
    shares = HINT_BUDGETS[budget]
    spent = seconds * shares['main']
    score, move, _ = await searchHintPosition(gs, validMoves, spent, history=history)
    plain = {'move': move, 'score': score, 'best': move, 'bestScore': score, 'wdl': None, 'reason': 'best',
             'predicted': None, 'trapBonus': 0, 'misjudgeBonus': 0, 'keepPenalty': 0, 'spentSeconds': spent}
    if (move is None or score is None or len(validMoves) <= 2 or stockfish.hintEngine.state != 'ready'
            or abs(score) >= WINNING_EVAL):
        return plain
    candidates = nonRepetitionMoves(gs, validMoves, history)
    if move not in candidates:  # it takes a repetition: the draw is better than playing on
        return dict(plain, wdl=(0, 1000, 0), reason='draw')
    bestWdl, bestPv = stockfish.hintEngine.lastWdl, list(stockfish.hintEngine.lastPv)
    spent += seconds * shares['multi']
    plain['spentSeconds'] = spent
    found = await stockfish.hintEngine.go(moveCodes(gs), seconds * shares['multi'], start=gs.startFen,
                                multipv=ALTERNATIVE_LINES, search_moves=[m.getCode() for m in candidates])
    if not found or len(found) < 3 or not found[2]:
        return plain
    lines = found[2]
    expected = dict(stockfish.hintEngine.lastReplies)  # the reply each line expects
    if len(bestPv) > 1 and bestPv[0] == move.getCode():
        expected[bestPv[0]] = bestPv[1]  # the best move's, from its own (longer) search
    top, bestCode = score, move.getCode()
    phase, quiet = gamePhase(gs), quietPlies(gs)

    def candidate(code, multiScore, wdl, isBest):
        m = gs.findMoveByCode(code, validMoves)
        if m is None:
            return None
        entry = {'code': code, 'move': m, 'multiScore': multiScore, 'wdl': wdl, 'isBest': isBest, 'verified': None,
                'expected': expected.get(code),
                'endsInDraw': endsInDraw(gs, m, history), 'allowsClaim': allowsRepetitionClaim(gs, m, history),
                'repeats': _repeats(gs, m, history),
                'tradesQueens': m.pieceMoved[1] == 'Q' and m.pieceCaptured[1:] == 'Q',
                'pawnPush': m.pieceMoved[1] == 'p' and m.pieceCaptured == '--'}
        if keep:
            entry['keepPenalty'] = keepPenalty(gs, m, entry['expected'], phase)
        return entry
    bestLine = next((line for line in lines if line[0] == bestCode), None)
    cands = [candidate(bestCode, top, (bestLine[2] if bestLine and bestLine[2] else bestWdl), True)]
    for code, lineScore, wdl in lines:
        if code != bestCode:
            cand = candidate(code, top + (lineScore - lines[0][1]), wdl, False)
            if cand:
                cands.append(cand)
    if cands[0]['wdl'] is None:
        return plain
    margin = winMargin(phase, top)
    if opponent in PREDICT_LEVELS and await predictor.ready(0):
        # the computer's predicted reply to the best move and to the alternatives within the margin
        playable = [c for c in cands if c['isBest'] or (c['multiScore'] >= top - margin
                                                        and abs(c['multiScore']) < chessAi.MATE_THRESHOLD)]
        for cand in playable[:PREDICT_LINES]:
            reply = await predictReply(gs, cand['move'], opponent, history)
            if reply is None:
                continue
            cand['predicted'] = reply.getCode()
            cand['afterScore'], cand['afterWdl'] = await searchAfterReply(gs, cand['move'], reply,
                                                                          seconds * EXPLOIT_FRACTION, history)
            cand['trapBonus'] = exploitBonus(cand, top)
    if (steer and opponent is not None and phase in MISJUDGE_PHASES and len(chessAi.LEVELS) > opponent >= 0
            and await predictor.ready(0)):
        playable = [c for c in cands if c['isBest'] or (c['multiScore'] >= top - margin
                                                        and abs(c['multiScore']) < chessAi.MATE_THRESHOLD)]
        for cand in playable[:MISJUDGE_LINES]:
            cand['computerView'] = await computerView(gs, cand['move'], opponent)
            cand['misjudgeBonus'] = misjudgeBonus(cand)
    # search again only the alternatives that could be played: within the margin and, on their multi-line chances
    # (and the computer's predicted reply), worth more than the best move
    bestWorth, _ = candidateWorth(dict(cands[0], phase=phase), top, quiet)
    hopeful = [c for c in cands[1:] if c['multiScore'] >= top - margin and abs(c['multiScore']) < chessAi.MATE_THRESHOLD
               and candidateWorth(dict(c, phase=phase), top, quiet)[0] >= bestWorth + SWITCH_MIN]
    hopeful.sort(key=lambda c: -candidateWorth(dict(c, phase=phase), top, quiet)[0])
    for cand in hopeful[:shares['checks']]:
        spent += seconds * shares['verify']
        verified, wdl, reply = await checkAlternativeDetailed(gs, cand['move'], seconds * shares['verify'])
        cand['verified'] = verified
        if wdl:
            cand['wdl'] = wdl
        if reply:
            cand['expected'] = reply
            if keep:
                cand['keepPenalty'] = keepPenalty(gs, cand['move'], reply, phase)
        if 'afterScore' in cand:
            cand['trapBonus'] = exploitBonus(cand, top)  # against its own search's score and chances
        if 'computerView' in cand:
            cand['misjudgeBonus'] = misjudgeBonus(cand)
    chosen, chosenWorth, bestWorth = pickWinningMove(cands, phase, quiet)
    reason = 'best'
    if not chosen['isBest']:
        trap = chosen.get('trapBonus', 0) - cands[0].get('trapBonus', 0)
        misjudge = chosen.get('misjudgeBonus', 0) - cands[0].get('misjudgeBonus', 0)
        if trap > 0 and chosenWorth - trap < bestWorth + SWITCH_MIN:
            reason = 'exploit'  # played for the computer's predicted mistake, not for Stockfish's own chances
        elif misjudge > 0 and chosenWorth - misjudge < bestWorth + SWITCH_MIN:
            reason = 'steer'  # played for a position the computer misjudges
        elif (keep and KEEP_LEVEL[0] <= top <= KEEP_LEVEL[1]
              and 0 < cands[0].get('keepPenalty', 0) - chosen.get('keepPenalty', 0)
              and chosenWorth < bestWorth + cands[0].get('keepPenalty', 0) - chosen.get('keepPenalty', 0) + SWITCH_MIN):
            reason = 'keep'  # played to keep the pieces (or out of a drawish ending), not for Stockfish's own chances
        else:
            reason = 'drift' if chosen['pawnPush'] and quiet >= DRIFT_PLIES else 'winning'
    return {'move': chosen['move'], 'score': chosen['verified'] if chosen['verified'] is not None
            else chosen['multiScore'], 'best': cands[0]['move'], 'bestScore': top, 'wdl': chosen['wdl'],
            'reason': reason, 'predicted': chosen.get('predicted'), 'trapBonus': chosen.get('trapBonus', 0),
            'misjudgeBonus': chosen.get('misjudgeBonus', 0), 'spentSeconds': spent,
            'keepPenalty': chosen.get('keepPenalty', 0) if KEEP_LEVEL[0] <= top <= KEEP_LEVEL[1] else 0}  # if it counted


def _repeats(gs, move, history):
    """Whether move brings back a position already in history (once or more)."""
    gs.makeMove(move)
    try:
        return gs.getPositionKey() in history
    finally:
        gs.undoMove()

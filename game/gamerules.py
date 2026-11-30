"""Game results and judgements outside the rules engine: draws by repetition, outcomes, resignation and time-outs,
premoves, and the analysis marks (??, ?, ?!) of a finished game."""
import chessAi
from engine import GameState
from config import EVAL_CAP, MOVE_MARKS


# ply -> (mark, pawns lost) for the analysed moves that lost enough against the best move
def moveMarks(analysis, moveLog):
    marks = {}
    evals = analysis['evals']
    for i in range(min(len(moveLog), len(evals) - 1)):
        if analysis['best'][i] == moveLog[i].getCode():
            continue  # the best move can't be a mistake, whatever deeper searches say
        sign = 1 if i % 2 == 0 else -1  # White moves on even plies
        loss = sign * (capEval(evals[i]) - capEval(evals[i + 1]))
        for threshold, mark in MOVE_MARKS:
            if loss >= threshold:
                marks[i] = (mark, loss)
                break
    return marks


def capEval(score):
    return max(-EVAL_CAP, min(EVAL_CAP, score))


# evaluation from White's point of view: "+1.3", or "#3" / "-#3" for a forced mate
def formatEval(score):
    if abs(score) > chessAi.MATE_THRESHOLD:
        moves = max(1, (chessAi.CHECKMATE - abs(score) + 1) // 2)
        return ("#" if score > 0 else "-#") + str(moves)
    return "%+.1f" % score


# a separate GameState with the same moves, for searching in the background while gs stays on screen
def copyGame(gs):
    board = GameState()
    for move in gs.moveLog:
        board.makeMove(move)
    return board


# the moves the player (not to move in gs) could choose as a premove: those that would be legal if it were their
# turn now. En passant is left out (the opponent's coming move decides it), and so is taking the king (when the
# player is giving check), which can never become legal
def premoveMoves(gs):
    board = copyGame(gs)
    board.whiteToMove = not board.whiteToMove
    board.enpasantPossible = ()
    return [move for move in board.getValidMoves() if move.pieceCaptured[1:] != 'K']


# what becomes of a premove (start, end) once it's the player's turn: the legal move to play (a promotion stays
# a queen), or None when it isn't legal any more and is dropped
def resolvePremove(premove, validMoves):
    start, end = premove
    for move in validMoves:
        if (move.startRow, move.startCol) == tuple(start) and (move.endRow, move.endCol) == tuple(end):
            return move
    return None


# keep one position key per ply plus the start position, so an undo just truncates the list
def updatePositionHistory(gs, positionHistory):
    del positionHistory[len(gs.moveLog) + 1:]
    if len(positionHistory) < len(gs.moveLog) + 1:
        positionHistory.append(gs.getPositionKey())


def getDrawReason(gs, positionHistory):
    if positionHistory and positionHistory.count(positionHistory[-1]) >= 3:
        return 'Draw by threefold repetition'
    if gs.fiftyMoveRuleReached():
        return 'Draw by 50-move rule'
    if gs.insufficientMaterial():
        return 'Draw by insufficient material'
    return None


# the score (for the side to move, in pawns) of a position where the game is over, for the analysis: checkmate,
# stalemate, or a draw by rule (threefold repetition, 50 moves, too little material), which ends the game there
# whatever an engine would make of playing on; None while the game goes on. moves: the position's legal moves,
# positionHistory: the position keys up to it, as getDrawReason reads them
def terminalScore(gs, moves, positionHistory):
    if not moves:
        return -chessAi.CHECKMATE if gs.inCheck else chessAi.STALEMATE
    if getDrawReason(gs, positionHistory):
        return chessAi.STALEMATE
    return None


# (text, PGN result) when the game is over, otherwise None; checkmate takes precedence over draws
def getOutcome(gs, positionHistory, gameResult):
    if gameResult is not None:
        return gameResult
    if gs.checkmate:
        return ('Black wins by checkmate', '0-1') if gs.whiteToMove else ('White wins by checkmate', '1-0')
    if gs.stalemate:
        return ('Stalemate', '1/2-1/2')
    reason = getDrawReason(gs, positionHistory)
    if reason:
        return (reason, '1/2-1/2')
    return None


def resignationResult(loser):
    if loser == 'w':
        return ('Black wins by resignation', '0-1')
    return ('White wins by resignation', '1-0')


# a flag fall loses, unless the opponent has only their king left
def timeoutResult(gs, flagged):
    winner = 'b' if flagged == 'w' else 'w'
    winnerHasMaterial = any(square[0] == winner and square[1] != 'K' for row in gs.board for square in row)
    if not winnerHasMaterial:
        return ('Draw: time out vs lone king', '1/2-1/2')
    if winner == 'w':
        return ('White wins on time', '1-0')
    return ('Black wins on time', '0-1')

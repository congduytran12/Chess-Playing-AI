"""What the LLM coach is asked about: a move of the analysis, one of the player's mistakes, a hint's winning try;
and how an alternative to a mistake's best move is judged."""
import asyncio
import chessAi
import i18n
import llm
import stockfish
from engine import GameState
import config
from config import ALTERNATIVE_LOSS
from gamerules import capEval, moveMarks


# whether a move other than the best is about as good in one of the player's mistakes: it loses less than an
# inaccuracy against the best move's score (both for the player, in pawns)
def alternativeSolves(best, score):
    return capEval(best) - capEval(score) < ALTERNATIVE_LOSS


# searches the position after a move the player tried in one of their mistakes (codes: the moves from its FEN), on a
# board of its own (a search makes and takes back moves), as the analysis did; True when it solves it too
async def judgeAlternative(mistake, codes):
    board = GameState.fromFen(mistake.fen)
    history = [board.getPositionKey()]
    for code in codes:
        board.makeMove(board.findMoveByCode(code, board.getValidMoves()))
        history.append(board.getPositionKey())
    moves = board.getValidMoves()
    if moves:
        score, _, _ = await stockfish.analyzePosition(board, moves, config.ANALYSIS_SECONDS, history=history)
    else:  # stalemate (a mate is the best move already)
        score = -chessAi.CHECKMATE if board.inCheck else chessAi.STALEMATE
    return alternativeSolves(mistake.score, -score)


# a move in algebraic notation with its + or # (getSan leaves it off), worked out on the board and put back
def sanWithCheck(board, move, moves):
    text = board.getSan(move, moves)
    board.makeMove(move)
    try:
        replies = board.getValidMoves()
        if board.inCheck:
            text += '+' if replies else '#'
    finally:
        board.undoMove()
    board.getValidMoves()
    return text


# what the coach is asked about the move that led to the shown position (ply moves in, at least one) of an analyzed
# game: the position before it, the move and the ones before it in algebraic notation, and what the analysis says
def explainMovePayload(moveLog, analysis, ply, lang):
    index = ply - 1
    board = GameState()
    first = max(0, index - llm.HISTORY_PLIES)  # the moves the coach is told
    fen, texts = None, []
    for i, move in enumerate(moveLog[:ply]):
        if i == index:
            fen = board.toFen()
        if i >= first:
            suffix = move.san[-1] if move.san and move.san[-1] in '+#' else ''
            texts.append(board.getSan(move, board.getValidMoves()) + suffix)
        board.makeMove(move)
    mark, loss = moveMarks(analysis, moveLog).get(index, (None, None))
    best, evals = analysis['bestSan'], analysis['evals']
    return llm.move_payload(lang, fen, texts[-1], texts[:-1], best[index], best[index + 1] if index + 1 < len(best)
                            else None, evals[index], evals[index + 1], mark, loss)


# what the coach is asked about one of the player's mistakes: the position (the player to move), the opponent's move
# before it, the move played and the best one, and, searched now on a board of its own as the analysis did, the best
# reply to the move played and how it scores for the player. Without a search (it fails) the reply is left out and the
# score is the best move's less what the move lost
async def mistakeFacts(mistake, lang):
    board = GameState.fromFen(mistake.fen)
    history = [board.getPositionKey()]
    moves = board.getValidMoves()
    opponent = board.findMoveByCode(mistake.moves[0], moves)
    moves = board.makeMoveWithSan(opponent, moves)
    history.append(board.getPositionKey())
    fen = board.toFen()
    bestSan = sanWithCheck(board, board.findMoveByCode(mistake.moves[1], moves), moves)
    played = board.findMoveByCode(mistake.played, moves)
    moves = board.makeMoveWithSan(played, moves)
    history.append(board.getPositionKey())
    reply, after = None, mistake.score - mistake.loss
    if moves:
        try:
            score, best, _ = await stockfish.analyzePosition(board, moves, config.ANALYSIS_SECONDS, history=history)
            reply, after = sanWithCheck(board, best, moves), -score  # the opponent's score, for the player
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print("Main: the reply to a mistake wasn't searched:", e)
    elif not board.inCheck:  # stalemate
        after = chessAi.STALEMATE
    return llm.mistake_payload(lang, fen, opponent.san, played.san, bestSan, reply, mistake.score, after, mistake.loss)


async def explainMistake(mistake, lang):
    return await llm.explain(await mistakeFacts(mistake, lang))


# a drawish position: the winning try beside the hint. Stockfish picks it by its own chances of winning, from the
# moves it rates nearly as well as its best, and searches it again on its own before it is shown
# (stockfish.searchWinningTry); the coach, when there is one, only explains the move, and without it the card says
# how much better its winning chances are. board is a copy of the game; hintMove the move already suggested, hintSan
# its notation, score the hint's score (for the side to move). Returns {'move', 'san', 'score', 'text', 'hint',
# 'open'}, or None when there is no winning try
async def hintWinningTry(board, history, hintMove, hintSan, score, historySans, lang):
    found = await stockfish.searchWinningTry(board, board.getValidMoves(), config.HINT_SECONDS, history=history,
                                             best=hintMove, score=score)
    if found is None:
        return None
    san = board.getSan(found['move'], board.getValidMoves())
    text = None
    if llm.enabled():
        try:
            text = await llm.explain(llm.hint_payload(lang, board.toFen(), san, historySans, found['score']))
        except asyncio.CancelledError:
            raise
        except Exception as error:  # the coach is unavailable: the try still shows, with its numbers
            print("Main: the coach could not explain the winning try -", error)
    if not text:
        text = i18n.tr(WINNING_TRY_TEXT % (round(found['wdl'][0] / 10), round(found['hintWdl'][0] / 10)))
    return {'move': found['move'], 'san': san, 'score': found['score'], 'text': text, 'hint': hintSan, 'open': True}


WINNING_TRY_TEXT = "Stockfish gives it %d winning chances in 100, against %d for the hint."


# the status line for a coach that failed: the service's own words can be long (a JSON body), so it keeps the start
def coachErrorText(error):
    detail = " ".join(str(error).split())
    return "Coach unavailable: " + (detail if len(detail) <= 70 else detail[:67] + "...")

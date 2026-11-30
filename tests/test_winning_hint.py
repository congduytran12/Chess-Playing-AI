# tools/winning_hint.py (the hint experiments tools/hint_match.py measures) against test_stockfish's stand-in engine
import asyncio
import os
import sys
import unittest
from unittest import mock

import support  # noqa: F401  (puts game/ on the path, turns the real Stockfish off)
import chessAi  # noqa: F401
import stockfish
from engine import GameState
import test_stockfish  # noqa: E402  (its stand-in engine; imported as a module so its tests run once)
from test_stockfish import HOLDING_ON, playedOut  # noqa: E402

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
import winning_hint  # noqa: E402


class WinningHintTest(unittest.TestCase):
    setUp = test_stockfish.StockfishTest.setUp
    tearDown = test_stockfish.StockfishTest.tearDown
    commands = test_stockfish.StockfishTest.commands

    def test_a_search_after_a_reply_that_fails_sets_the_board_back(self):
        gs = GameState()
        move = gs.findMoveByCode('e2e4', gs.getValidMoves())
        with self.assertRaises(AttributeError):  # a reply that can't be made: only e4 is taken back
            asyncio.run(winning_hint.searchAfterReply(gs, move, None, 0.05))
        self.assertEqual(len(gs.moveLog), 0)
        self.assertEqual(gs.toFen(), GameState().toFen())

    def test_the_margin_a_winning_hint_allows(self):
        self.assertEqual(winning_hint.winMargin('middlegame', 0.1), winning_hint.PHASE_MARGIN['middlegame'])
        self.assertEqual(winning_hint.winMargin('middlegame', 2.5), 0.0, "a won game is converted, not gambled")
        self.assertEqual(winning_hint.winMargin('middlegame', 1.2), winning_hint.PHASE_MARGIN['middlegame'] / 2)
        self.assertGreater(winning_hint.winMargin('middlegame', -2.0), winning_hint.PHASE_MARGIN['middlegame'],
                           "a lost game takes more risk")
        self.assertEqual(winning_hint.gamePhase(GameState()), 'opening')
        self.assertEqual(winning_hint.drawValue(-1.0), 0.5, "behind, a draw is worth its usual half")
        self.assertEqual(winning_hint.utility((100, 800, 100), 0.0), 100 + winning_hint.DRAW_VALUE * 800)

    def test_picking_the_winning_move(self):
        def cand(code, score, wdl, **flags):
            return dict({'code': code, 'multiScore': score, 'wdl': wdl, 'verified': None}, **flags)
        best = cand('e2e4', 0.10, (40, 920, 40), isBest=True)
        livelier = cand('d2d4', 0.05, (120, 840, 40), verified=0.04)
        chosen, worth, bestWorth = winning_hint.pickWinningMove([best, livelier], 'middlegame')
        self.assertEqual(chosen['code'], 'd2d4', "fewer draws, as safe")
        self.assertGreater(worth, bestWorth)
        unchecked = cand('d2d4', 0.05, (120, 840, 40))
        self.assertEqual(winning_hint.pickWinningMove([best, unchecked], 'middlegame')[0]['code'], 'e2e4',
                         "never a move that wasn't searched again")
        fails = cand('d2d4', 0.05, (120, 840, 40), verified=-0.6)
        self.assertEqual(winning_hint.pickWinningMove([best, fails], 'middlegame')[0]['code'], 'e2e4',
                         "its own search found it worse")
        far = cand('d2d4', -0.30, (200, 700, 100), verified=-0.30)
        self.assertEqual(winning_hint.pickWinningMove([best, far], 'middlegame')[0]['code'], 'e2e4', "outside the margin")
        slight = cand('d2d4', 0.08, (45, 915, 40), verified=0.08)
        self.assertEqual(winning_hint.pickWinningMove([best, slight], 'middlegame')[0]['code'], 'e2e4',
                         "not worth SWITCH_MIN more")
        drawing = cand('d2d4', 0.05, (120, 840, 40), verified=0.04, endsInDraw=True)
        self.assertEqual(winning_hint.pickWinningMove([best, drawing], 'middlegame')[0]['code'], 'e2e4',
                         "a move that ends the game in a draw is worth a draw")
        won = cand('e2e4', 2.5, (900, 100, 0), isBest=True)
        greedy = cand('d2d4', 2.45, (950, 50, 0), verified=2.45)
        self.assertEqual(winning_hint.pickWinningMove([won, greedy], 'middlegame')[0]['code'], 'e2e4',
                         "a won position plays the best move")
        allowsDraw = cand('e2e4', 0.8, (300, 690, 10), isBest=True, allowsClaim=True)
        keeps = cand('d2d4', 0.7, (260, 720, 20), verified=0.7)
        self.assertEqual(winning_hint.pickWinningMove([allowsDraw, keeps], 'middlegame')[0]['code'], 'd2d4',
                         "the computer would claim the draw the best move allows")
        quietBest = cand('g1f3', 0.0, (20, 960, 20), isBest=True)
        push = cand('a2a3', -0.02, (20, 960, 20), verified=-0.02, pawnPush=True)
        self.assertEqual(winning_hint.pickWinningMove([quietBest, push], 'endgame', quiet=60)[0]['code'], 'a2a3',
                         "a pawn move before the 50-move rule ends a level game")
        self.assertEqual(winning_hint.pickWinningMove([quietBest, push], 'endgame', quiet=10)[0]['code'], 'g1f3')

    def test_moves_that_end_or_let_the_game_end_in_a_draw(self):
        gs, history = playedOut(HOLDING_ON)  # Black can repeat with c6b8
        quiet = gs.findMoveByCode('h7h6', gs.getValidMoves())
        self.assertFalse(winning_hint.endsInDraw(gs, quiet, history))
        repeat = gs.findMoveByCode('c6b8', gs.getValidMoves())
        self.assertTrue(winning_hint.endsInDraw(gs, repeat, history), "the start position a third time")
        gs, history = playedOut(['b1c3', 'b8c6', 'c3b1', 'c6b8', 'b1c3', 'b8c6'])  # White to move
        back = gs.findMoveByCode('c3b1', gs.getValidMoves())
        self.assertTrue(winning_hint.allowsRepetitionClaim(gs, back, history), "then c6b8 brings the start back again")
        other = gs.findMoveByCode('e2e4', gs.getValidMoves())
        self.assertFalse(winning_hint.allowsRepetitionClaim(gs, other, history))
        self.assertEqual(len(gs.moveLog), 6, "the game is set back")
        self.assertEqual(winning_hint.quietPlies(gs), 6)

    def test_the_winning_hint(self):
        stockfish.hintEngine, saved = stockfish.engine, stockfish.hintEngine  # the stand-in plays the hint engine

        async def verify(gs, move, seconds):
            return 0.40, (120, 840, 40), 'e7e5'  # d4, searched on its own, holds and wins more often

        async def run(check):
            self.assertTrue(await stockfish.engine.ready(10))
            gs = GameState()
            with mock.patch.object(winning_hint, 'checkAlternativeDetailed', check):
                return await winning_hint.searchWinningHint(gs, gs.getValidMoves(), 0.05, history=[gs.getPositionKey()])
        try:
            found = asyncio.run(run(verify))
            self.assertEqual(found['move'].getCode(), 'd2d4')
            self.assertEqual(found['best'].getCode(), 'e2e4')
            self.assertEqual(found['reason'], 'winning')

            async def refuted(gs, move, seconds):
                return -0.9, (10, 600, 390), 'e7e5'
            found = asyncio.run(run(refuted))
            self.assertEqual(found['move'].getCode(), 'e2e4', "an alternative its own search refutes isn't played")
            self.assertEqual(found['reason'], 'best')
        finally:
            stockfish.hintEngine = saved

    def test_the_bonus_for_a_reply_the_computer_gets_wrong(self):
        def cand(own, after, afterWdl, wdl=(40, 920, 40), verified=None):
            return {'multiScore': own, 'verified': verified, 'wdl': wdl, 'afterScore': after, 'afterWdl': afterWdl}
        bonus = winning_hint.exploitBonus(cand(0.1, 0.6, (140, 840, 20)), 0.1)
        self.assertEqual(bonus, round(winning_hint.utility((140, 840, 20), 0.1) - winning_hint.utility((40, 920, 40), 0.1)))
        self.assertGreater(bonus, 0)
        self.assertEqual(winning_hint.exploitBonus(cand(0.1, 0.2, (60, 920, 20)), 0.1), 0,
                         "a reply that gives away less than EXPLOIT_MIN is no mistake")
        self.assertEqual(winning_hint.exploitBonus(cand(0.1, 9.0, (1000, 0, 0)), 0.1), winning_hint.EXPLOIT_MAX,
                         "at most EXPLOIT_MAX")
        self.assertEqual(winning_hint.exploitBonus(cand(0.1, 0.5, (140, 840, 20), verified=0.45), 0.1), 0,
                         "measured against the move's own search when it had one")
        self.assertEqual(winning_hint.exploitBonus({'multiScore': 0.1, 'verified': None, 'wdl': None}, 0.1), 0,
                         "no prediction, no bonus")
        expectedReply = dict(cand(0.1, 0.6, (140, 840, 20)), predicted='e7e5', expected='e7e5')
        self.assertEqual(winning_hint.exploitBonus(expectedReply, 0.1), 0,
                         "the reply Stockfish's own line expects is no mistake, whatever two searches say")
        self.assertGreater(winning_hint.exploitBonus(dict(expectedReply, expected='d7d5'), 0.1), 0)

    def test_the_bonus_for_a_position_the_computer_misjudges(self):
        def cand(own, view, verified=None):
            return {'multiScore': own, 'verified': verified, 'computerView': view}
        self.assertEqual(winning_hint.misjudgeBonus(cand(0.2, -0.3)),
                         round(winning_hint.MISJUDGE_WEIGHT * (0.5 - winning_hint.MISJUDGE_MIN)))
        self.assertEqual(winning_hint.misjudgeBonus(cand(0.2, 0.1)), 0, "seen about the same")
        self.assertEqual(winning_hint.misjudgeBonus(cand(0.2, 0.9)), 0, "rated better by the computer: no bonus")
        self.assertEqual(winning_hint.misjudgeBonus(cand(0.2, -5.0)), winning_hint.MISJUDGE_MAX)
        self.assertEqual(winning_hint.misjudgeBonus(cand(0.2, -0.3, verified=-0.2)), 0, "against its own search")
        self.assertEqual(winning_hint.misjudgeBonus(cand(0.2, None)), 0)
        self.assertEqual(winning_hint.misjudgeBonus(cand(0.2, -chessAi.CHECKMATE)), 0, "mates are not misjudgements")

    def test_drawish_endings(self):
        drawish = lambda fen: winning_hint.drawishEnding(GameState.fromFen(fen))  # noqa: E731
        self.assertTrue(drawish('4k3/8/5b2/2p5/2P5/8/2B5/4K3 w - - 0 1'), "bishops of opposite colours")
        self.assertFalse(drawish('4k3/8/4b3/2p5/2P5/8/2B5/4K3 w - - 0 1'), "bishops of the same colour")
        self.assertTrue(drawish('r3k3/5ppp/8/8/8/8/5PPP/R3K3 w - - 0 1'), "rooks, equal pawns on one wing")
        self.assertFalse(drawish('r3k3/p4ppp/8/8/8/8/P4PP1/R3K3 w - - 0 1'), "pawns on both wings")
        self.assertTrue(drawish('4k3/8/8/3n4/8/8/2B5/4K3 w - - 0 1'), "no pawns, equal pieces")
        self.assertFalse(drawish('3qk3/8/8/3p4/3P4/8/8/3QK3 w - - 0 1'), "queens")

    def test_the_keep_penalty_for_starting_a_trade(self):
        def penalty(fen, code, expected, played=()):
            gs = GameState.fromFen(fen)
            for c in played:
                gs.makeMove(gs.findMoveByCode(c, gs.getValidMoves()))
            gs.getValidMoves()
            move = gs.findMoveByCode(code, gs.getValidMoves())
            found = winning_hint.keepPenalty(gs, move, expected, winning_hint.gamePhase(gs))
            self.assertEqual(len(gs.moveLog), len(played), "the game is set back")
            return found
        knights = '4k3/2pn4/8/4N3/8/8/8/4K3 w - - 0 1'
        self.assertEqual(penalty(knights, 'e5d7', 'e8d7'), winning_hint.KEEP_TRADE_BASE, "a knight trade in an ending")
        self.assertGreater(winning_hint.KEEP_TRADE_BASE, winning_hint.SWITCH_MIN, "enough on its own to play another move")
        self.assertEqual(penalty(knights, 'e5d7', 'e8e7'), 0, "the reply doesn't take back")
        self.assertEqual(penalty(knights, 'e5d7', 'f8d7'), 0, "an illegal reply is no reply")
        self.assertEqual(penalty(knights, 'e5d7', 'c7c5'), 0, "not taken back: no trade")
        self.assertEqual(penalty(knights, 'e5d7', None), 0)
        self.assertEqual(penalty('4k3/8/8/3n4/8/4N3/3P4/4K3 b - - 0 1', 'd2e3', 'e8e3', played=['d5e3']), 0,
                         "a recapture only finishes the opponent's trade")
        self.assertEqual(penalty('4k3/8/4p3/3p4/4P3/8/8/4K3 w - - 0 1', 'e4d5', 'e6d5'),
                         winning_hint.PAWN_TRADE_PENALTY, "a pawn trade in a pawn ending")
        self.assertEqual(penalty('rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2', 'e4d5', 'd8d5'), 0,
                         "a pawn trade outside an ending is free")
        self.assertEqual(penalty('4k3/7p/5b2/8/3rR3/8/2B4P/4K3 w - - 0 1', 'e4d4', 'f6d4'),
                         winning_hint.KEEP_TRADE_BASE + winning_hint.SIMPLIFY_PER_WEIGHT['endgame']
                         + winning_hint.DRAWISH_PENALTY,
                         "a rook trade into bishops of opposite colours")
        self.assertEqual(penalty('4k3/8/5b2/8/8/8/2B5/4K3 w - - 0 1', 'c2d3', None), 0,
                         "already drawish: no move is worse for it")

    def test_the_keep_penalty_counts_only_in_a_level_position(self):
        cand = {'wdl': (40, 940, 20), 'keepPenalty': 30, 'tradesQueens': True, 'phase': 'middlegame'}
        plain = winning_hint.candidateWorth(dict(cand, keepPenalty=0), 0.2, 0)[0]
        self.assertEqual(winning_hint.candidateWorth(cand, 0.2, 0)[0], plain - 30)
        self.assertEqual(winning_hint.candidateWorth(cand, 1.2, 0)[0], winning_hint.candidateWorth(cand, 1.2, 0)[0])
        self.assertEqual(winning_hint.candidateWorth(cand, 1.2, 0)[0],
                         winning_hint.candidateWorth(dict(cand, keepPenalty=0), 1.2, 0)[0], "ahead: trades are welcome")
        self.assertEqual(winning_hint.candidateWorth(cand, -0.4, 0)[0],
                         winning_hint.candidateWorth(dict(cand, keepPenalty=0), -0.4, 0)[0], "behind: so is a draw")
        withoutKeep = {k: v for k, v in cand.items() if k != 'keepPenalty'}
        self.assertEqual(winning_hint.candidateWorth(withoutKeep, 0.2, 0)[0], plain - winning_hint.QUEEN_TRADE_PENALTY,
                         "without keep the queen trade rule stands")

    def test_an_ending_trade_alone_changes_the_move(self):
        # a level ending: every candidate's chances the same, as in the recorded games
        cands = [{'code': 'b4a5', 'multiScore': 0.1, 'wdl': (4, 992, 4), 'isBest': True, 'verified': None,
                  'keepPenalty': winning_hint.PAWN_TRADE_PENALTY, 'pawnPush': False},
                 {'code': 'g1f2', 'multiScore': 0.05, 'wdl': (4, 992, 4), 'isBest': False, 'verified': 0.08,
                  'keepPenalty': 0, 'pawnPush': False}]
        self.assertEqual(winning_hint.pickWinningMove(cands, 'endgame')[0]['code'], 'g1f2')

    def test_the_games_hint_fits_its_time(self):
        stockfish.hintEngine, saved = stockfish.engine, stockfish.hintEngine
        checks = []

        async def holds(gs, move, seconds):
            checks.append(seconds)
            return 0.08, (90, 870, 40), 'e7e5'

        async def run():
            self.assertTrue(await stockfish.engine.ready(10))
            gs = GameState()
            with mock.patch.object(winning_hint, 'checkAlternativeDetailed', holds):
                return await winning_hint.searchWinningHint(gs, gs.getValidMoves(), 1.0, history=[gs.getPositionKey()],
                                                         keep=True, budget='game')
        try:
            found = asyncio.run(run())
        finally:
            stockfish.hintEngine = saved
        asked = sum(int(c.split()[2]) for c in self.commands() if c.startswith('go movetime')) / 1000 + sum(checks)
        self.assertLessEqual(len(checks), 1, "one search of an alternative at most")
        self.assertLessEqual(asked, 1.3 + 1e-9, "about 1.3 times the hint's seconds in all")
        self.assertAlmostEqual(found['spentSeconds'], asked)

    def test_the_winning_move_keeps_the_pieces(self):
        def cands(penalty):
            return [{'code': 'e4d5', 'multiScore': 0.2, 'wdl': (40, 940, 20), 'isBest': True, 'verified': None,
                     'keepPenalty': penalty, 'pawnPush': False},
                    {'code': 'g1f3', 'multiScore': 0.1, 'wdl': (38, 940, 22), 'isBest': False, 'verified': 0.12,
                     'keepPenalty': 0, 'pawnPush': False}]
        self.assertEqual(winning_hint.pickWinningMove(cands(30), 'middlegame')[0]['code'], 'g1f3',
                         "a quiet move within the margin rather than a trade")
        self.assertEqual(winning_hint.pickWinningMove(cands(0), 'middlegame')[0]['code'], 'e4d5')

    def test_the_winning_hint_steers_toward_what_the_computer_misjudges(self):
        stockfish.hintEngine, saved = stockfish.engine, stockfish.hintEngine

        async def holds(gs, move, seconds):
            return 0.40, (40, 920, 40), 'e7e5'  # d4, searched on its own: safe, no likelier to win than e4

        async def view(gs, move, level):
            return -0.6 if move.getCode() == 'd2d4' else 0.4  # the computer's engine underrates d4's position

        async def run(steer):
            self.assertTrue(await stockfish.engine.ready(10))
            gs = GameState()
            with mock.patch.object(winning_hint, 'checkAlternativeDetailed', holds), \
                    mock.patch.object(winning_hint, 'computerView', view), \
                    mock.patch.object(winning_hint.predictor, 'ready', mock.AsyncMock(return_value=True)):
                return await winning_hint.searchWinningHint(gs, gs.getValidMoves(), 0.05, history=[gs.getPositionKey()],
                                                         opponent=2, steer=steer)
        try:
            found = asyncio.run(run(True))
            self.assertEqual((found['move'].getCode(), found['reason']), ('d2d4', 'steer'))
            self.assertGreater(found['misjudgeBonus'], 0)
            self.assertEqual(asyncio.run(run(False))['move'].getCode(), 'e2e4', "only when steering")
        finally:
            stockfish.hintEngine = saved

    def test_a_reply_that_ends_the_game_in_a_draw_is_scored_by_the_rules(self):
        gs, history = playedOut(['b1c3', 'b8c6', 'c3b1', 'c6b8', 'b1c3', 'b8c6'])  # White to move
        move = gs.findMoveByCode('c3b1', gs.getValidMoves())
        gs.makeMove(move)
        reply = gs.findMoveByCode('c6b8', gs.getValidMoves())
        gs.undoMove()
        found = asyncio.run(winning_hint.searchAfterReply(gs, move, reply, 0.05, history))
        self.assertEqual(found, (0.0, (0, 1000, 0)), "the start position a third time, without asking an engine")
        self.assertEqual(len(gs.moveLog), 6, "the game is set back")

    def test_predicting_the_computers_reply(self):
        saved = winning_hint.predictor
        winning_hint.predictor = stockfish.engine  # the stand-in plays the computer's model

        async def run():
            self.assertTrue(await stockfish.engine.ready(10))
            gs = GameState()
            move = gs.findMoveByCode('e2e4', gs.getValidMoves())
            return await winning_hint.predictReply(gs, move, 4, history=[gs.getPositionKey()]), gs
        try:
            reply, gs = asyncio.run(run())
        finally:
            winning_hint.predictor = saved
        self.assertEqual(reply.getCode(), 'e7e5', "what the computer's engine answers after 1. e4")
        self.assertEqual(len(gs.moveLog), 0, "the game is set back")
        self.assertIn('position startpos moves e2e4', self.commands())
        self.assertTrue(any(c.startswith('go movetime 5000 searchmoves') for c in self.commands()),
                        "the computer's own seconds at Impossible")

    def test_the_winning_hint_plays_into_the_computers_mistake(self):
        stockfish.hintEngine, saved = stockfish.engine, stockfish.hintEngine

        async def holds(gs, move, seconds):
            return 0.40, (40, 920, 40), 'e7e5'  # d4, searched on its own: safe, but no likelier to win than e4

        async def predict(gs, move, level, history=(), fraction=1.0):
            gs.makeMove(move)
            reply = gs.findMoveByCode('e7e5' if move.getCode() == 'e2e4' else 'f7f5', gs.getValidMoves())
            gs.undoMove()
            return reply

        async def after(gs, move, reply, seconds, history=()):
            # the computer answers d4 with a mistake (f5 here), e4 correctly
            return (0.9, (260, 730, 10)) if move.getCode() == 'd2d4' else (0.1, (40, 920, 40))

        async def run(level):
            self.assertTrue(await stockfish.engine.ready(10))
            gs = GameState()
            with mock.patch.object(winning_hint, 'checkAlternativeDetailed', holds), \
                    mock.patch.object(winning_hint, 'predictReply', predict), \
                    mock.patch.object(winning_hint, 'searchAfterReply', after), \
                    mock.patch.object(winning_hint.predictor, 'ready', mock.AsyncMock(return_value=True)):
                return await winning_hint.searchWinningHint(gs, gs.getValidMoves(), 0.05, history=[gs.getPositionKey()],
                                                         opponent=level)
        try:
            found = asyncio.run(run(4))
            self.assertEqual(found['move'].getCode(), 'd2d4')
            self.assertEqual(found['reason'], 'exploit')
            self.assertEqual(found['predicted'], 'f7f5')
            self.assertGreater(found['trapBonus'], 0)
            found = asyncio.run(run(2))
            self.assertEqual(found['move'].getCode(), 'e2e4', "a strength-limited computer's replies aren't predicted")
            found = asyncio.run(run(None))
            self.assertEqual(found['move'].getCode(), 'e2e4', "nor when the hint isn't for a game against it")
        finally:
            stockfish.hintEngine = saved


if __name__ == '__main__':
    unittest.main()

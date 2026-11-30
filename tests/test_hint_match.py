# tools/hint_match.py: the statistics behind its verdicts, and how a match picks its games
import os
import sys
import unittest

import support  # noqa: F401  (puts game/ on the path)

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'tools'))
import hint_match  # noqa: E402


class HintMatchStatsTest(unittest.TestCase):
    def test_wilson_interval(self):
        low, high = hint_match.wilson(1, 10)
        self.assertAlmostEqual(low, 0.0179, places=3)
        self.assertAlmostEqual(high, 0.4042, places=3)
        low, high = hint_match.wilson(0, 0)
        self.assertEqual((low, high), (0.0, 1.0), "no games: anything is possible")
        low, high = hint_match.wilson(40, 64)
        self.assertGreater(low, 0.5, "40 wins of 64 is more than half with 95% confidence")

    def test_sequential_test_on_wins(self):
        self.assertEqual(hint_match.sprt(0, 0)[1], None)
        self.assertEqual(hint_match.sprt(1, 10)[1], 'H0', "the old hint (about one win in ten) is rejected quickly")
        self.assertEqual(hint_match.sprt(12, 12)[1], 'H1', "twelve wins in a row is enough")
        llr, verdict = hint_match.sprt(30, 50)
        self.assertIsNone(verdict, "60% of 50 games doesn't decide between 50% and 65% yet")
        self.assertAlmostEqual(llr, 30 * 0.26236 + 20 * -0.35667, places=3)

    def test_mcnemar_on_paired_games(self):
        self.assertEqual(hint_match.mcnemar(0, 0), 1.0)
        self.assertAlmostEqual(hint_match.mcnemar(10, 0), 2 / 1024, places=6)
        self.assertAlmostEqual(hint_match.mcnemar(5, 5), 1.0)
        self.assertLess(hint_match.mcnemar(12, 2), 0.05)

    def test_tally(self):
        games = [{'hintScore': 1.0}, {'hintScore': 0.5}, {'hintScore': 0.5}, {'hintScore': 0.0}]
        self.assertEqual(hint_match.tally(games), (1, 2, 1))


class HintMatchJobsTest(unittest.TestCase):
    def test_each_opening_is_played_with_both_colours(self):
        suite = hint_match.openingSuite('book6')
        self.assertGreaterEqual(len(suite), 30)
        self.assertTrue(all(len(line) == hint_match.OPENING_PLIES for _, line in suite))
        jobs = hint_match.jobsFor(suite, 64)
        self.assertEqual(len(jobs), 64)
        keys = {hint_match.jobKey(oid, color, rep) for oid, _, color, rep in jobs}
        self.assertEqual(len(keys), 64, "every game is a different job (so --resume can tell them apart)")
        self.assertEqual([color for _, _, color, _ in jobs[:2]], ['w', 'b'])

    def test_a_small_suite_is_played_again(self):
        jobs = hint_match.jobsFor(hint_match.openingSuite('startpos'), 6)
        self.assertEqual(len(jobs), 6)
        self.assertEqual(len({hint_match.jobKey(oid, color, rep) for oid, _, color, rep in jobs}), 6)
        self.assertTrue(all(line == [] for _, line, _, _ in jobs))

    def test_a_short_match_spreads_over_the_book(self):
        jobs = hint_match.jobsFor(hint_match.openingSuite('book6'), 4)
        self.assertEqual(len(jobs), 4)
        self.assertNotEqual(jobs[0][0], jobs[2][0], "two different openings")

    def test_a_grown_run_keeps_the_games_it_played(self):
        suite = hint_match.openingSuite('book6')
        key = lambda job: hint_match.jobKey(job[0], job[2], job[3])
        played = [key(job) for job in hint_match.jobsFor(suite, 32)]
        grown = [key(job) for job in hint_match.runJobs(suite, {'games': 40, 'stages': [32, 40]})]
        self.assertEqual(len(grown), 40)
        self.assertEqual(len(set(grown)), 40)
        self.assertEqual(grown[:32], played, "the games already played stay in the run, first")
        self.assertEqual(hint_match.runJobs(suite, {'games': 32}), hint_match.jobsFor(suite, 32))
        again = [key(job) for job in hint_match.runJobs(suite, {'games': 64, 'stages': [32, 40, 64]})]
        self.assertEqual(again[:40], grown)
        self.assertEqual(len(set(again)), 64)


def hintPly(ply, value, move='e2e4', best='e2e4', wdl=None, material=24, pawns=16):
    return {'side': 'hint', 'ply': ply, 'move': move, 'best': best, 'eval': value, 'wdl': wdl, 'reason': 'best',
            'seconds': 5.0, 'material': material, 'pawns': pawns}


def computerPly(ply, value, material=24, pawns=16):
    return {'side': 'computer', 'ply': ply, 'move': 'e7e5', 'eval': value, 'material': material, 'pawns': pawns}


class HintMatchTraceTest(unittest.TestCase):
    def test_trace_summary_finds_the_peak_and_the_edge_given_back(self):
        trace = [hintPly(7, 0.1, wdl=(50, 900, 50)), computerPly(8, 0.2),
                 hintPly(9, 0.9, wdl=(300, 690, 10)), computerPly(10, 0.8),
                 hintPly(11, 0.5, move='d2d4', best='g1f3'), computerPly(12, 0.4),
                 hintPly(13, 0.1, material=6, pawns=8), computerPly(14, 0.0, material=4, pawns=8)]
        info = hint_match.traceSummary(trace)
        self.assertEqual((info['maxHintEval'], info['maxHintEvalPly']), (0.9, 9))
        self.assertEqual(info['maxWinPermille'], 300)
        self.assertEqual(info['edgeLostPly'], 13, "the first hint ply back at +0.2 or less after +0.7")
        self.assertEqual(info['notBest'], 1)
        self.assertEqual((info['materialAtEnd'], info['pawnsAtEnd']), (4, 8), "the material after the last ply")

    def test_an_edge_kept_or_never_reached_is_not_lost(self):
        self.assertIsNone(hint_match.traceSummary([hintPly(7, 0.5), hintPly(9, 0.3)])['edgeLostPly'])
        self.assertIsNone(hint_match.traceSummary([hintPly(7, 0.8), hintPly(9, 1.5)])['edgeLostPly'])
        empty = hint_match.traceSummary([])
        self.assertIsNone(empty['maxHintEval'])
        self.assertIsNone(empty['materialAtEnd'])

    def test_diagnose_counts_games_never_ahead_and_edges_given_back(self):
        drawn = {'job': 'b00-w-0', 'result': '1/2-1/2', 'reason': 'insufficient material', 'plies': 14,
                 'hintScore': 0.5}
        games = [dict(drawn, trace=[hintPly(7, 0.9), hintPly(9, 0.1)]),
                 dict(drawn, job='b00-b-0', trace=[hintPly(8, 0.2)]),
                 dict(drawn, job='b02-w-0', hintScore=1.0, result='1-0', trace=[hintPly(7, 5.0)]),
                 dict(drawn, job='b02-b-0')]  # an older run's game: no trace
        lines = hint_match.diagnoseLines(games)
        self.assertEqual(len(lines), 3, "one line per traced game not won, then the totals")
        self.assertIn('1 never reached +0.7, 1 reached it', lines[-1])
        self.assertIn('1 without a trace', lines[-1])


if __name__ == '__main__':
    unittest.main()


class HintMatchDeadEngineTest(unittest.TestCase):
    def test_an_engine_that_dies_on_the_last_move_voids_the_game(self):
        import asyncio
        import chessAi
        import stockfish

        class Stand:
            name, state = 'stand-in', 'ready'

            async def ready(self, seconds):
                return True

            def close(self):
                pass

        computer, hint = Stand(), Stand()

        async def mate(gs, moves, level=None, history=None):
            computer.state = 'failed'  # it died: this move came from the fallback
            return gs.findMoveBySan('Qh4#', moves)
        saved = (hint_match.setUpEngines, stockfish.engine, stockfish.hintEngine, stockfish.findBestMove,
                 hint_match.winning_hint.predictor, list(chessAi.LEVELS))
        try:
            hint_match.setUpEngines = lambda *args: None
            stockfish.engine, stockfish.hintEngine, hint_match.winning_hint.predictor = computer, hint, Stand()
            stockfish.findBestMove = mate
            with self.assertRaises(SystemExit) as caught:  # the fallback mated: no result, --resume replays it
                asyncio.run(hint_match.playGame('adaptive-wdl', ['f3', 'e5', 'g4'], 'w', 1.0, 'desktop', 'time', 1,
                                                None))
            self.assertIn('not counted', str(caught.exception))
        finally:
            (hint_match.setUpEngines, stockfish.engine, stockfish.hintEngine, stockfish.findBestMove,
             hint_match.winning_hint.predictor, chessAi.LEVELS[:]) = saved


class HintMatchRecordTest(unittest.TestCase):
    def test_hint_seconds_are_a_mean_per_move_not_per_game(self):
        games = [{'meanHintSeconds': 4.0, 'hintMoves': 30}, {'meanHintSeconds': 10.0, 'hintMoves': 10},
                 {'meanHintSeconds': 6.0, 'trace': [{'side': 'hint'}, {'side': 'computer'}] * 20}]
        self.assertAlmostEqual(hint_match.meanHintSeconds(games), (120 + 100 + 120) / 60)
        self.assertEqual(hint_match.meanHintSeconds([]), 0)

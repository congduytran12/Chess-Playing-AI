"""The game's options and timings: modes, levels, sides, clock presets, hint and analysis times, move marks and
the online protocol's intervals."""
import chessAi
import string


MAX_FPS = 30


AI_MIN_THINK_MS = 400  # the computer's move (even an instant opening book move) waits at least this long


ACCOUNT_LABEL_CHARACTERS = 9  # the Account button shows at most this many characters of the username
MODE_OPTIONS = ["Local vs AI", "Local 2-Player", "Online Multiplayer", "Puzzles", "Your mistakes"]
PUZZLE_MODE = 3  # the index of Puzzles in MODE_OPTIONS
MISTAKES_MODE = 4  # Your mistakes: the player's own mistakes (mistakes.py) as puzzles
PUZZLE_MODES = (PUZZLE_MODE, MISTAKES_MODE)  # the modes that play puzzles
PUZZLE_REPLY_MS = 500  # the opponent's answer in a puzzle comes this long after the player's move
PUZZLE_UNDO_MS = 1500  # a wrong move stays on the board this long (long enough to see it), and is taken back
PUZZLE_SHOW_MS = 800  # the solution of a puzzle given up on is played out, a move this often
LEVEL_OPTIONS = [level[0] for level in chessAi.LEVELS]
SIDE_OPTIONS = ["White", "Black", "Random"]
# (label, (starting seconds, increment seconds per move)), None for no clock
CLOCK_OPTIONS = [("Off", None), ("1+0", (60, 0)), ("1+1", (60, 1)), ("2+1", (120, 1)), ("3+0", (180, 0)),
                 ("3+2", (180, 2)), ("5+0", (300, 0)), ("5+3", (300, 3)), ("10+0", (600, 0)), ("10+5", (600, 5)),
                 ("15+10", (900, 10)), ("30+0", (1800, 0))]
HINT_SECONDS = 5.0  # thinking time for hints, independent of the AI difficulty
ANALYSIS_SECONDS = 0.8  # thinking time per position when analyzing a finished game
# a move that loses at least this much (in pawns, against the best move) is marked in the move log
MOVE_MARKS = [(3.0, "??"), (1.5, "?"), (0.8, "?!")]  # blunder, mistake, inaccuracy
EVAL_CAP = 10  # evaluations are capped at +-10 pawns before comparing, so won positions don't flag everything
# in one of the player's mistakes, a move other than the best that loses less than an inaccuracy against it solves it
ALTERNATIVE_LOSS = MOVE_MARKS[-1][0]
# the AI accepts a draw offer only when its evaluation is below this (it is losing)
AI_DRAW_ACCEPT_SCORE = -1
DRAW_EVAL_SECONDS = 0.3  # how long Stockfish looks at the position when the player offers a draw
PIECE_VALUES = {'Q': 9, 'R': 5, 'B': 3, 'N': 3, 'p': 1, 'K': 0}
# online: the player waiting for the opponent re-sends the game state this often (ms), so a dropped
# message is noticed and the side that is behind catches up; ntfy.sh allows about one message per 5s
HEARTBEAT_MS = 15000
HEARTBEAT_BACKOFFS = 2  # a heartbeat nobody answers makes the next come later: 15 s, 30 s, then 60 s
SYNC_REPLY_MS = 6000  # at most one state reply to a player who is behind per this many ms (ntfy.sh: ~1 msg/5s)
SEND_MIN_MS = 1000  # never send two messages within this window (guards against bursts that cause 429)
PRESENCE_MS = 60000  # a player who has sent nothing for this long sends a 'ping', to show they're still there
OPPONENT_GONE_SECONDS = 150  # no message from the opponent for this long (server clock): they may have left
ROOM_CODE_CHARACTERS = string.digits  # a room code is 6 digits: easy to read aloud and type, also on a phone
ROOM_CODE_LENGTH = 6  # the most a room code can have (a code typed or pasted)
ROOM_CODE_HOST_LENGTH = 6  # a room the host makes
ROOM_CODE_HOST_CHARACTERS = string.digits
# quick chat in an online room: canned messages sent by their index, so nothing typed ever goes out
QUICK_CHAT = ["Hello!", "Good luck!", "Good game!", "Thanks!", "Well played!", "Oops", "One moment, please"]
CHAT_INTERVAL_MS = 3000  # at most one chat message per this many ms (Chat is disabled in between)
CHAT_FRESH_SECONDS = 30  # a received chat older than this (server clock) is history replayed on joining: not shown
# online: our own sync_request coming back marks when we joined (ntfy's clock); without it after this long, the
# room's latest time stands in for it
JOIN_ECHO_MS = 10000
DUPLICATE_WARNING_MS = 60000  # the warning about a second host (or guest) is shown at most this often
# online, the room is public and the opponent isn't trusted (see judgeState): a time-out claimed against us needs our
# own clock to be this close to 0, the opponent's clock in a state may be this much more than we think it is
# (their message was on its way) and may not have grown by more than their increment, and their flag falls on our
# screen only once it has been at 0 this long (their move may still be on its way)
TIMEOUT_GRACE_MS = 2000
CLOCK_SLACK_MS = 3000
ONLINE_FLAG_GRACE_MS = 3000
CHAT_BUBBLE_MS = 5000  # a chat message's bubble shows this long by its sender's name
CHAT_FADE_MS = 400  # and fades out over its last this many ms

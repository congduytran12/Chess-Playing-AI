# Stockfish plays the computer's moves, finds the hints and analyzes finished games. In the browser it is
# stockfish.js (copied next to the page, under stockfish/, by `npm run build`) running in a Web Worker; on desktop
# it is a native stockfish executable (STOCKFISH_PATH, on PATH, or in the repository's engines/ folder). Both speak
# UCI: this module sends them commands and polls their answers, so the game loop never blocks. Without an engine,
# or when it fails, findBestMove and searchPosition fall back to chessAi's own search.

import os
import sys
import glob
import json
import time
import queue
import shutil
import atexit
import asyncio
import threading
import subprocess

import chessAi

WASM = sys.platform == 'emscripten'
js = None
if WASM:
    try:
        import js
    except ImportError:
        js = None

# the tests turn Stockfish off (CHESS_NO_STOCKFISH=1), so the computer plays the same moves on every machine
ENABLED = os.environ.get('CHESS_NO_STOCKFISH') != '1'
WORKER_URL = "stockfish/stockfish-19-lite-single.js"  # the browser build; its .wasm sits next to it
# the full browser build (Stockfish dev-20261028, NNUE SFNNv19; built from source, see tools/stockfish-wasm), loaded
# only for a hint or an analysis; its 137 MB .wasm comes in HINT_WORKER_PARTS parts, -part-0.wasm and on
HINT_WORKER_URL = "stockfish/stockfish-dev-20261028-single.js"
HINT_WORKER_PARTS = 6
# where the page can run threads (cross-origin isolated by vercel.json's COOP/COEP headers; not Safari, which doesn't
# know COEP credentialless), hints and the analysis use stockfish.js 19.0.1's multi-threaded full build instead, on
# hintThreads() threads: several times the computer's search (one thread of the lite build) in the same time. Its
# 99 MB .wasm is split by `npm run build` into HINT_THREADED_PARTS files of 25 MB, -part-0.wasm and on, which the
# worker joins (chessSfCachedWorker); its own loader asks for the whole .wasm
HINT_THREADED_URL = "stockfish/stockfish-19.js"
HINT_THREADED_PARTS = 4
HINT_MAX_THREADS = 8  # the hint engine's threads, in the browser and on desktop: the cores less SPARE_CORES, up to this
SPARE_CORES = 2  # left to the game and the computer's engine
HINT_HASH_MB = 128  # the hint engine's hash when it runs threads (the single-threaded build keeps HASH_MB)
# a phone or a device with little memory (chessSfSmallDevice) runs the threaded build smaller
SMALL_DEVICE_THREADS = 4
SMALL_DEVICE_HASH_MB = 32
ENGINE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'engines')  # desktop
LEVEL_ELO = [1320, 1600, 1900, 2300, None]  # the strength of each of chessAi.LEVELS; None: full strength
START_SECONDS = 30  # the engine has this long to answer 'uci' (the browser downloads 7 MB first)
HINT_START_SECONDS = 180  # the same for the hint engine, which downloads 137 MB first (99 MB threaded)
READY_WAIT = 10  # a search waits this long for an engine that is still starting, then uses chessAi (hints don't wait)
ANSWER_GRACE = 5  # seconds past the search time before a silent engine counts as broken
NODES_DEADLINE_FACTOR = 30  # tools: a node-limited search may take this many times its seconds on a loaded machine
NODES_DEADLINE_MIN = 60  # tools: and at least this many seconds (a short search can wait long for a busy core)
POLL_SECONDS = 0.02
HASH_MB = 16

JS_HELPERS = '''
    window.chessSf = window.chessSf || {};
    window.chessSfStart = function(key, url) {
        const sf = window.chessSf[key] = window.chessSf[key] || {worker: null, lines: [], failed: ''};
        if (sf.worker) return;
        try {
            sf.worker = new Worker(url);
            sf.worker.onmessage = function(e) {
                if (typeof e.data === 'string') sf.lines.push(...e.data.split('\\n').filter(Boolean));
            };
            sf.worker.onerror = function(e) {
                const message = String((e && e.message) || 'the engine did not load');
                // stockfish.js's threaded build reads one message without data as it starts (e.data.progressPort):
                // harmless, the engine answers as usual
                if (message.indexOf('progressPort') >= 0) {
                    if (e.preventDefault) e.preventDefault();
                    return;
                }
                sf.failed = message;
            };
        } catch (e) {
            sf.failed = String(e);
        }
    };
    window.chessSfStop = function(key) {
        const sf = window.chessSf[key];
        if (sf && sf.worker) {
            try { sf.worker.terminate(); } catch (e) {}
        }
        delete window.chessSf[key];
    };
    // the cores the page can run engine threads on: 0 unless it is cross-origin isolated (SharedArrayBuffer)
    window.chessSfThreadCores = function() {
        if (self.crossOriginIsolated !== true || typeof SharedArrayBuffer === 'undefined') return 0;
        return navigator.hardwareConcurrency || 0;
    };
    // a phone or tablet (a coarse pointer), or a device with 4 GB of memory or less (navigator.deviceMemory, Chrome)
    window.chessSfSmallDevice = function() {
        const coarse = !!(window.matchMedia && window.matchMedia('(pointer: coarse)').matches);
        return coarse || (typeof navigator.deviceMemory === 'number' && navigator.deviceMemory <= 4);
    };
    window.chessSfSend = function(key, line) {
        const sf = window.chessSf[key];
        if (sf && sf.worker) sf.worker.postMessage(line);
    };
    window.chessSfTake = function(key) {
        const sf = window.chessSf[key];
        if (!sf) return '';
        const lines = sf.lines;
        sf.lines = [];
        return lines.join('\\n');
    };
    window.chessSfFailed = function(key) {
        const sf = window.chessSf[key];
        return sf ? sf.failed : '';
    };
    // the hint engine's .wasm parts, saved in Cache Storage for a signed-in player (prepareHintEngine): '' until asked,
    // then 'saving', 'saved', 'unsupported' or 'failed: ...'
    window.chessSfCacheName = 'chess-hint-engine-v1';
    window.chessSfSaveState = window.chessSfSaveState || '';
    window.chessSfSave = function(urls) {
        if (window.chessSfSaveState === 'saving' || window.chessSfSaveState === 'saved') return;
        if (!window.caches) { window.chessSfSaveState = 'unsupported'; return; }
        window.chessSfSaveState = 'saving';
        caches.open(window.chessSfCacheName).then(async function(cache) {
            for (const url of urls) {
                const key = new URL(url, location.href).href;
                if (await cache.match(key)) continue;
                const response = await fetch(key);
                if (!response.ok) throw new Error('HTTP ' + response.status + ' for ' + key);
                await cache.put(key, response);
            }
            window.chessSfSaveState = 'saved';
        }).catch(function(e) { window.chessSfSaveState = 'failed: ' + e; });
    };
    // a worker running the engine at url whose .wasm files come from Cache Storage when they are saved there: it
    // stands in for the XMLHttpRequest (the dev build's loader) and the fetch (stockfish.js 19's threaded loader) the
    // loader asks for them with, then loads the engine; the hash tells the loader where its .wasm is, as the worker's
    // own address is a blob. parts: the files the build split the .wasm into (its loader asks for the whole .wasm),
    // joined here, or none. The engine's threads start from this same blob and get the compiled engine from it.
    window.chessSfCachedWorker = function(url, parts) {
        const engine = new URL(url, location.href).href;
        const wasm = engine.replace(/\\.js$/, '.wasm');
        const source = [
            'const CACHE = ' + JSON.stringify(window.chessSfCacheName) + ';',
            'const ENGINE = ' + JSON.stringify(engine) + ';',
            'const WASM = ' + JSON.stringify(wasm) + ';',
            'const PARTS = ' + JSON.stringify((parts || []).map(function(p) { return new URL(p, location.href).href; })) + ';',
            'const networkFetch = self.fetch.bind(self);',
            'function fromCache(url) {',
            '    if (!self.caches) return Promise.resolve(null);',
            '    return caches.open(CACHE).then(function(c) { return c.match(url); }).catch(function() { return null; });',
            '}',
            'function load(url) {',
            '    return fromCache(url).then(function(r) { return r || networkFetch(url); });',
            '}',
            'function loadFile(url) {',
            '    if (url !== WASM || !PARTS.length) return load(url);',
            '    return Promise.all(PARTS.map(function(part) {',
            '        return load(part).then(function(r) {',
            '            if (!r.ok) throw new Error("HTTP " + r.status + " for " + part);',
            '            return r.blob();',
            '        });',
            '    })).then(function(blobs) {',
            '        return new Response(new Blob(blobs, {type: "application/wasm"}),',
            '                            {status: 200, headers: {"Content-Type": "application/wasm"}});',
            '    });',
            '}',
            'self.fetch = function(input, init) {',
            '    const url = new URL(typeof input === "string" ? input : input.url, ENGINE).href;',
            '    return /\\\\.wasm$/.test(url) ? loadFile(url) : networkFetch(input, init);',
            '};',
            'function CachedRequest() { this.status = 0; this.response = null; }',
            'CachedRequest.prototype.open = function(method, url) { this.url = new URL(url, ENGINE).href; };',
            'CachedRequest.prototype.setRequestHeader = function() {};',
            'CachedRequest.prototype.send = function() {',
            '    const request = this;',
            '    loadFile(request.url).then(function(r) {',
            '        request.status = r.status;',
            '        return r.blob();',
            '    }).then(function(blob) {',
            '        request.response = blob;',
            '        if (request.onprogress) request.onprogress({loaded: blob.size, total: blob.size, lengthComputable: true});',
            '        if (request.onload) request.onload();',
            '    }, function(e) { if (request.onerror) request.onerror(e); });',
            '};',
            'self.XMLHttpRequest = CachedRequest;',
            // a .wasm that doesn't download or compile rejects a promise nothing waits for: thrown again here, it
            // reaches the page's onerror, so the engine counts as failed at once (the threads report their own)
            'if (self.name !== "em-pthread") self.addEventListener("unhandledrejection", function(e) {',
            '    const reason = e.reason;',
            '    setTimeout(function() { throw reason instanceof Error ? reason : new Error(String(reason || "the engine did not load")); });',
            '});',
            'importScripts(ENGINE);',
        ].join('\\n');
        const worker = URL.createObjectURL(new Blob([source], {type: 'text/javascript'}));
        return worker + '#' + encodeURIComponent(wasm);
    };
'''


class EngineError(Exception):
    pass


# desktop: the stockfish executable to run, or None
def findExecutable():
    path = os.environ.get('STOCKFISH_PATH')
    if path:
        return path if os.path.isfile(path) else None
    found = shutil.which('stockfish')
    if found:
        return found
    for pattern in ('stockfish*', os.path.join('*', 'stockfish*')):
        for path in sorted(glob.glob(os.path.join(ENGINE_DIR, pattern))):
            if os.path.isfile(path) and (path.lower().endswith('.exe') or os.access(path, os.X_OK)):
                return path
    return None


# (kind, value) of a UCI 'info' line's score: ('cp', centipawns) or ('mate', moves; negative: getting mated);
# None for a line without one, or a bound from an unfinished search
def parseScore(line):
    parts = line.split()
    if 'score' not in parts or 'lowerbound' in parts or 'upperbound' in parts:
        return None
    if 'multipv' in parts and parts[parts.index('multipv') + 1] != '1':
        return None
    i = parts.index('score')
    try:
        return parts[i + 1], int(parts[i + 2])
    except (IndexError, ValueError):
        return None


# (rank, (first move of the line, score)) of a UCI 'info' line of a multi-line search, or None for a line without a
# score, a move or a rank, or a bound from an unfinished search
def parseLine(line):
    parts = line.split()
    if 'score' not in parts or 'multipv' not in parts or 'pv' not in parts or 'lowerbound' in parts \
            or 'upperbound' in parts:
        return None
    try:
        rank = int(parts[parts.index('multipv') + 1])
        i = parts.index('score')
        return rank, (parts[parts.index('pv') + 1], (parts[i + 1], int(parts[i + 2])))
    except (IndexError, ValueError):
        return None


# the depth of a UCI 'info' line (0 when it names none)
def lineDepth(line):
    parts = line.split()
    try:
        return int(parts[parts.index('depth') + 1])
    except (ValueError, IndexError):
        return 0


# the moves (codes) of a UCI 'info' line's line ('pv ...'), or []
def parsePv(line):
    parts = line.split()
    if 'pv' not in parts:
        return []
    return parts[parts.index('pv') + 1:]


# the nodes per second a UCI 'info' line reports, or None
def lineNps(line):
    parts = line.split()
    try:
        return int(parts[parts.index('nps') + 1])
    except (ValueError, IndexError):
        return None


# the (win, draw, loss) chances in per mille, for the side to move, of a UCI 'info' line sent with UCI_ShowWDL
# (None when it has none)
def parseWdl(line):
    parts = line.split()
    try:
        i = parts.index('wdl')
        return int(parts[i + 1]), int(parts[i + 2]), int(parts[i + 3])
    except (ValueError, IndexError):
        return None


# [(move code, score in pawns, wdl or None)] of a multi-line search, best first, each move once, from its deepest
# depth that reported every line: a search stopped part way through a depth has reported only some of that depth's
# lines, and putting them beside the lines of the depth before can list one move twice, with scores from two different
# depths. byDepth: depth -> {rank -> (first move of its line, UCI score[, wdl])}, as parseLine and parseWdl read them
def fullDepth(byDepth):
    """The deepest depth of a multipv search where every line was reported (or None)."""
    if not byDepth:
        return None
    most = max(len(lines) for lines in byDepth.values())
    return max(d for d, lines in byDepth.items() if len(lines) == most)


def bestLines(byDepth):
    depth = fullDepth(byDepth)
    if depth is None:
        return []
    found, seen = [], set()
    for _, line in sorted(byDepth[depth].items()):
        move, value = line[0], line[1]
        if move not in seen:
            seen.add(move)
            found.append((move, scoreInPawns(value), line[2] if len(line) > 2 else None))
    return found


# a UCI score in pawns for the side to move, on chessAi's scale (a forced mate is near +-chessAi.CHECKMATE)
def scoreInPawns(score):
    kind, value = score
    if kind == 'mate':
        if value == 0:
            return -chessAi.CHECKMATE  # mated already
        return (chessAi.CHECKMATE - abs(value)) * (1 if value > 0 else -1)
    return value / 100


class Engine:
    def __init__(self, command=None, worker_url=WORKER_URL, channel='main', start_seconds=START_SECONDS, saved=False,
                 hint=False, threads=None):
        self.command = command  # desktop: the command to run (a list); None: findExecutable()
        self.fixedThreads = threads  # desktop: the threads to run on, instead of what the machine allows (tools)
        self.worker_url = worker_url
        self.channel = channel
        self.start_seconds = start_seconds
        self.saved = saved  # browser: its .wasm parts may be saved on the device (the hint engine, prepareHintEngine)
        # the hint engine runs on more threads, with more hash, than the computer's: in the browser the threaded build
        # (HINT_THREADED_URL) where the page allows it, on desktop the same executable on hintThreads() threads
        self.hint = hint
        self.threads = 1  # the threads it runs on (set as it starts)
        self.threadedFailed = False  # browser: the threaded build didn't start, so the single-threaded one runs
        self.state = 'off'  # 'off' -> 'starting' -> 'ready', or 'failed'
        self.name = None  # the engine's own name, from 'id name'
        self._proc = None
        self._lines = queue.Queue()  # desktop: lines read by the reader thread
        self._lock = None  # one search at a time
        self._elo = 'unset'  # the strength limit set last
        self._multipv = 'unset'  # the number of lines it was told to search last
        self._searching = False  # a 'go' whose bestmove hasn't been read yet (its search was cancelled)
        # tools (hint_match): searches of `seconds` become 'go nodes seconds*nodesPerSecond', so several matches can
        # share a machine without the load changing what each search finds; None: 'go movetime' (the game)
        self.nodesPerSecond = None
        self.lastNps = None  # nodes per second in the last search's last report (calibration)
        # the last search's best line, from its last exact report: (win, draw, loss) per mille for the side to move
        # (the hint engine, UCI_ShowWDL) or None, and its moves (codes)
        self.lastWdl = None
        self.lastPv = []
        self.lastReplies = {}
        self.lastScore = None  # the last search's score in pawns for the side to move (tools read the computer's)

    @property
    def busy(self):
        return self._lock is not None and self._lock.locked()

    def start(self):
        """Starts the engine in the background (call it from the running game loop)."""
        if self.state != 'off' or not ENABLED:
            return
        self.state = 'starting'
        asyncio.ensure_future(self._handshake())

    async def ready(self, timeout=0):
        """Whether the engine answers; waits up to timeout seconds for one that is still starting."""
        if not ENABLED:
            return False
        self.start()
        deadline = time.time() + timeout
        while self.state == 'starting' and time.time() < deadline:
            await asyncio.sleep(POLL_SECONDS)
        return self.state == 'ready'

    async def go(self, moves, seconds, elo=None, search_moves=None, start=None, multipv=None):
        """Searches the position after moves (Move.getCode codes from the start position, or from the FEN start)
        for seconds, at most elo strong (None: full strength). Returns (best move code or None, score in pawns for
        the side to move, or None), or None when the engine isn't ready or fails. With multipv lines (2 or more) the
        result has a third item: [(move code, score in pawns)] for the best lines, best first."""
        if self.state != 'ready':
            return None
        if self._lock is None:
            self._lock = asyncio.Lock()
        async with self._lock:
            try:
                return await self._search(moves, seconds, elo, search_moves, start, multipv)
            except asyncio.CancelledError:
                if self._searching:
                    self._send('stop')  # the next search first reads this one's bestmove (see _search)
                raise
            except Exception as e:
                print("Stockfish: stopped working -", e)
                if self._threaded():  # the next hint or analysis starts the single-threaded build
                    self._useSingleThreaded()
                    self.state = 'off'
                    return None
                self.state = 'failed'
                self.close()
                return None

    async def _search(self, moves, seconds, elo, search_moves=None, start=None, multipv=None):
        # a search cancelled earlier may still be answering: its bestmove comes first (an engine answers isready
        # even while it searches, so readyok alone doesn't mean it is done)
        if self._searching:
            self._send('stop')
            await self._waitFor('bestmove', ANSWER_GRACE)
            self._searching = False
        self._send('isready')
        await self._waitFor('readyok', ANSWER_GRACE)
        if elo != self._elo:
            if elo is None:
                self._send('setoption name UCI_LimitStrength value false')
            else:
                self._send('setoption name UCI_LimitStrength value true')
                self._send('setoption name UCI_Elo value %d' % elo)
            self._elo = elo
        lines = max(1, multipv or 1)
        if lines != self._multipv:  # (every other search is the single best line)
            self._send('setoption name MultiPV value %d' % lines)
            self._multipv = lines
        self._send(('position fen ' + start if start else 'position startpos')
                   + (' moves ' + ' '.join(moves) if moves else ''))
        if self.nodesPerSecond:
            go = 'go nodes %d' % max(1, round(seconds * self.nodesPerSecond))
            wait = max(NODES_DEADLINE_MIN, seconds * NODES_DEADLINE_FACTOR)  # a loaded machine may be slow
        else:
            go = 'go movetime %d' % max(1, round(seconds * 1000))
            wait = seconds
        if search_moves:  # last: Stockfish reads every word after searchmoves as a move, movetime too
            go += ' searchmoves ' + ' '.join(search_moves)
        self._send(go)
        self._searching = True
        score = None
        ranked = {}  # multipv: depth -> {rank -> (first move of its line, score, wdl or None)}
        deadline = time.time() + wait + ANSWER_GRACE
        self.lastWdl, self.lastPv, self.lastScore = None, [], None
        self.lastReplies = {}  # multipv: each line's first move -> the reply its line expects, at bestLines' depth
        replies = {}  # multipv: depth -> {first move of a line -> its reply}
        while True:
            for line in self._take():
                if line.startswith('info'):
                    exact = parseScore(line)  # the best line's, and not a bound
                    if exact:
                        score = exact
                        self.lastWdl = parseWdl(line) or self.lastWdl
                        self.lastPv = parsePv(line) or self.lastPv
                    nps = lineNps(line)
                    if nps:
                        self.lastNps = nps
                    if lines > 1:
                        found = parseLine(line)
                        if found:
                            ranked.setdefault(lineDepth(line), {})[found[0]] = found[1] + (parseWdl(line),)
                            pv = parsePv(line)
                            if len(pv) > 1:
                                replies.setdefault(lineDepth(line), {})[pv[0]] = pv[1]
                elif line.startswith('bestmove'):
                    self._searching = False
                    parts = line.split()
                    best = parts[1] if len(parts) > 1 and parts[1] != '(none)' else None
                    result = best, (scoreInPawns(score) if score else None)
                    self.lastScore = result[1]
                    if lines > 1:
                        self.lastReplies = dict(replies.get(fullDepth(ranked), {}))
                        return result + (bestLines(ranked),)
                    return result
            if time.time() > deadline:
                raise EngineError("no answer to 'go'")
            await asyncio.sleep(POLL_SECONDS)

    def _threaded(self):
        """Browser: whether this engine runs the threaded build (HINT_THREADED_URL)."""
        return WASM and self.hint and self.threads > 1 and not self.threadedFailed

    def _useSingleThreaded(self):
        """Browser: the threaded build failed, so from now on this engine runs the single-threaded one. That build is
        also saved on the device when the threaded one was (prepareHintEngine), so the next visit finds it there."""
        self.threadedFailed = True
        self.close()
        self.threads, self._searching, self._elo = 1, False, 'unset'  # a new worker: nothing from the old one
        self._multipv = 'unset'
        if self.saved and saveState():
            try:
                js.eval("window.chessSfSaveState = ''")
                js.eval("window.chessSfSave(%s)" % json.dumps(singleThreadedParts()))
            except Exception as e:
                print("Stockfish: could not save the hint engine -", e)

    async def _handshake(self):
        try:
            while self.saved and saveState() == 'saving':  # its files are on their way into the cache: load them from there
                await asyncio.sleep(0.1)
            self._open()
            self._send('uci')
            for line in await self._waitFor('uciok', self.start_seconds):
                if line.startswith('id name '):
                    self.name = line[len('id name '):]
            if not WASM:
                self.threads = self.fixedThreads or (hintThreads(os.cpu_count()) if self.hint
                                                     else max(1, min(4, (os.cpu_count() or 2) // 2)))
            self._send('setoption name Hash value %d' % (hintHash() if self.hint and self.threads > 1 else HASH_MB))
            if not WASM or self.threads > 1:
                self._send('setoption name Threads value %d' % self.threads)
            if self.hint:  # each line's win/draw/loss chances, for the winning try (searchWinningTry)
                self._send('setoption name UCI_ShowWDL value true')
            self._send('isready')
            await self._waitFor('readyok', self.start_seconds)
            self.state = 'ready'
            print("Stockfish: ready -", self.name, "(%d thread%s)" % (self.threads, '' if self.threads == 1 else 's'))
        except Exception as e:
            if self._threaded():  # the threaded build: the single-threaded one
                print("Stockfish: the threaded hint engine did not start, it runs on one thread -", e)
                self._useSingleThreaded()
                await self._handshake()
                return
            print("Stockfish: not available, the game's own AI plays -", e)
            self.state = 'failed'
            self.close()

    # the lines up to and including the first that starts with prefix
    async def _waitFor(self, prefix, seconds):
        seen = []
        deadline = time.time() + seconds
        while True:
            for line in self._take():
                seen.append(line)
                if line.startswith(prefix):
                    return seen
            if time.time() > deadline:
                raise EngineError("no '%s' from the engine" % prefix)
            await asyncio.sleep(POLL_SECONDS)

    # --- the two ways to reach an engine

    def _open(self):
        if WASM:
            if js is None:
                raise EngineError("no JavaScript bridge")
            js.eval(JS_HELPERS)
            url, parts, self.threads = self.worker_url, [], 1
            if self.hint and not self.threadedFailed and browserThreads() > 1:
                url, parts, self.threads = HINT_THREADED_URL, threadedParts(), browserThreads()
            if self.saved:
                url = str(js.eval("window.chessSfCachedWorker(%s, %s)" % (json.dumps(url), json.dumps(parts))))
            js.eval("window.chessSfStart(%s, %s)" % (json.dumps(self.channel), json.dumps(url)))
            return
        command = self.command
        if command is None:
            path = findExecutable()
            if path is None:
                raise EngineError("no stockfish executable found (set STOCKFISH_PATH, or put one in engines/)")
            command = [path]
        # an argument list, never a command line a shell (or Windows) would parse
        if not isinstance(command, (list, tuple)) or not command or not all(isinstance(a, str) for a in command):
            raise EngineError("the engine command must be a list of arguments")
        flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)  # Windows: no console window
        self._proc = subprocess.Popen(list(command), shell=False, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, text=True, bufsize=1, creationflags=flags)
        threading.Thread(target=self._readLoop, args=(self._proc,), daemon=True).start()

    def _readLoop(self, proc):
        try:
            for line in proc.stdout:
                self._lines.put(line.strip())
        except Exception:
            pass

    def _send(self, line):
        if WASM:
            js.eval("window.chessSfSend(%s, %s)" % (json.dumps(self.channel), json.dumps(line)))
        elif self._proc is not None:
            try:
                self._proc.stdin.write(line + '\n')
                self._proc.stdin.flush()
            except (OSError, ValueError) as e:
                raise EngineError("the engine closed (%s)" % e)

    def _take(self):
        if WASM:
            failed = str(js.eval("window.chessSfFailed(%s)" % json.dumps(self.channel)) or '')
            if failed:
                raise EngineError(failed)
            raw = str(js.eval("window.chessSfTake(%s)" % json.dumps(self.channel)) or '')
            return [line.strip() for line in raw.split('\n') if line.strip()]
        lines = []
        while True:
            try:
                lines.append(self._lines.get_nowait())
            except queue.Empty:
                break
        if not lines and self._proc is not None and self._proc.poll() is not None:
            raise EngineError("the engine exited")
        return lines

    def close(self):
        if WASM and js is not None:  # the worker stops (a later start makes a new one)
            try:
                js.eval("window.chessSfStop && window.chessSfStop(%s)" % json.dumps(self.channel))
            except Exception:
                pass
        if self._proc is not None:
            try:
                self._proc.stdin.write('quit\n')
                self._proc.stdin.flush()
            except (OSError, ValueError):
                pass
            try:
                self._proc.kill()
                self._proc.wait(2)
            except (OSError, subprocess.TimeoutExpired):
                pass
            self._proc = None


engine = Engine()
hintEngine = Engine(worker_url=HINT_WORKER_URL, channel='hint', start_seconds=HINT_START_SECONDS, saved=True,
                    hint=True)
# the opponent model of the hint that plays for a win (searchWinningHint): the computer's own build and settings, kept
# apart from `engine` so a prediction never touches the computer's hash; it starts on the first hint that uses it
predictor = Engine(channel='predict')
atexit.register(lambda: engine.close())  # desktop: the engine quits with the game
atexit.register(lambda: hintEngine.close())
atexit.register(lambda: predictor.close())


def moveCodes(gs):
    return [move.getCode() for move in gs.moveLog]


def nonRepetitionMoves(gs, validMoves, history):
    """Moves that do not immediately claim a third occurrence, unless every move does."""
    if not history:
        return validMoves
    candidates = []
    for move in validMoves:
        gs.makeMove(move)
        repeated = history.count(gs.getPositionKey()) >= 2
        gs.undoMove()
        if not repeated:
            candidates.append(move)
    return candidates or validMoves


hintMoves = nonRepetitionMoves

# a move that repeats the position a third time ends the game in a draw; the computer and the hints play on instead,
# unless every other move scores worse than this (pawns, for the side to move): then the draw is the better result
REPETITION_MARGIN = 0.5


def takesTheDraw(score):
    """Whether claiming a repetition beats playing on, when the best move that doesn't repeat scores score."""
    return score is not None and score < -REPETITION_MARGIN


def repeatingMoves(validMoves, candidates):
    return [move for move in validMoves if move not in candidates]


async def stockfishChoice(eng, gs, validMoves, candidates, level, seconds):
    """The computer's move by Stockfish (eng) at level for seconds, by findBestMove's rules: the best of candidates
    (the moves that don't repeat a third time), or the repetition when playing on scores worse than
    REPETITION_MARGIN. (move, its score, whether it repeats), or None when eng found nothing usable. Shared by
    findBestMove and predictReply, so a prediction follows the same rules as the computer."""
    found = await eng.go(moveCodes(gs), seconds, LEVEL_ELO[level], start=gs.startFen,
                         search_moves=[move.getCode() for move in candidates])
    move = gs.findMoveByCode(found[0], validMoves) if found and found[0] else None
    if move not in candidates:
        return None
    repeating = repeatingMoves(validMoves, candidates)
    if repeating and takesTheDraw(found[1]):
        return repeating[0], found[1], True
    return move, found[1], False


async def findBestMove(gs, validMoves, level=None, history=()):
    """The computer's move at the difficulty chessAi.LEVELS[level] (chessAi.LEVEL when None): Stockfish held to
    that level's strength (LEVEL_ELO) for the level's time, or chessAi's own search without it."""
    if not validMoves:
        return None
    level = chessAi.LEVEL if level is None else level
    candidates = nonRepetitionMoves(gs, validMoves, history)
    repeating = repeatingMoves(validMoves, candidates)
    name, seconds = chessAi.LEVELS[level][:2]
    if len(validMoves) > 1 and not gs.playerWantsToPlayAsBlack and await engine.ready(READY_WAIT):
        chosen = await stockfishChoice(engine, gs, validMoves, candidates, level, seconds)
        if chosen is not None:
            move, score, repeats = chosen
            if repeats:
                print("AI (%s, Stockfish): %s repeats, as playing on scores %s" % (name, move.getCode(), score))
            else:
                print("AI (%s, Stockfish): %s score %s" % (name, move.getCode(), score))
            return move
    move = await chessAi.findBestMove(gs, validMoves, level, history)
    if move in candidates or not repeating:
        return move
    # chessAi chose to repeat: it plays on if a move that doesn't repeat is about as good, searched at the same level
    maxDepth, noise = chessAi.LEVELS[level][2:4]
    score, other, _ = await chessAi.searchPosition(gs, candidates, seconds, maxDepth, noise, history=history)
    return move if takesTheDraw(score) or other is None else other


async def searchPosition(gs, validMoves, seconds, history=()):
    """Like chessAi.searchPosition: (score for the side to move in pawns, best move, depth), searched by Stockfish
    at full strength when it is there (depth is then 0: Stockfish keeps it to itself)."""
    if validMoves and not gs.playerWantsToPlayAsBlack and await engine.ready(READY_WAIT):
        found = await engine.go(moveCodes(gs), seconds, start=gs.startFen)
        move = gs.findMoveByCode(found[0], validMoves) if found and found[0] else None
        if move is not None and found[1] is not None:
            return found[1], move, 0
    return await chessAi.searchPosition(gs, validMoves, seconds, history=history)


async def searchHintPosition(gs, validMoves, seconds, history=()):
    """Searches a hint with the full browser build, without changing the gameplay engine. A hint doesn't wait for
    that engine while it loads (it starts on the first hint, or at sign-in: prepareHintEngine): searchPosition
    answers meanwhile."""
    if validMoves and await hintEngine.ready(0):
        candidates = nonRepetitionMoves(gs, validMoves, history)
        found = await hintEngine.go(moveCodes(gs), seconds, start=gs.startFen,
                                    search_moves=[move.getCode() for move in candidates])
        move = gs.findMoveByCode(found[0], validMoves) if found and found[0] else None
        if move is not None and found[1] is not None:
            repeating = repeatingMoves(validMoves, candidates)
            if repeating and takesTheDraw(found[1]):
                return 0.0, repeating[0], 0  # the draw is better than any move that plays on
            return found[1], move, 0
    return await searchPosition(gs, validMoves, seconds, history=history)


# the hint's thinking time: a forced reply needs little, the opening is well trodden, and the more pieces (and moves)
# a position has, the more a deeper search finds in it; that is where games against the computer are won
HINT_FORCED_SECONDS = 1.5  # two legal moves or fewer
HINT_OPENING_SECONDS = 4.0  # the first HINT_OPENING_PLIES plies
HINT_OPENING_PLIES = 12
HINT_BASE_SECONDS = 5.0  # a bare ending
HINT_MAX_SECONDS = 12.0  # a full middlegame
PIECE_WEIGHT = {'Q': 4, 'R': 2, 'B': 1, 'N': 1}  # a side's full set of pieces weighs 12


def hintSeconds(gs, validMoves):
    """The seconds a hint searches for in this position (validMoves: its legal moves)."""
    if len(validMoves) <= 2:
        return HINT_FORCED_SECONDS
    if len(gs.moveLog) < HINT_OPENING_PLIES and gs.startFen is None:
        return HINT_OPENING_SECONDS
    material = sum(PIECE_WEIGHT.get(square[1], 0) for row in gs.board for square in row if square != '--')
    complexity = 0.7 * min(1.0, material / 24) + 0.3 * min(1.0, len(validMoves) / 40)
    return round(min(HINT_MAX_SECONDS, HINT_BASE_SECONDS + (HINT_MAX_SECONDS - HINT_BASE_SECONDS) * complexity), 1)


DRAWISH_MARGIN = 0.3  # a position this close to equal (in pawns) is drawish: the hint offers a winning try as well
ALTERNATIVE_MARGIN = 0.5  # the winning try, searched on its own, may score this much less than the best move (pawns)
ALTERNATIVE_LINES = 4  # the best move and up to three others
TRY_MARGIN = 0.3  # a winning try is one of the lines this close (in pawns) to the best line
TRY_MIN_GAIN = 15  # ... whose chance of winning beats the hint's by this much (per mille), or there is no try


def isDrawish(score):
    return score is not None and abs(score) <= DRAWISH_MARGIN


def pickWinningTry(lines, best=None):
    """The winning try among the lines of a multi-line search ([(move code, score in pawns, wdl or None)], best first,
    as bestLines gives them): of the lines within TRY_MARGIN of the best, not best (the hint's move code) and with no
    forced mate either way, the one Stockfish gives the best chance of winning (its wdl's first number; fewer losses
    break a tie), when that chance beats the hint's own by TRY_MIN_GAIN. (move code, score, wdl, the hint's wdl), or
    None when no line does."""
    if not lines:
        return None
    top = lines[0][1]
    hintWdl = next((wdl for code, _, wdl in lines if code == best), None) or lines[0][2]
    if hintWdl is None:
        return None
    candidates = [(code, score, wdl) for code, score, wdl in lines
                  if code != best and wdl is not None and score >= top - TRY_MARGIN
                  and abs(score) < chessAi.MATE_THRESHOLD]
    if not candidates:
        return None
    code, score, wdl = max(candidates, key=lambda line: (line[2][0], -line[2][2]))
    if wdl[0] < hintWdl[0] + TRY_MIN_GAIN:
        return None
    return code, score, wdl, hintWdl


async def searchWinningTry(gs, validMoves, seconds, history=(), best=None, score=None):
    """In a drawish position, the move that plays for a win beside the hint (best, the Move already suggested; score,
    its score in pawns for the side to move): Stockfish's lines within TRY_MARGIN of its best, from one multi-line
    search with their win/draw/loss chances, give the try (pickWinningTry), which then gets a search of its own
    (checkAlternative) and is kept only if it holds (alternativeHolds). {'move', 'score', 'wdl', 'hintWdl'} (wdl in per
    mille for the side to move), or None: no try, the hint engine not ready, or a try that doesn't hold."""
    if len(validMoves) < 2 or not await hintEngine.ready(0):
        return None
    candidates = nonRepetitionMoves(gs, validMoves, history)
    found = await hintEngine.go(moveCodes(gs), seconds, start=gs.startFen, multipv=ALTERNATIVE_LINES,
                                search_moves=[move.getCode() for move in candidates])
    if not found or len(found) < 3 or not found[2]:
        return None
    picked = pickWinningTry(found[2], best.getCode() if best is not None else None)
    if picked is None:
        return None
    code, _, wdl, hintWdl = picked
    move = gs.findMoveByCode(code, validMoves)
    if move is None:
        return None
    checked = await checkAlternative(gs, move, seconds)
    if not alternativeHolds(checked, score if score is not None else found[2][0][1]):
        return None
    return {'move': move, 'score': checked, 'wdl': wdl, 'hintWdl': hintWdl}


async def checkAlternative(gs, move, seconds):
    """The score (in pawns, for the side to move in gs) of playing move, from a search of its own: the position after
    it, searched for its single best line by the hint engine. A multi-line search shares its time between its lines,
    and in an endgame it can score a losing move as a draw (a run of checks it takes for a perpetual), so the winning
    try is searched again before it is shown. gs is played on and set back (a copy the caller owns);
    None when the hint engine can't search."""
    return (await checkAlternativeDetailed(gs, move, seconds))[0]


async def checkAlternativeDetailed(gs, move, seconds):
    """checkAlternative's search, with what else it found: (score, (win, draw, loss) per mille for the side to move in
    gs or None, the opponent's best reply code or None). (None, None, None) when the hint engine can't search."""
    if not await hintEngine.ready(0):
        return None, None, None
    gs.makeMove(move)
    try:
        if not gs.getValidMoves():  # the move ends the game
            if gs.inCheck:
                return chessAi.CHECKMATE, (1000, 0, 0), None
            return chessAi.STALEMATE, (0, 1000, 0), None
        found = await hintEngine.go(moveCodes(gs), seconds, start=gs.startFen)
    finally:
        gs.undoMove()
    if not found or found[1] is None:
        return None, None, None
    wdl = hintEngine.lastWdl
    reply = hintEngine.lastPv[0] if hintEngine.lastPv else found[0]
    # the search scores it for the opponent, who is to move after it
    return -found[1], ((wdl[2], wdl[1], wdl[0]) if wdl else None), reply


def alternativeHolds(score, best, margin=ALTERNATIVE_MARGIN):
    """Whether an alternative that checkAlternative scored stays safe beside the best move's score (both in pawns, for
    the side to move): no more than margin worse, and no forced mate against it."""
    if score is None or score <= -chessAi.MATE_THRESHOLD:
        return False
    return best is None or score >= best - margin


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
        found = await hintEngine.go(moveCodes(gs), seconds, start=gs.startFen)
        if not found or found[1] is None:
            return None, None
        return found[1], hintEngine.lastWdl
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
    if (move is None or score is None or len(validMoves) <= 2 or hintEngine.state != 'ready'
            or abs(score) >= WINNING_EVAL):
        return plain
    candidates = nonRepetitionMoves(gs, validMoves, history)
    if move not in candidates:  # it takes a repetition: the draw is better than playing on
        return dict(plain, wdl=(0, 1000, 0), reason='draw')
    bestWdl, bestPv = hintEngine.lastWdl, list(hintEngine.lastPv)
    spent += seconds * shares['multi']
    plain['spentSeconds'] = spent
    found = await hintEngine.go(moveCodes(gs), seconds * shares['multi'], start=gs.startFen,
                                multipv=ALTERNATIVE_LINES, search_moves=[m.getCode() for m in candidates])
    if not found or len(found) < 3 or not found[2]:
        return plain
    lines = found[2]
    expected = dict(hintEngine.lastReplies)  # the reply each line expects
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


IMPOSSIBLE_LEVEL = len(chessAi.LEVELS) - 1


async def searchHintFor(gs, validMoves, seconds, history=(), level=None):
    """Not used by the game: keep-game failed its gate (2026-11-29), so main.py calls searchHintPosition. Kept so the
    game-side wiring can come back if a later policy passes. (score, Move, info): against the computer at Impossible (level), the hint that plays for a win
    by keeping pieces on the board (searchWinningHint with keep, in the game's budget), info its dict; otherwise the
    plain hint (searchHintPosition), info None. gs is a copy the caller owns."""
    if level == IMPOSSIBLE_LEVEL:
        found = await searchWinningHint(gs, validMoves, seconds, history=history, keep=True, budget='game')
        return found['score'], found['move'], found
    score, move, _ = await searchHintPosition(gs, validMoves, seconds, history=history)
    return score, move, None


def _repeats(gs, move, history):
    """Whether move brings back a position already in history (once or more)."""
    gs.makeMove(move)
    try:
        return gs.getPositionKey() in history
    finally:
        gs.undoMove()


async def analyzePosition(gs, validMoves, seconds, history=()):
    """Like searchPosition, for the analysis after the game: searched by the hint engine (the full build), which it
    waits for while it loads, so one game's scores all come from the same engine."""
    if validMoves and not gs.playerWantsToPlayAsBlack and await hintEngine.ready(HINT_START_SECONDS):
        found = await hintEngine.go(moveCodes(gs), seconds, start=gs.startFen)
        move = gs.findMoveByCode(found[0], validMoves) if found and found[0] else None
        if move is not None and found[1] is not None:
            return found[1], move, 0
    return await searchPosition(gs, validMoves, seconds, history=history)


async def evaluate(gs, seconds):
    """The position's score for the side to move in pawns from a short Stockfish search, or None when Stockfish
    isn't ready or is busy (the caller then judges for itself)."""
    if engine.state != 'ready' or engine.busy or gs.playerWantsToPlayAsBlack:
        return None
    found = await engine.go(moveCodes(gs), seconds, start=gs.startFen)
    return found[1] if found else None


def hintThreads(cores):
    """The hint engine's threads on a device with this many cores (None: unknown): all but SPARE_CORES, up to
    HINT_MAX_THREADS, at least one."""
    return max(1, min(HINT_MAX_THREADS, (cores or 1) - SPARE_CORES))


def smallDevice():
    """Browser: a phone or tablet, or a device with 4 GB of memory or less (chessSfSmallDevice); False on desktop."""
    if not WASM or js is None:
        return False
    try:
        js.eval(JS_HELPERS)
        return bool(js.eval("window.chessSfSmallDevice()"))
    except Exception:
        return False


def browserThreads():
    """Browser: the threads the hint engine runs on, hintThreads() of the cores when the page can run threads
    (cross-origin isolated), at most SMALL_DEVICE_THREADS on a small device, else 1; 1 on desktop."""
    if not WASM or js is None:
        return 1
    try:
        js.eval(JS_HELPERS)
        cores = int(js.eval("window.chessSfThreadCores()") or 0)
    except Exception:
        return 1
    threads = hintThreads(cores) if cores else 1
    return min(threads, SMALL_DEVICE_THREADS) if threads > 1 and smallDevice() else threads


def hintHash():
    """The hint engine's hash in MB when it runs threads: HINT_HASH_MB, SMALL_DEVICE_HASH_MB on a small device."""
    return SMALL_DEVICE_HASH_MB if smallDevice() else HINT_HASH_MB


def threadedParts():
    base = HINT_THREADED_URL[:-len('.js')]
    return ['%s-part-%d.wasm' % (base, i) for i in range(HINT_THREADED_PARTS)]


def singleThreadedParts():
    base = HINT_WORKER_URL[:-len('.js')]
    return ['%s-part-%d.wasm' % (base, i) for i in range(HINT_WORKER_PARTS)]


def hintEngineParts():
    """The files of the hint engine this page runs: the threaded build's where it can run threads, else the
    single-threaded build's."""
    if browserThreads() > 1 and not hintEngine.threadedFailed:
        return threadedParts()
    return singleThreadedParts()


def saveState():
    """Browser: how saving the hint engine on the device goes (window.chessSfSaveState); '' elsewhere."""
    if not WASM or js is None:
        return ''
    try:
        return str(js.eval("window.chessSfSaveState || ''") or '')
    except Exception:
        return ''


def prepareHintEngine():
    """Called once a player is signed in. In the browser the hint engine (137 MB, 99 MB threaded) is saved on the
    device the first time (Cache Storage; found there on later visits), and the engine starts from it, so hints and
    the analysis don't wait for the download; on desktop the engine just starts."""
    if not ENABLED:
        return
    if WASM and js is not None:
        try:
            js.eval(JS_HELPERS)
            js.eval("window.chessSfSave(%s)" % json.dumps(hintEngineParts()))
        except Exception as e:
            print("Stockfish: could not save the hint engine -", e)
    hintEngine.start()

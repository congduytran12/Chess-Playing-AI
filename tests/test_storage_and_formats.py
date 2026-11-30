# Network message handling, PGN, the daily hint count, the saved settings and the browser helpers
import json
import os
import tempfile
import time
import unittest

import support  # noqa: F401  (puts game/ on the path)
import asyncio
import account
import browser
import hints
import network
import pgn
import settings
from engine import GameState
from network import NetworkManager, roomName


def event(msgId, body, serverTime=None):
    msg = {'id': msgId, 'event': 'message', 'message': body}
    if serverTime is not None:
        msg['time'] = serverTime
    return msg


class NetworkTest(unittest.TestCase):
    def setUp(self):
        self.net = NetworkManager()
        self.net._generation = 1

    def test_only_json_objects_are_queued(self):
        for i, body in enumerate(('123', '[]', '"text"', 'not json', None)):
            self.assertFalse(self.net._accept(event('bad%d' % i, body)), body)
        self.assertTrue(self.net._accept(event('ok', json.dumps({'type': 'state'}))))
        self.assertEqual(self.net.get_messages(), [{'type': 'state', '_time': None}])  # no server time given
        self.assertEqual(self.net.get_messages(), [])

    def test_duplicates_and_old_listeners_are_ignored(self):
        self.assertTrue(self.net._accept(event('a', '{}')))
        self.assertFalse(self.net._accept(event('a', '{}')))
        self.assertFalse(self.net._accept(event('b', '{}'), generation=0))

    def test_the_oldest_ids_are_forgotten_first(self):
        for i in range(network.SEEN_IDS_KEPT + 50):
            self.net._accept(event('id%04d' % i, '{}'))
        self.assertEqual(len(self.net.seen_ids), network.SEEN_IDS_KEPT)
        self.assertNotIn('id0000', self.net.seen_ids)
        self.assertIn('id%04d' % (network.SEEN_IDS_KEPT + 49), self.net.seen_ids)

    def test_messages_carry_the_server_time(self):
        # the sender can't fake '_time': it is always ntfy's time of receipt
        self.net._accept(event('a', json.dumps({'type': 'ping', '_time': 5}), serverTime=1000))
        self.net._accept(event('b', json.dumps({'type': 'ping'}), serverTime=900))  # an older one, replayed
        self.net._accept(event('c', json.dumps({'type': 'ping'})))
        self.assertEqual([m['_time'] for m in self.net.get_messages()], [1000, 900, None])
        self.assertEqual(self.net.server_time, 1000)

    def test_a_second_room_in_the_same_page_does_not_crash(self):
        # the browser build: pygbag hands callbacks to JavaScript as plain functions (no destroy()); joining a second
        # room used to call destroy() on the first room's and raise AttributeError, which ended the game
        from unittest import mock
        started = []
        window = mock.Mock()
        window.start_ntfy_sse.side_effect = lambda topic, since, cb, eb: started.append((topic, cb))
        with mock.patch.object(network, 'WASM', True), mock.patch.object(network, 'js', mock.Mock(window=window)), \
                mock.patch.object(network, 'create_proxy', lambda fn: fn, create=True):  # pygbag's: no proxy
            self.net.set_topic('111111')
            self.net.set_topic('222222')
            self.assertEqual([topic for topic, _ in started],
                             ['chess_app_multiplayer_111111', 'chess_app_multiplayer_222222'])
            self.assertEqual(window.stop_ntfy_sse.call_count, 2)
            # a Pyodide proxy is freed when the room changes
            proxy = mock.Mock()
            self.net._sse_cb = proxy
            self.net.set_topic('333333')
            proxy.destroy.assert_called_once()
        self.net.running = False

    def test_room_names_fit_ntfy_topics(self):
        self.assertEqual(roomName(' ab c/1é_- '), 'ABC1_-')


class PgnTest(unittest.TestCase):
    def test_round_trip(self):
        gs = GameState()
        moves = gs.getValidMoves()
        for code in "e2e4 e7e5 g1f3 b8c6 f1c4 g8f6 e1g1".split():
            moves = gs.makeMoveWithSan(gs.findMoveByCode(code, moves), moves)
        text = pgn.buildPgn(gs.moveLog, [("White", "A"), ("Black", "B"), ("Result", "*")], '*')
        headers, sans = pgn.parsePgn(text)
        self.assertEqual(headers['White'], 'A')
        self.assertEqual(sans, ['e4', 'e5', 'Nf3', 'Nc6', 'Bc4', 'Nf6', 'O-O'])

    def test_comments_variations_and_byte_order_mark(self):
        text = '﻿[Event "x"]\n\n1. e4 {best by test} e5 (1... c5 2. Nf3) 2. Nf3 $1 Nc6 1-0\n'
        headers, sans = pgn.parsePgn(text)
        self.assertEqual(headers.get('Event'), 'x')
        self.assertEqual(sans, ['e4', 'e5', 'Nf3', 'Nc6'])


class HintsTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = hints.STORAGE_FILE
        hints.STORAGE_FILE = os.path.join(self.folder.name, 'hints.json')
        hints._saved = None

    def tearDown(self):
        hints.STORAGE_FILE = self.saved
        hints._saved = None
        self.folder.cleanup()

    def test_daily_limit(self):
        self.assertEqual(hints.remaining(), hints.HINTS_PER_DAY)
        for _ in range(hints.HINTS_PER_DAY):
            hints.use()
        self.assertEqual(hints.remaining(), 0)
        hints._saved = None  # as after a restart
        self.assertEqual(hints.remaining(), 0)

    def test_a_new_day_starts_over(self):
        with open(hints.STORAGE_FILE, 'w') as f:
            json.dump({'day': '2000-01-01', 'used': hints.HINTS_PER_DAY}, f)
        self.assertEqual(hints.remaining(), hints.HINTS_PER_DAY)

    def test_a_broken_file_counts_as_unused(self):
        with open(hints.STORAGE_FILE, 'w') as f:
            f.write('garbage')
        self.assertEqual(hints.remaining(), hints.HINTS_PER_DAY)


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.saved = settings.STORAGE_FILE
        settings.STORAGE_FILE = os.path.join(self.folder.name, 'settings.json')
        settings._values = None

    def tearDown(self):
        settings.STORAGE_FILE = self.saved
        settings._values = None
        self.folder.cleanup()

    def test_values_are_kept_between_starts(self):
        self.assertEqual(settings.get('board', 'Green'), 'Green')
        settings.put('board', 'Brown')
        settings.put('pieces', 'Classic')
        settings._values = None  # as after a restart
        self.assertEqual((settings.get('board'), settings.get('pieces')), ('Brown', 'Classic'))

    def test_a_broken_file_gives_the_defaults(self):
        with open(settings.STORAGE_FILE, 'w') as f:
            f.write('[1, 2')
        self.assertEqual(settings.get('board'), settings.DEFAULTS['board'])
        self.assertIsNone(settings.get('no such setting'))


class BrowserTest(unittest.TestCase):
    URL = "https://chess.example/play/index.html?room=AB12&x=1#game=e2e4"

    def test_url_helpers(self):
        self.assertEqual(browser.paramFromUrl(self.URL, 'room'), "AB12")
        self.assertEqual(browser.paramFromUrl(self.URL, 'x'), "1")
        self.assertIsNone(browser.paramFromUrl(self.URL, 'none'))
        self.assertEqual(browser.paramFromUrl("https://a.b/?room=", 'room'), "", "present but empty")
        self.assertEqual(browser.paramFromUrl("https://a.b/?name=A%20B", 'name'), "A B")
        self.assertEqual(browser.urlWithoutParam(self.URL, 'room'), "https://chess.example/play/index.html?x=1#game=e2e4")
        self.assertEqual(browser.urlWithoutParam("https://a.b/?room=X", 'room'), "https://a.b/")
        self.assertEqual(browser.hashFromUrl(self.URL), "game=e2e4")
        self.assertEqual(browser.hashFromUrl("https://a.b/"), "")
        self.assertEqual(browser.urlWithoutHash(self.URL), "https://chess.example/play/index.html?room=AB12&x=1")
        self.assertEqual(browser.siteFromUrl(self.URL), "https://chess.example/play/index.html")

    def test_desktop_fallbacks(self):
        self.assertFalse(browser.inBrowser())
        self.assertFalse(browser.pageHidden())
        self.assertIsNone(browser.queryParam('room'))
        self.assertEqual(browser.locationHash(), "")
        browser.removeQueryParam('room')  # nothing to do, and no error
        browser.clearLocationHash()
        self.assertEqual(browser.siteUrl(), browser.SITE_URL)
        self.assertIsNone(browser.takePastedText(), "desktop pastes through clipboardText()")

    def test_desktop_clipboard_tries_pygame_then_tkinter(self):
        calls = []
        saved = browser._scrapCopy, browser._tkCopy, browser._scrapPaste, browser._tkPaste
        try:
            browser._scrapCopy = lambda text: calls.append(('scrap', text)) or False
            browser._tkCopy = lambda text: calls.append(('tk', text)) or True
            self.assertTrue(browser.copyText("1. e4 e5"))
            self.assertEqual(calls, [('scrap', "1. e4 e5"), ('tk', "1. e4 e5")])
            browser._tkCopy = lambda text: False
            self.assertFalse(browser.copyText("x"), "neither worked")
            browser._scrapPaste = lambda: ""
            browser._tkPaste = lambda: "from tk"
            self.assertEqual(browser.clipboardText(), "from tk")
            browser._tkPaste = lambda: ""
            self.assertEqual(browser.clipboardText(), "")
        finally:
            browser._scrapCopy, browser._tkCopy, browser._scrapPaste, browser._tkPaste = saved

    def test_browser_copy_answers_later(self):
        # navigator.clipboard answers after the click: copyText says so (None), and copyResult gives the answer once
        answers = [2, 'failed', '', 1, 0]
        saved = browser.inBrowser, browser._eval
        try:
            browser.inBrowser = lambda: True
            browser._eval = lambda code, default=None: answers.pop(0)
            self.assertIsNone(browser.copyText("link"))
            self.assertIs(browser.copyResult(), False)
            self.assertIsNone(browser.copyResult(), "answered once")
            self.assertIs(browser.copyText("link"), True, "the old way copies at once")
            self.assertIs(browser.copyText("link"), False)
        finally:
            browser.inBrowser, browser._eval = saved
        self.assertIsNone(browser.copyResult(), "desktop copies at once")

    def test_set_title(self):
        import pygame
        browser.setTitle("Your move · Chess Playing AI")
        self.assertEqual(pygame.display.get_caption()[0], "Your move · Chess Playing AI")
        browser.setTitle("Chess Playing AI")


if __name__ == '__main__':
    unittest.main()


class AccountClientTest(unittest.TestCase):
    def client(self, answers):
        """An Account whose requests get answers[action] (a dict, or an AccountError raised); nothing is stored."""
        client = account.Account()
        client._store = lambda token: None
        client.calls = []

        async def post(payload):
            client.calls.append(payload['action'])
            answer = answers[payload['action']]
            if isinstance(answer, Exception):
                raise answer
            return answer
        client._post = post
        return client

    def test_the_access_token_is_refreshed_before_it_runs_out(self):
        fresh = {'token': "t2", 'refresh': "r2", 'expires_in': 3600, 'profile': {'id': "u", 'username': "duy"}}
        client = self.client({'refresh': fresh, 'save_game': {'id': 7}})
        client._signedInWith({'token': "t1", 'refresh': "r1", 'expires_in': 3600, 'profile': fresh['profile']})
        asyncio.run(client._authed('save_game'))
        self.assertEqual(client.calls, ['save_game'], "a token with an hour left is used as it is")
        client.tokenExpires = time.monotonic() - 1  # nearly an hour later
        asyncio.run(client._authed('save_game'))
        self.assertEqual(client.calls, ['save_game', 'refresh', 'save_game'], "refreshed first: no 401 to recover from")
        self.assertEqual(client.token, "t2")
        self.assertGreater(client.tokenExpires, time.monotonic() + 3000)
        # the server unreachable for the refresh: the request still goes out with the token it has
        client = self.client({'refresh': account.AccountError("Can't reach the server", 0), 'save_game': {'id': 8}})
        client._signedInWith({'token': "t1", 'refresh': "r1", 'profile': fresh['profile']})
        client.tokenExpires = 0.0
        self.assertEqual(asyncio.run(client._authed('save_game')), {'id': 8})
        self.assertEqual(client.calls, ['refresh', 'save_game'])

    def test_a_saved_password_stays_saved_when_signing_in_fails(self):
        signedIn = {'token': "t", 'refresh': "r2", 'profile': {'id': "u", 'username': "duy", 'rating': 1200}}
        # the sign-in after the save fails (the service is busy): signed out, to sign in with the new password
        client = self.client({'set_password': {'ok': True}, 'refresh': account.AccountError("Server error 503", 503)})
        client.profile = {'id': "x", 'username': "someone", 'rating': 1500}  # signed in as another player before
        asyncio.run(client.setPassword("access", "newsecret1", "r1"))
        self.assertEqual(client.calls, ['set_password', 'refresh'])
        self.assertFalse(client.signedIn)
        # the stats don't load: still signed in
        client = self.client({'set_password': {'ok': True}, 'refresh': signedIn,
                              'me': account.AccountError("Server error 502", 502)})
        asyncio.run(client.setPassword("access", "newsecret1", "r1"))
        self.assertEqual(client.username, "duy")
        # the save itself fails: the form shows why
        client = self.client({'set_password': account.AccountError("That link has expired", 401)})
        with self.assertRaises(account.AccountError):
            asyncio.run(client.setPassword("access", "newsecret1", "r1"))

    def test_an_answer_that_is_not_a_json_object_is_an_account_error(self):
        original = account._postBlocking
        try:
            for status, text, message in ((500, '["oops"]', "Server error 500"), (502, '<html>Bad gateway</html>',
                                          "Server error 502"), (400, '{"error": 3}', "Server error 400"),
                                          (200, '[1, 2]', "The server sent an unexpected answer"),
                                          (403, '{"error": "No"}', "No")):
                with self.subTest(status=status, text=text):
                    account._postBlocking = lambda body: (status, text)
                    with self.assertRaises(account.AccountError) as caught:
                        asyncio.run(account.Account()._post({'action': 'me'}))
                    self.assertEqual((caught.exception.args[0], caught.exception.status), (message, status))
        finally:
            account._postBlocking = original

# Hints are limited to HINTS_PER_DAY a day. They are counted on this device (browser localStorage, or a file
# in the home folder on desktop) and the count starts over at local midnight.

import os
import time

import browser

HINTS_PER_DAY = 5
STORAGE_KEY = "chess_ai_hints"
STORAGE_FILE = os.path.join(os.path.expanduser("~"), ".chess-playing-ai-hints.json")  # desktop only

_saved = None  # {'day': 'YYYY-MM-DD', 'used': count}, read from storage once


def _today():
    return time.strftime("%Y-%m-%d")


def _usedToday():
    global _saved
    if _saved is None:
        _saved = _load()
    if _saved.get('day') != _today():
        return 0
    try:
        return max(0, int(_saved.get('used', 0)))
    except (TypeError, ValueError):
        return 0


def remaining():
    """Hints left today."""
    return max(0, HINTS_PER_DAY - _usedToday())


def use():
    """Counts one hint shown."""
    global _saved
    _saved = {'day': _today(), 'used': _usedToday() + 1}
    _store(_saved)


def _load():
    return browser.loadJson(STORAGE_KEY, STORAGE_FILE, ('Hints', 'the hint count'))


def _store(saved):
    browser.storeJson(STORAGE_KEY, STORAGE_FILE, saved, ('Hints', 'the hint count'))

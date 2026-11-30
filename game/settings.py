# The player's preferences (board, pieces, theme, switches and sound), kept on this device: browser localStorage,
# or a file in the home folder on desktop.

import os

import browser

STORAGE_KEY = "chess_ai_settings"
STORAGE_FILE = os.path.join(os.path.expanduser("~"), ".chess-playing-ai-settings.json")  # desktop only

_values = None  # read from storage once
# what get() returns for a setting that was never saved
DEFAULTS = {'board': "Green", 'pieces': "Modern", 'uiTheme': 'light', 'coordinates': True, 'moveMarkers': True,
            'lastMove': True, 'animation': 'normal', 'figurines': False, 'sound': True, 'volume': 80,
            'premoves': True, 'seenHelp': False, 'language': 'en'}


def get(name, default=None):
    global _values
    if _values is None:
        _values = _load()
    return _values.get(name, DEFAULTS.get(name) if default is None else default)


def isSet(name):
    """Whether the setting was ever saved (get() gives its default when not)."""
    get(name)
    return name in _values


def put(name, value):
    get(name)  # makes sure the stored values are loaded first, so the others are kept
    _values[name] = value
    _store(_values)


def _load():
    return browser.loadJson(STORAGE_KEY, STORAGE_FILE, ('Settings', 'the settings'))


def _store(values):
    browser.storeJson(STORAGE_KEY, STORAGE_FILE, values, ('Settings', 'the settings'))

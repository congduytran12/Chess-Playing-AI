"""The game's sounds: loaded at import (silently skipped without a sound device) and played through playSound,
which respects the settings and never raises."""
import pygame as p
import settings


# Initialize the mixer
try:
    p.mixer.init()
except p.error as e:  # no sound device: the game plays silently
    print("Main: no sound -", e)
# the game's sounds by name (play them with playSound); a file that can't be loaded is left out
SOUND_FILES = {'move': "move-sound.ogg", 'capture': "capture.ogg", 'promote': "promote.ogg", 'check': "check.ogg",
               'game-start': "game-start.ogg", 'game-end': "game-end.ogg", 'low-time': "low-time.ogg",
               'notify': "notify.ogg"}
SOUNDS = {}
for _name, _file in SOUND_FILES.items():
    try:
        SOUNDS[_name] = p.mixer.Sound("sounds/" + _file)
    except Exception as e:
        print("Main: could not load sound %s -" % _file, e)


# Settings > Sound and Volume: every sound plays at the chosen volume, or not at all
def soundVolume():  # 0 to 1
    try:
        volume = max(0, min(100, int(settings.get('volume')))) if settings.get('sound') else 0
    except (TypeError, ValueError):
        volume = settings.DEFAULTS['volume']
    return volume / 100


def applySoundSettings():
    volume = soundVolume()
    for sound in SOUNDS.values():
        sound.set_volume(volume)


# every sound goes through here: nothing plays while Sound is off, and a sound problem never stops the game
# returns whether it played
def playSound(name):
    try:
        sound = SOUNDS.get(name)
        volume = soundVolume()
        if sound is None or volume <= 0:
            return False
        sound.set_volume(volume)
        sound.play()
        return True
    except Exception as e:
        print("Main: could not play %s -" % name, e)
        return False


# the sound of a move: check matters most, then a promotion, then a capture (move.san ends in + or # for check)
def moveSoundName(move):
    if (move.san or "").endswith(('+', '#')):
        return 'check'
    if move.isPawnPromotion:
        return 'promote'
    if move.isCapture:
        return 'capture'
    return 'move'


LOW_TIME_MS = 10000  # a player's clock below this plays 'low-time' once per game


# the sides whose clock just went low: on this device's players' clocks, each once per game
def lowTimeSides(clocks, humanColors, warned):
    return [color for color in 'wb' if color in humanColors and color not in warned and 0 < clocks[color] < LOW_TIME_MS]

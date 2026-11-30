"""The Settings window (menu > Settings): its tabs, rows and choices, and the saved values they show."""
import pygame as p
import i18n
import settings
import uikit
from sounds import applySoundSettings, playSound
from uikit import (BOARD_COLORS, BOARD_THEMES, BUTTON_LABEL_SIZE, BUTTON_RADIUS, PALETTES, PIECE_SETS, ROW_HEIGHT, UI,
                   applyLanguage, drawShade, drawWindowBox, get_text_surface, setBoardTheme, setUiTheme)
from boardview import loadImages


SETTINGS_BOX = p.Rect(84, 34, 600, 700)
SETTINGS_LABEL_WIDTH = 160  # the labels' column; the choices take the rest
SETTINGS_TABS = [('board', "Board"), ('game', "Game")]
SETTINGS_ROWS = {'board': ['board', 'pieces', 'coordinates', 'moveMarkers', 'lastMove', 'animation'],
                 'game': ['language', 'uiTheme', 'sound', 'volume', 'figurines', 'premoves']}
SETTING_LABELS = {'board': "Board colors", 'pieces': "Pieces", 'coordinates': "Coordinates", 'moveMarkers': "Move hints",
                  'lastMove': "Last move", 'animation': "Animation", 'uiTheme': "Theme", 'sound': "Sound",
                  'volume': "Volume", 'figurines': "Notation", 'premoves': "Premoves", 'language': "Language"}
# the switches: setting -> its choices as (value, label), in the order shown
SETTING_CHOICES = {
    'language': i18n.LANGUAGES,
    'coordinates': [(True, "On"), (False, "Off")],
    'moveMarkers': [(True, "On"), (False, "Off")],
    'lastMove': [(True, "On"), (False, "Off")],
    'animation': [('off', "Off"), ('fast', "Fast"), ('normal', "Normal"), ('slow', "Slow")],
    'uiTheme': [('light', "Light"), ('dark', "Dark")],
    'sound': [(True, "On"), (False, "Off")],
    'figurines': [(False, "Letters"), (True, "Figurines")],
    'premoves': [(True, "On"), (False, "Off")],
}
# shown when the pointer rests on a setting's label
SETTING_TIPS = {'board': "Colors of the board's squares", 'pieces': "The look of the pieces",
                'coordinates': "Letters and numbers along the board's edges",
                'moveMarkers': "Dots and rings where the selected piece can go",
                'lastMove': "Color the squares of the last move", 'animation': "How fast the pieces slide",
                'uiTheme': "Colors of the side panel and the windows",
                'sound': "Sounds of moves, checks and the game's start and end",
                'volume': "How loud the sounds are",
                'figurines': "Moves in the list as letters (Nf3) or small pieces",
                'premoves': "Choose your next move while the opponent is thinking",
                'language': "The language of the game's texts"}
VOLUME_STEP = 10
SEGMENT_LABEL_SIZE = 24
PREVIEW_SIZE = 72  # piece previews in the Settings window
PREVIEW_IMAGES = {}  # (folder, piece) -> image, loaded on first use


# a switch value as it appears in rect names: 'on' / 'off' for True / False
def choiceId(value):
    if isinstance(value, bool):
        return 'on' if value else 'off'
    return str(value)


# the saved value of a setting, or its default when the saved one isn't a valid choice
def settingValue(kind):
    value = settings.get(kind)
    if kind == 'board':
        return value if value in BOARD_THEMES else settings.DEFAULTS['board']
    if kind == 'pieces':
        return value if value in PIECE_SETS else settings.DEFAULTS['pieces']
    if kind == 'language':
        return value if value in dict(i18n.LANGUAGES) else 'en'
    if kind == 'volume':
        try:
            return max(0, min(100, int(value)))
        except (TypeError, ValueError):
            return settings.DEFAULTS['volume']
    if any(value == choice and type(value) is type(choice) for choice, _ in SETTING_CHOICES[kind]):
        return value
    return settings.DEFAULTS[kind]


# rects of the Settings window's parts, by name: 'tab:board', 'board:Green', 'pieces:Modern', 'coordinates:on',
# 'animation:fast', 'uiTheme:dark', 'volume:-' / 'volume:+', 'close', ... and 'label:<setting>' (not clickable)
def settingsLayout(tab='board'):
    box = SETTINGS_BOX
    x, width = box.x + 40, box.width - 80
    controlsX, controlsWidth = x + SETTINGS_LABEL_WIDTH, width - SETTINGS_LABEL_WIDTH
    rects = {'box': box}
    tabWidth = 150
    for i, (name, _) in enumerate(SETTINGS_TABS):
        rects['tab:' + name] = p.Rect(box.centerx - tabWidth - 4 + i * (tabWidth + 8), box.y + 76, tabWidth, ROW_HEIGHT)
    y = box.y + 150
    for row in SETTINGS_ROWS[tab]:
        height = ROW_HEIGHT
        if row == 'board':  # a swatch per board theme, its name below
            height = 88
            gap = (controlsWidth - len(BOARD_THEMES) * height) // (len(BOARD_THEMES) - 1)
            for i, name in enumerate(BOARD_THEMES):
                rects['board:' + name] = p.Rect(controlsX + i * (height + gap), y, height, height)
        elif row == 'pieces':  # two pieces of each style, its name below
            height = PREVIEW_SIZE
            for i, name in enumerate(PIECE_SETS):
                rects['pieces:' + name] = p.Rect(controlsX + i * (2 * PREVIEW_SIZE + 40), y, 2 * PREVIEW_SIZE, height)
        elif row == 'volume':  # - and + with the value between them
            rects['volume:-'] = p.Rect(controlsX, y, 56, height)
            rects['volume:+'] = p.Rect(controlsX + 56 + 90, y, 56, height)
        else:
            choices = SETTING_CHOICES[row]
            segment = min(120, (controlsWidth - 8 * (len(choices) - 1)) // len(choices))
            for i, (value, _) in enumerate(choices):
                rects['%s:%s' % (row, choiceId(value))] = p.Rect(controlsX + i * (segment + 8), y, segment, height)
        rects['label:' + row] = p.Rect(x, y, SETTINGS_LABEL_WIDTH - 10, height)
        y += height + (44 if row in ('board', 'pieces') else 14)  # the swatches and previews have names below
    rects['close'] = p.Rect(x, box.bottom - 24 - ROW_HEIGHT, width, ROW_HEIGHT)
    return rects


def changeVolume(step):
    settings.put('volume', max(0, min(100, settingValue('volume') + step)))
    settings.put('sound', True)  # changing the volume means the player wants to hear it
    applySoundSettings()
    playSound('move')  # how loud it is now


# applies the choice clicked in the Settings window and remembers it
# returns the tab to show next, or None when the window closes
def settingsClick(location, tab='board'):
    for name, rect in settingsLayout(tab).items():
        if name == 'box' or name.startswith('label:') or not rect.collidepoint(location):
            continue
        if name == 'close':
            return None
        kind, choice = name.split(':')
        if kind == 'tab':
            return choice
        if kind == 'volume':
            if settingsEnabled(name):
                changeVolume(VOLUME_STEP if choice == '+' else -VOLUME_STEP)
        elif kind in SETTING_CHOICES:
            value = next(value for value, _ in SETTING_CHOICES[kind] if choiceId(value) == choice)
            settings.put(kind, value)
            if kind == 'language':
                applyLanguage(value)
            elif kind == 'uiTheme':
                setUiTheme(value)
            elif kind == 'sound':
                applySoundSettings()
                if value:
                    playSound('move')
        else:
            settings.put(kind, choice)
            if kind == 'board':
                setBoardTheme(choice)
            else:
                loadImages(choice)
    return tab


# Esc closes the window; Tab and the arrow keys switch tabs
def settingsKey(tab, key):
    if key == p.K_ESCAPE:
        return None
    if key in (p.K_TAB, p.K_LEFT, p.K_RIGHT):
        names = [name for name, _ in SETTINGS_TABS]
        return names[(names.index(tab) + 1) % len(names)]
    return tab


# the volume can't go below 0 or above 100; everything else can always be clicked
def settingsEnabled(name):
    if name == 'volume:-':
        return settingValue('volume') > 0
    if name == 'volume:+':
        return settingValue('volume') < 100
    return True


# what the pointer is over in the Settings window: (id, tooltip or None, clickable), like the game's pointer targets
def settingsPointer(tab, pos):
    for name, rect in settingsLayout(tab).items():
        if name == 'box' or not rect.collidepoint(pos):
            continue
        if name.startswith('label:'):
            return 'settings:' + name, SETTING_TIPS.get(name[len('label:'):]), False
        return 'settings:' + name, None, settingsEnabled(name)
    return None, None, False


def previewImage(folder, piece):
    if (folder, piece) not in PREVIEW_IMAGES:
        PREVIEW_IMAGES[(folder, piece)] = p.transform.smoothscale(
            p.image.load(folder + "/" + piece + ".png"), (PREVIEW_SIZE, PREVIEW_SIZE))
    return PREVIEW_IMAGES[(folder, piece)]


# one choice of a switch (or a tab): the chosen one in the accent color, the others quiet
def drawSegment(screen, rect, text, selected, mouse_pos=(-1, -1), size=SEGMENT_LABEL_SIZE):
    uikit.drawButton(screen, rect, text, True, mouse_pos, color=UI['accent'] if selected else UI['segment'], size=size,
               textColor=UI['accentText'] if selected else UI['segmentText'])


def drawSettingsWindow(screen, mouse_pos, tab='board'):
    drawShade(screen)
    rects = settingsLayout(tab)
    box = rects['box']
    drawWindowBox(screen, box)
    titleObj = get_text_surface("Settings", 32, UI['text'])
    screen.blit(titleObj, (box.centerx - titleObj.get_width() / 2, box.y + 22))
    for name, label in SETTINGS_TABS:
        drawSegment(screen, rects['tab:' + name], label, name == tab, mouse_pos, BUTTON_LABEL_SIZE)
    lineY = rects['tab:board'].bottom + 16
    p.draw.line(screen, p.Color(UI['fieldBorder']), (box.x + 24, lineY), (box.right - 25, lineY))

    for row in SETTINGS_ROWS[tab]:
        label = rects['label:' + row]
        labelObj = get_text_surface(SETTING_LABELS[row], 20, UI['text'])
        top = label.y + 10 if row in ('board', 'pieces') else label.centery - labelObj.get_height() / 2
        screen.blit(labelObj, (label.x, top))
        current = settingValue(row)
        if row == 'volume':
            for name in ('volume:-', 'volume:+'):
                rect = rects[name]
                enabled = settingsEnabled(name)
                uikit.drawButton(screen, rect, "", enabled, mouse_pos)
                color = p.Color(UI['buttonText'] if enabled else UI['buttonTextDisabled'])
                p.draw.rect(screen, color, p.Rect(rect.centerx - 9, rect.centery - 1, 18, 4))  # the minus
                if name == 'volume:+':
                    p.draw.rect(screen, color, p.Rect(rect.centerx - 2, rect.centery - 8, 4, 18))
            between = p.Rect(rects['volume:-'].right, rects['volume:-'].y, 90, ROW_HEIGHT)
            soundOn = settingValue('sound')
            valueObj = get_text_surface("%d%%" % current if soundOn else "Muted", 20,
                                        UI['text'] if soundOn else UI['textDim'], soundOn)
            screen.blit(valueObj, (between.centerx - valueObj.get_width() / 2, between.centery - valueObj.get_height() / 2))
        elif row == 'uiTheme':  # a sample of each theme's panel: its background, edge and text
            for value, text in SETTING_CHOICES[row]:
                rect = rects['uiTheme:' + value]
                palette = PALETTES[value]
                p.draw.rect(screen, p.Color(palette['panel']), rect, border_radius=BUTTON_RADIUS)
                p.draw.rect(screen, p.Color(palette['stripLine']), rect, 1, border_radius=BUTTON_RADIUS)
                nameObj = get_text_surface(text, SEGMENT_LABEL_SIZE, palette['text'], sans=True)
                screen.blit(nameObj, (rect.centerx - nameObj.get_width() / 2, rect.centery - nameObj.get_height() / 2 + 1))
                if current == value:
                    p.draw.rect(screen, p.Color(UI['accent']), rect.inflate(10, 10), 4, border_radius=BUTTON_RADIUS + 4)
                elif rect.collidepoint(mouse_pos):
                    p.draw.rect(screen, p.Color(UI['hoverOutline']), rect.inflate(10, 10), 2,
                                border_radius=BUTTON_RADIUS + 4)
        elif row in ('board', 'pieces'):
            for choice in (BOARD_THEMES if row == 'board' else PIECE_SETS):
                rect = rects[row + ':' + choice]
                if row == 'board':  # a 2x2 corner of the board in these colors
                    half = rect.width // 2
                    for r in range(2):
                        for c in range(2):
                            p.draw.rect(screen, BOARD_THEMES[choice][(r + c) % 2],
                                        (rect.x + c * half, rect.y + r * half, half, half))
                else:  # a white king and a black knight of this style, on the chosen board colors
                    for i, piece in enumerate(('wK', 'bN')):
                        square = p.Rect(rect.x + i * PREVIEW_SIZE, rect.y, PREVIEW_SIZE, PREVIEW_SIZE)
                        p.draw.rect(screen, BOARD_COLORS[i], square)
                        screen.blit(previewImage(PIECE_SETS[choice], piece), square.topleft)
                if current == choice:
                    p.draw.rect(screen, p.Color(UI['accent']), rect.inflate(10, 10), 4)
                elif rect.collidepoint(mouse_pos):
                    p.draw.rect(screen, p.Color(UI['hoverOutline']), rect.inflate(10, 10), 2)
                nameObj = get_text_surface(choice, 18, UI['text'] if current == choice else UI['textDim'],
                                           current == choice)
                screen.blit(nameObj, (rect.centerx - nameObj.get_width() / 2, rect.bottom + 9))
        else:
            for value, text in SETTING_CHOICES[row]:
                drawSegment(screen, rects['%s:%s' % (row, choiceId(value))], text, current == value, mouse_pos)

    uikit.drawButton(screen, rects['close'], "Close", True, mouse_pos)

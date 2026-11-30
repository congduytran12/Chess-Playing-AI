"""The account window: sign-in and registration forms, profile, saved games and leaderboard, and the account
links in the page address."""
import pygame as p
import base64
import i18n
import json
import re
import string
from urllib.parse import parse_qsl
import uikit
from config import LEVEL_OPTIONS
from uikit import (BOARD_HEIGHT, BOARD_WIDTH, ROW_GAP, ROW_HEIGHT, UI, drawScrollbar, drawShade, drawWindowBox,
                   get_font, get_text_surface, passwordToggleRect, scrollbarRects, wrapText)
from sidepanel import SCROLLBAR_WIDTH


MIN_PASSWORD_LENGTH = 8  # as the account server (api/account.py) requires
EMAIL_PATTERN = re.compile(r'^[^@\s]+@[^@\s]+\.[^@\s]+$')
USERNAME_CHARACTERS = string.ascii_letters + string.digits + "_"


def validEmail(text):
    return bool(EMAIL_PATTERN.match(text.strip()))


# the name=value pairs after the # of the page's address
def hashValues(hashText):
    return dict(parse_qsl(str(hashText or "").lstrip('#'), keep_blank_values=True))


# what a password reset link put after the # of the page's address: {'token', 'refresh'} for choosing a new
# password (and 'email', the account it is for, when the token names it), {'error'} for a link that expired or
# was used, None for anything else. Anyone can make such an address, so its error text is never shown
def resetLinkFromHash(hashText):
    values = hashValues(hashText)
    if values.get('type') == 'recovery' and values.get('access_token'):
        link = {'token': values['access_token'], 'refresh': values.get('refresh_token') or None}
        email = tokenEmail(values['access_token'])
        if email:
            link['email'] = email
        return link
    if values.get('error_code') or values.get('error_description'):
        if values.get('error_code') == 'otp_expired':
            return {'error': "That email link has expired or was already used. Ask for a new one"}
        return {'error': "That email link didn't work. Ask for a new one"}
    return None


# whether the # of the page's address carries a sign-in (an email link's tokens: reset, confirmation, ...)
def hashHasSignIn(hashText):
    values = hashValues(hashText)
    return bool(values.get('access_token') or values.get('refresh_token'))


# the email an access token (a JWT) was given for, or None; only read to show it, never trusted for anything
def tokenEmail(token):
    try:
        payload = str(token).split('.')[1]
        email = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4))).get('email')
    except Exception:
        return None
    return email if isinstance(email, str) and 0 < len(email) <= 254 and email.isprintable() else None


ACCOUNT_BOX = p.Rect(124, 84, 520, 600)  # the How to play window's box (the account window's own is accountLayout's)
ACCOUNT_WIDTH = 520
ACCOUNT_ROW_HEIGHT = 30  # a row of the saved games or the leaderboard
ACCOUNT_LIST_ROWS = {'games': 12, 'leaderboard': 10}  # rows in view; the saved games scroll (the server sends 50)
ACCOUNT_LIST_WHEEL = 2  # rows per wheel notch
ACCOUNT_STAT_ROW = 34  # a mode's row of results in the profile
ACCOUNT_FORMS = ('signin', 'register', 'forgot', 'newPassword')
ACCOUNT_TITLES = {'signin': "Sign in", 'register': "Create an account", 'games': "My games",
                  'leaderboard': "Leaderboard", 'forgot': "Reset your password", 'newPassword': "Choose a new password"}
# a line or two under the title of a form that needs saying what it does
ACCOUNT_INTROS = {'forgot': "Enter your account's email, and we'll send you a link to choose a new password.",
                  'newPassword': "Type a new password for your account. You'll stay signed in on this device."}
# the newPassword view names the account the reset link is for, so nobody sets a password on another's unawares
NEW_PASSWORD_FOR = "Type a new password for %s."
NEW_PASSWORD_STAY = "You'll stay signed in on this device."
ACCOUNT_INTRO_HEIGHT = 52
ACCOUNT_SUBMITS = {'signin': "Sign in", 'register': "Create account", 'forgot': "Send reset link",
                   'newPassword': "Save password"}
ACCOUNT_SWITCHES = {'signin': "No account yet? Create one", 'register': "Already registered? Sign in",
                    'forgot': "Back to sign in", 'newPassword': "Ask for a new link"}
ACCOUNT_BUTTONS = {'close': "Close", 'back': "Back", 'games': "My games", 'leaderboard': "Leaderboard",
                   'signOut': "Sign out"}
ACCOUNT_AREAS = ('box', 'list')  # layout rects that aren't controls
RESET_LINK_SENT = "If that email has an account, a reset link is on its way. Check your inbox."


def accountFieldNames(view):
    return {'register': ['username', 'email', 'password'], 'signin': ['login', 'password'], 'forgot': ['email'],
            'newPassword': ['password']}.get(view, [])


# the profile's rows of results: each computer level played, then online
def profileStatKeys(stats):
    levels = sorted((key for key in stats if key.startswith('ai') and key[2:].isdigit()), key=lambda key: int(key[2:]))
    return levels + (['online'] if 'online' in stats else [])


# the count accountLayout needs: the profile's rows of results, or the list's rows
def accountRowCount(view, account, rows):
    return len(profileStatKeys(account.stats or {})) if view == 'profile' else len(rows)


# rects of the account window's parts, by name. count: rows of the list (saved games, leaderboard) or of the
# profile's results; scroll: the first saved game shown. 'list' is the list's area (rows are 'row:<index>')
def accountLayout(view, count=0, scroll=0):
    x, width = 40, ACCOUNT_WIDTH - 80
    rects = {}
    y = 80 + (ACCOUNT_INTRO_HEIGHT if view in ACCOUNT_INTROS else 0)
    if view in ACCOUNT_FORMS:
        for name in accountFieldNames(view):
            rects['field:' + name] = p.Rect(x, y + 24, width, 40)
            if name == 'password':
                rects['toggle:password'] = passwordToggleRect(rects['field:' + name])
            y += 78
        y += 40  # room for the error message
        rects['submit'] = p.Rect(x, y, width, ROW_HEIGHT)
        y += ROW_HEIGHT + ROW_GAP
        if view in ACCOUNT_SWITCHES:
            rects['switch'] = p.Rect(x, y, width, ROW_HEIGHT)
            y += ROW_HEIGHT + ROW_GAP
        if view == 'signin':
            rects['forgot'] = p.Rect(x + width // 2 - 90, y, 180, 28)
            y += 28 + ROW_GAP
        bottom = [['close']]
    elif view == 'profile':
        y += 36 + 28 + 16  # the rating, the rated games and a gap
        y += 34 + max(count, 1) * ACCOUNT_STAT_ROW  # results: a heading with the legend, then a row per mode
        y += 40  # the message
        bottom = [['games', 'leaderboard'], ['signOut', 'close']]
    else:
        rows = ACCOUNT_LIST_ROWS.get(view, 10)
        rects['list'] = p.Rect(x, y, width, rows * ACCOUNT_ROW_HEIGHT)
        y += rects['list'].height + 40  # and the message under it
        bottom = [['back', 'close']]
    for row in bottom:
        rowWidth = (width - 10 * (len(row) - 1)) // len(row)
        for i, name in enumerate(row):
            rects[name] = p.Rect(x + i * (rowWidth + 10), y, rowWidth, ROW_HEIGHT)
        y += ROW_HEIGHT + ROW_GAP
    height = y - ROW_GAP + 24
    box = p.Rect((BOARD_WIDTH - ACCOUNT_WIDTH) // 2, (BOARD_HEIGHT - height) // 2, ACCOUNT_WIDTH, height)
    rects = {name: rect.move(box.topleft) for name, rect in rects.items()}
    rects['box'] = box
    if 'list' in rects:
        for rect, index in accountListCells(rects['list'], count, scroll):
            rects['row:%d' % index] = rect
    return rects


# the saved games or leaderboard in view, like moveListLayout: {'scroll' (clamped first row), 'first', 'visible',
# 'rows', 'area', 'cells' [(rect, index)], 'track', 'thumb'}
def accountListLayout(view, count, scroll=0):
    area = accountLayout(view, count)['list']
    visible = area.height // ACCOUNT_ROW_HEIGHT
    first = min(max(scroll, 0), max(0, count - visible))
    track, thumb = scrollbarRects(area.right - SCROLLBAR_WIDTH, area.y, area.height - 2, count, visible, first)
    return {'scroll': first, 'first': first, 'visible': visible, 'rows': count, 'area': area,
            'cells': accountListCells(area, count, first), 'track': track, 'thumb': thumb}


def accountListCells(area, count, scroll):
    visible = area.height // ACCOUNT_ROW_HEIGHT
    first = min(max(scroll, 0), max(0, count - visible))
    width = area.width - (SCROLLBAR_WIDTH + 10 if count > visible else 0)  # the scrollbar's room
    return [(p.Rect(area.x, area.y + (i - first) * ACCOUNT_ROW_HEIGHT, width, ACCOUNT_ROW_HEIGHT - 2), i)
            for i in range(first, min(count, first + visible))]


# a stacked bar of won / drawn / lost games in rect (an empty track with no games)
def drawRecordBar(screen, rect, record):
    p.draw.rect(screen, p.Color(UI['scrollTrack']), rect, border_radius=4)
    parts = [(record.get(key, 0), UI[color]) for key, color in
             (('won', 'recordWon'), ('drawn', 'recordDrawn'), ('lost', 'recordLost'))]
    parts = [(count, color) for count, color in parts if count > 0]
    total = sum(count for count, _ in parts)
    x = rect.x
    for i, (count, color) in enumerate(parts):
        right = rect.right if i == len(parts) - 1 else rect.x + round(rect.width * (sum(c for c, _ in parts[:i + 1])) / total)
        if right <= x:
            continue
        p.draw.rect(screen, p.Color(color), p.Rect(x, rect.y, right - x, rect.height),
                    border_top_left_radius=4 if i == 0 else 0, border_bottom_left_radius=4 if i == 0 else 0,
                    border_top_right_radius=4 if i == len(parts) - 1 else 0,
                    border_bottom_right_radius=4 if i == len(parts) - 1 else 0)
        x = right


# a mode's results in chess style: +won =drawn -lost
def formatScore(record):
    return "+%d =%d -%d" % (record.get('won', 0), record.get('drawn', 0), record.get('lost', 0))


def drawProfile(screen, box, account):
    x, width = box.x + 40, box.width - 80
    profile = account.profile or {}
    y = box.y + 80
    if not profile:
        return
    rated = profile.get('rated_games', 0)
    ratingObj = get_text_surface("Rating %d" % profile.get('rating', 0), 30, UI['text'], True)
    screen.blit(ratingObj, (x, y))
    if account.isPremium:  # and until when, on the rating's line at the right
        until = account.premiumUntil
        premiumObj = uikit.get_fitting_text("Premium until %s" % until if until else "Premium",
                                      width - ratingObj.get_width() - 16, 18, UI['accent'], True)
        screen.blit(premiumObj, (x + width - premiumObj.get_width(),
                                 y + ratingObj.get_height() - premiumObj.get_height()))
    y += 36
    # the Online row below counts every online game saved; only those both players reported the same way are rated,
    # so when fewer are rated the note says of how many
    online = (account.stats or {}).get('online') or {}
    played = sum(online.get(key, 0) for key in ('won', 'drawn', 'lost'))
    if rated and played > rated:
        note = "%d of %d online games rated" % (rated, played)
    else:
        note = countGames(rated) + " rated online" if rated else "Play online games while signed in to get rated"
    screen.blit(uikit.get_fitting_text(note, width, 18, UI['textDim'], False), (x, y))
    y += 28 + 16
    stats = account.stats or {}
    screen.blit(get_text_surface("Your results", 20, UI['text'], True), (x, y))
    # the legend, right-aligned on the heading's line
    legendX = x + width
    for label, color in (("Lost", 'recordLost'), ("Drawn", 'recordDrawn'), ("Won", 'recordWon')):
        textObj = get_text_surface(label, 16, UI['textDim'], False)
        legendX -= textObj.get_width()
        screen.blit(textObj, (legendX, y + 4))
        legendX -= 16
        p.draw.rect(screen, p.Color(UI[color]), p.Rect(legendX, y + 7, 11, 11), border_radius=2)
        legendX -= 12
    y += 34
    keys = profileStatKeys(stats)
    if not keys:
        screen.blit(uikit.get_fitting_text("Games you finish while signed in are counted here", width, 18, UI['textDim'],
                                     False), (x, y + 6))
    for key in keys:
        if key == 'online':
            name = "Online"
        else:
            level = int(key[2:])
            name = "vs " + (LEVEL_OPTIONS[level] if level < len(LEVEL_OPTIONS) else "level %d" % level)
        record = stats[key]
        rowMiddle = y + ACCOUNT_STAT_ROW // 2
        nameObj = uikit.get_fitting_text(name, 128, 18, UI['text'], False)
        screen.blit(nameObj, (x, rowMiddle - nameObj.get_height() / 2))
        scoreObj = uikit.get_fitting_text(formatScore(record), 104, 18, UI['textDim'], False)
        screen.blit(scoreObj, (x + width - scoreObj.get_width(), rowMiddle - scoreObj.get_height() / 2))
        drawRecordBar(screen, p.Rect(x + 136, rowMiddle - 7, width - 136 - 112, 14), record)
        y += ACCOUNT_STAT_ROW


def drawAccountWindow(screen, view, fields, focus, message, busy, account, rows, mouse_pos, tone='error', scroll=0,
                      showPassword=False, thumbHeld=False, resetEmail=None):
    drawShade(screen)
    rects = accountLayout(view, accountRowCount(view, account, rows), scroll)
    box = rects['box']
    drawWindowBox(screen, box)
    x, width = box.x + 40, box.width - 80
    title = ACCOUNT_TITLES.get(view) or account.username or "Account"
    titleObj = uikit.get_fitting_text(title, width, 32, UI['text'])
    screen.blit(titleObj, (box.centerx - titleObj.get_width() / 2, box.y + 26))
    if view in ACCOUNT_INTROS:
        y = box.y + 76
        text = ACCOUNT_INTROS[view]
        if view == 'newPassword' and resetEmail:  # resetEmail: the account the reset link is for
            text = NEW_PASSWORD_FOR % resetEmail + " " + NEW_PASSWORD_STAY
        font = get_font(18, False)
        lines = wrapText(text, font, width)
        if len(lines) > 2:  # a long email: on a line of its own, shortened in the middle as much as it must be
            shown, keep = resetEmail, len(resetEmail)
            while font.size(NEW_PASSWORD_FOR % shown)[0] > width and keep > 2:
                keep -= 1
                shown = resetEmail[:(keep + 1) // 2] + "..." + resetEmail[len(resetEmail) - keep // 2:]
            lines = [NEW_PASSWORD_FOR % shown, NEW_PASSWORD_STAY]
        for line in lines:
            screen.blit(get_text_surface(line, 18, UI['textBody'], False), (x, y))
            y += 22

    buttons = {}
    if view in ACCOUNT_FORMS:
        labels = {'username': "Username (3-20 letters, digits or _)", 'email': "Email", 'login': "Email or username",
                  'password': {'register': "Password (at least 8 characters)",
                               'newPassword': "New password (at least 8 characters)"}.get(view, "Password")}
        for name in accountFieldNames(view):
            rect = rects['field:' + name]
            screen.blit(get_text_surface(labels[name], 17, UI['textDim'], False), (rect.x, rect.y - 22))
            uikit.drawTextField(screen, rect, fields[name], focus == name and not busy, mouse_pos, showPassword)
        messageY = rects['submit'].y - 32
        buttons = {'submit': ACCOUNT_SUBMITS[view], 'switch': ACCOUNT_SWITCHES.get(view, "")}
        if 'forgot' in rects:  # a link rather than a button: it's the way out of a sign-in that doesn't work
            rect = rects['forgot']
            hovered = rect.collidepoint(mouse_pos) and not busy
            linkObj = get_text_surface("Forgot password?", 22, UI['textDim'] if busy else UI['accent'], sans=True)
            linkPos = (rect.centerx - linkObj.get_width() / 2, rect.centery - linkObj.get_height() / 2)
            screen.blit(linkObj, linkPos)
            if hovered:
                y = linkPos[1] + linkObj.get_height()
                p.draw.line(screen, p.Color(UI['accent']), (linkPos[0], y), (linkPos[0] + linkObj.get_width(), y), 1)
    elif view == 'profile':
        drawProfile(screen, box, account)
        messageY = rects['games'].y - 34
    else:
        listLayout = accountListLayout(view, len(rows), scroll)
        for rect, i in listLayout['cells']:
            row = rows[i]
            if view == 'games':
                if rect.collidepoint(mouse_pos) and not busy:
                    p.draw.rect(screen, p.Color(UI['logHighlight']), rect, border_radius=4)
                # a text built from parts is translated part by part (the date and the names are not texts)
                left = "%s   %s" % (str(row.get('played_at', ''))[:10], i18n.tr(gameRowResult(row)))
                right = row.get('opponent') or "Local game"
            else:
                if getattr(account, 'signedIn', False) and row.get('username') == account.username:  # your place
                    p.draw.rect(screen, p.Color(UI['logHighlight']), rect, border_radius=4)
                left = "%d. %s" % (i + 1, row['username'])
                right = "%d  (%s)" % (row["rating"], i18n.tr(countGames(row["rated_games"])))
            screen.blit(uikit.get_fitting_text(left, rect.width // 2, 18, UI['text'], False), (rect.x + 6, rect.y + 3))
            rightObj = uikit.get_fitting_text(right, rect.width // 2 - 10, 18, UI['textDim'], False)
            screen.blit(rightObj, (rect.right - 6 - rightObj.get_width(), rect.y + 3))
        drawScrollbar(screen, listLayout, thumbHeld)
        if not rows and not busy:
            empty = "No saved games yet" if view == 'games' else "Nobody is rated yet"
            screen.blit(get_text_surface(empty, 20, UI['textDim'], False), (x, listLayout['area'].y + 6))
        messageY = rects['back'].y - 34

    if message:
        color = UI['textDim'] if busy else UI['success'] if tone == 'success' else UI['error']
        lines = wrapText(message, get_font(17, True), width) if view in ACCOUNT_FORMS else [message]
        if len(lines) > 1:  # a form has room for two lines above its button
            lines, messageY = lines[:2], messageY - 12
        for line in lines:
            screen.blit(uikit.get_fitting_text(line, width, 17 if view in ACCOUNT_FORMS else 18, color, True), (x, messageY))
            messageY += 20
    buttons.update(ACCOUNT_BUTTONS)
    for name, rect in rects.items():
        if name in buttons:
            uikit.drawButton(screen, rect, buttons[name], not busy or name == 'close', mouse_pos)


def countGames(count):
    return "%d game%s" % (count, "" if count == 1 else "s")


# a saved game's result from the player's side
def gameRowResult(row):
    result, color = row.get('result'), row.get('color')
    if result == '1/2-1/2':
        return "Draw"
    if result not in ('1-0', '0-1'):
        return "Unfinished"
    if color not in ('w', 'b'):
        return "White won" if result == '1-0' else "Black won"
    return "Won" if (result == '1-0') == (color == 'w') else "Lost"

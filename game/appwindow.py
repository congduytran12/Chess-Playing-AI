"""The desktop window: its size on the screen, scaling the canvas into it, and the pointer inside it."""
import pygame as p
import ctypes
import math
import os
import sys
from uikit import BOARD_HEIGHT, BOARD_WIDTH, MOVE_LOG_PANEL_WIDTH


WINDOW_SIZE = (BOARD_WIDTH + MOVE_LOG_PANEL_WIDTH, BOARD_HEIGHT)
WINDOW_MIN_SCALE = 0.5  # the window can be made this small (of WINDOW_SIZE), and never starts smaller
FRAME_GUESS = (16, 90)  # off Windows: room left for the window's frame and title bar and the desktop's bars


# the window's starting size (inside its frame) for a usable desktop area and the frame's extra width and height:
# the largest whole scale that fits, as pygame's SCALED picks (crisp), or when even 1x doesn't fit, as large as fits
def startingWindowSize(size, usable, frame):
    fit = min((usable[0] - frame[0]) / size[0], (usable[1] - frame[1]) / size[1])
    scale = max(1, math.floor(fit)) if fit >= 1 else max(WINDOW_MIN_SCALE, fit)
    return (round(size[0] * scale), round(size[1] * scale))


# the desktop's usable area (without the taskbar), the frame's extra (width, height) and where the window's
# inside sits in its frame (x, y), or None for that offset when unknown; None when nothing is known
def desktopArea():
    if sys.platform == 'win32':
        try:
            user32 = ctypes.windll.user32
            work = (ctypes.c_long * 4)()
            if user32.SystemParametersInfoW(0x30, 0, work, 0):  # SPI_GETWORKAREA, in pixels (the process is DPI aware)
                side = user32.GetSystemMetrics(32) + user32.GetSystemMetrics(92)  # SM_CXSIZEFRAME + SM_CXPADDEDBORDER
                caption = user32.GetSystemMetrics(4)  # SM_CYCAPTION
                return (p.Rect(work[0], work[1], work[2] - work[0], work[3] - work[1]), (2 * side, caption + 2 * side),
                        (side, side + caption))
        except Exception as e:
            print("Main: could not read the desktop's work area -", e)
    try:
        width, height = p.display.get_desktop_sizes()[0]
        return p.Rect(0, 0, width, height), FRAME_GUESS, None
    except Exception:
        return None


# the SDL2.dll pygame loaded (so it is the same SDL, with the same windows and mouse), or None (off Windows)
SDL_LIBRARY = []


def sdlLibrary():
    if not SDL_LIBRARY:
        sdl = None
        try:
            path = os.path.join(os.path.dirname(p.__file__), 'SDL2.dll')
            if os.path.exists(path):
                sdl = ctypes.CDLL(path)
        except Exception as e:
            print("Main: could not load SDL2.dll -", e)
        SDL_LIBRARY.append(sdl)
    return SDL_LIBRARY[0]


# pygame makes a SCALED window no smaller than the game; SDL itself allows it (through the SDL2.dll pygame loaded,
# so it is the same SDL). Returns whether it worked
def setWindowMinimumSize(window, size):
    try:
        sdl = sdlLibrary()
        if sdl is None:
            return False
        sdl.SDL_GetWindowFromID.restype = ctypes.c_void_p
        sdl.SDL_GetWindowFromID.argtypes = [ctypes.c_uint32]
        sdl.SDL_SetWindowMinimumSize.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
        handle = sdl.SDL_GetWindowFromID(window.id)
        if not handle:
            return False
        sdl.SDL_SetWindowMinimumSize(handle, int(size[0]), int(size[1]))
        return True
    except Exception as e:
        print("Main: could not set the window's minimum size -", e)
        return False


# the desktop window's pygame Window, kept for as long as the display exists: pygame gives SDL only a borrowed
# pointer to it, and puts that pointer in every window event (freed, the first event crashes the game)
DESKTOP_WINDOW = []


# where the scaled game sits in a window of window size (centered, as large as fits: the rest is black bars)
def pictureRect(window, size):
    scale = min(window[0] / size[0], window[1] / size[1])
    width, height = round(size[0] * scale), round(size[1] * scale)
    return p.Rect((window[0] - width) // 2, (window[1] - height) // 2, width, height)


# the pointer in game pixels, or (-1, -1) in the black bars of a scaled desktop window that isn't the game's shape:
# pygame pulls a point there onto the picture's edge (the board's a-file, or the panel's edge)
def pointerPos():
    pos = p.mouse.get_pos()
    sdl = sdlLibrary() if DESKTOP_WINDOW else None
    if sdl is None:
        return pos
    try:
        x, y = ctypes.c_int(), ctypes.c_int()
        sdl.SDL_GetMouseState(ctypes.byref(x), ctypes.byref(y))  # in the window's own pixels, not clamped
        if not pictureRect(p.display.get_window_size(), p.display.get_surface().get_size()).collidepoint(x.value,
                                                                                                         y.value):
            return (-1, -1)
    except Exception:
        pass
    return pos


# the game's window: in the browser (the page scales the canvas) and under the headless tests' dummy driver as
# before; on desktop resizable and scaled, starting at a size that fits the screen with its frame
def openWindow(size=WINDOW_SIZE):
    if sys.platform == 'emscripten' or p.display.get_driver() == 'dummy':
        return p.display.set_mode(size)
    try:
        from pygame._sdl2.video import Window, WINDOWPOS_CENTERED
    except Exception:  # can't resize it afterwards: pygame's own SCALED size (whole multiples that fit the desktop)
        Window = None
    area = desktopArea() if Window else None
    target = startingWindowSize(size, area[0].size, area[1]) if area else size
    if Window:
        # pygame reads this hint by its macro's name: any scale, not only whole multiples, so the window can be
        # smaller than the game; the real hint smooths a scale that isn't whole and keeps whole ones crisp
        os.environ['SDL_HINT_RENDER_SCALE_QUALITY'] = '1'
        # (SDL reads it once, here: a window that starts at 1x and is maximized later is smoothed too)
        os.environ['SDL_RENDER_SCALE_QUALITY'] = ('nearest' if target[0] % size[0] == 0 and target[0] >= 2 * size[0]
                                                  else 'linear')
    try:
        # hidden until it has its size: with the hint, pygame first makes it as large as the desktop
        screen = p.display.set_mode(size, p.SCALED | p.RESIZABLE | (p.HIDDEN if Window else 0))
    except p.error as e:
        print("Main: no scaled window -", e)
        return p.display.set_mode(size)
    if not Window:
        return screen
    window = None
    try:
        window = Window.from_display_module()
        DESKTOP_WINDOW[:] = [window]
        setWindowMinimumSize(window, (round(size[0] * WINDOW_MIN_SCALE), round(size[1] * WINDOW_MIN_SCALE)))
        window.size = target
        if area and area[2]:  # centered in the work area, frame included
            usable, frame, inside = area
            window.position = (usable.x + (usable.width - target[0] - frame[0]) // 2 + inside[0],
                               usable.y + max(0, (usable.height - target[1] - frame[1]) // 2) + inside[1])
        else:
            window.position = WINDOWPOS_CENTERED
    except Exception as e:
        print("Main: could not size the window -", e)
    finally:
        try:
            window = window or Window.from_display_module()
            DESKTOP_WINDOW[:] = [window]
            window.show()
        except Exception as e:
            print("Main: could not show the window -", e)
    return screen


# browser: the page fits the canvas to the window using the canvas's aspect ratio, and may have done so while the
# canvas was still its 1x1 placeholder (stretching the game into a square), or before the layout changed its shape
def refitCanvas():
    if sys.platform == 'emscripten':
        try:
            import platform
            platform.window.window_resize()
        except Exception as e:
            print("Main: could not refit canvas:", e)

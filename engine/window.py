"""Dawn's window without Windows' own title bar: the page draws the name and the three buttons, as in Dusk.

Windows still thinks there is a title bar, so snapping, resizing, maximising, the shadow and the round corners all work.
It only gives the bar's room to the page, except for a thin strip in the page's colour where the top edge can be dragged.
"""
import ctypes
from ctypes import wintypes

BACK, TEXT = 0x161517, 0xF1F2F6
STRIP = 6  # style.css leaves this much less room above the page
ROOM_FOR_PAGE = 0x0083  # WM_NCCALCSIZE
GONE = 0x0082  # WM_NCDESTROY
MOVING, MOVED = 0x0046, 0x0047  # WM_WINDOWPOSCHANGING, WM_WINDOWPOSCHANGED
KEEP_SIZE_AND_PLACE = 0x0001 | 0x0002
FRAME_CHANGED = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020  # same size, place, order and focus; only work out the frame again

_user32, _comctl32 = ctypes.WinDLL("user32"), ctypes.WinDLL("comctl32")
_LRESULT, _PTR = ctypes.c_ssize_t, ctypes.c_size_t
_Handler = ctypes.WINFUNCTYPE(_LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, _PTR, _PTR)
_comctl32.SetWindowSubclass.argtypes = (wintypes.HWND, _Handler, _PTR, _PTR)
_comctl32.RemoveWindowSubclass.argtypes = (wintypes.HWND, _Handler, _PTR)
_comctl32.DefSubclassProc.argtypes, _comctl32.DefSubclassProc.restype = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM), _LRESULT
_user32.SetWindowPos.argtypes = (wintypes.HWND, wintypes.HWND, *[ctypes.c_int] * 4, wintypes.UINT)
_user32.IsZoomed.argtypes = _user32.GetDpiForWindow.argtypes = (wintypes.HWND,)
_dwm = ctypes.windll.dwmapi


class _Position(ctypes.Structure):
    _fields_ = [("handle", wintypes.HWND), ("after", wintypes.HWND), *((n, ctypes.c_int) for n in ("x", "y", "width", "height")), ("flags", wintypes.UINT)]


_settling = False


@_Handler
def _handle(handle, message, wide, long, _id, _data):
    global _settling
    if message == MOVED and not _settling:
        # When Windows has restored the window, WinForms makes it taller here, by the title bar it thinks is there.
        _settling = True
        try:
            return _comctl32.DefSubclassProc(handle, message, wide, long)
        finally:
            _settling = False
    if message == MOVING and _settling:
        ctypes.cast(long, ctypes.POINTER(_Position))[0].flags |= KEEP_SIZE_AND_PLACE
    if message == ROOM_FOR_PAGE and wide:
        room = ctypes.cast(long, ctypes.POINTER(wintypes.RECT))[0]
        top = room.top
        answer = _comctl32.DefSubclassProc(handle, message, wide, long)
        if _user32.IsZoomed(handle):  # a maximised window reaches over the screen's edge by its frame
            dpi = _user32.GetDpiForWindow(handle)
            room.top = top + _user32.GetSystemMetricsForDpi(33, dpi) + _user32.GetSystemMetricsForDpi(92, dpi)
        else:
            room.top = top + round(STRIP * _user32.GetDpiForWindow(handle) / 96)
        return answer
    if message == GONE:
        _comctl32.RemoveWindowSubclass(handle, _handle, 1)
    return _comctl32.DefSubclassProc(handle, message, wide, long)


def frame(window) -> None:
    handle = window.native.Handle.ToInt64()
    bgr = lambda rgb: (rgb & 0xFF) << 16 | rgb & 0xFF00 | rgb >> 16
    for attribute, value in ((20, 1), (35, bgr(BACK)), (36, bgr(TEXT))):  # dark, the bar's colour, and its text
        _dwm.DwmSetWindowAttribute(ctypes.c_void_p(handle), attribute, ctypes.byref(ctypes.c_int(value)), 4)
    ctypes.windll.uxtheme.SetWindowThemeAttribute(ctypes.c_void_p(handle), 1, (ctypes.c_uint32 * 2)(0x3, 0x3), 8)  # no name or icon in it
    _comctl32.SetWindowSubclass(handle, _handle, 1, 0)
    _user32.SetWindowPos(handle, None, 0, 0, 0, 0, FRAME_CHANGED)


def draggable(window) -> None:
    """Let the page say where the window can be dragged (app-region in style.css)."""
    browser = window.native.browser
    view, ready = browser.webview, browser.on_webview_ready

    def first(sender, args):
        if args.IsSuccess:
            sender.CoreWebView2.Settings.IsNonClientRegionSupportEnabled = True
        ready(sender, args)
    view.CoreWebView2InitializationCompleted -= ready
    view.CoreWebView2InitializationCompleted += first


def press(window, what: str) -> None:
    if window is None:
        return
    if what == "minimise":
        window.minimize()
    elif what == "maximise":
        window.restore() if _user32.IsZoomed(window.native.Handle.ToInt64()) else window.maximize()
    elif what == "close":
        window.destroy()

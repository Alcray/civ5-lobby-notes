"""Notification-area placement and a non-activating Win32 lobby preview."""
import ctypes as ct
from ctypes import wintypes as wt
from dataclasses import dataclass
import sys

from . import tray


@dataclass(frozen=True)
class Location:
    monitor: tuple
    work: tuple
    anchor: tuple
    scale: float

    @property
    def gap(self):
        return max(1, round(8 * self.scale))

    def fit(self, width, height):
        l, t, r, b = self.work
        return (max(1, min(width, r - l - 2 * self.gap)),
                max(1, min(height, b - t - 2 * self.gap)))

    def position(self, width, height):
        l, t, r, b = self.work
        ml, mt, mr, mb = self.monitor
        al, at, ar, ab = self.anchor
        cx, cy = (al + ar) // 2, (at + ab) // 2
        # A click in the overflow flyout can be fully inside the work area.
        # The reserved taskbar edge is more reliable than its distance to a corner.
        distances = (abs(cy - mb), abs(cy - mt), abs(cx - ml), abs(cx - mr))
        reserved = [i for i, inset in enumerate((mb - b, t - mt, l - ml, mr - r)) if inset > 0]
        edge = min(reserved or range(4), key=distances.__getitem__)
        gap = self.gap
        if edge < 2:
            x = cx - width // 2
            y = at - height - gap if edge == 0 else ab + gap
        else:
            x = ar + gap if edge == 2 else al - width - gap
            y = cy - height // 2
        return (max(l + gap, min(x, r - width - gap)),
                max(t + gap, min(y, b - height - gap)))


class _MonitorInfo(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("monitor", wt.RECT), ("work", wt.RECT), ("flags", wt.DWORD)]


def _rect(rect):
    return (rect.left, rect.top, rect.right, rect.bottom)


if sys.platform == "win32":
    user = tray.user
    bind = tray._bind
    bind(user, "MonitorFromPoint", wt.HANDLE, wt.POINT, wt.DWORD)
    bind(user, "GetMonitorInfoW", wt.BOOL, wt.HANDLE, ct.POINTER(_MonitorInfo))
    bind(user, "FindWindowExW", wt.HWND, wt.HWND, wt.HWND, wt.LPCWSTR, wt.LPCWSTR)
    bind(user, "GetWindowRect", wt.BOOL, wt.HWND, ct.POINTER(wt.RECT))
    bind(user, "GetClientRect", wt.BOOL, wt.HWND, ct.POINTER(wt.RECT))
    bind(user, "GetAncestor", wt.HWND, wt.HWND, wt.UINT)
    bind(user, "SetWindowPos", wt.BOOL, wt.HWND, wt.HWND, ct.c_int, ct.c_int,
         ct.c_int, ct.c_int, wt.UINT)
    bind(user, "SetLayeredWindowAttributes", wt.BOOL, wt.HWND, wt.DWORD, wt.BYTE, wt.DWORD)
    bind(user, "SendMessageW", ct.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    gdi = ct.WinDLL("gdi32")
    bind(gdi, "CreateSolidBrush", wt.HBRUSH, wt.DWORD)
    bind(gdi, "SetTextColor", wt.DWORD, wt.HDC, wt.DWORD)
    bind(gdi, "SetBkColor", wt.DWORD, wt.HDC, wt.DWORD)
    bind(gdi, "DeleteObject", wt.BOOL, wt.HANDLE)
    bind(gdi, "CreateFontW", wt.HFONT, ct.c_int, ct.c_int, ct.c_int, ct.c_int, ct.c_int,
         wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.DWORD, wt.LPCWSTR)
    try:
        _get_dpi = bind(ct.WinDLL("shcore"), "GetDpiForMonitor", ct.c_long, wt.HANDLE, ct.c_int,
                        ct.POINTER(wt.UINT), ct.POINTER(wt.UINT))
    except (AttributeError, OSError):
        _get_dpi = None


def location(root, anchor=None):
    scale = root.winfo_fpixels("1i") / 96
    monitor = work = (0, 0, root.winfo_screenwidth(), root.winfo_screenheight())
    if sys.platform == "win32":
        anchor = anchor or tray.icon_rect()
        if not anchor:
            taskbar = user.FindWindowW("Shell_TrayWnd", None)
            notify = user.FindWindowExW(taskbar, None, "TrayNotifyWnd", None) if taskbar else None
            box = wt.RECT()
            if notify and user.GetWindowRect(notify, ct.byref(box)):
                anchor = _rect(box)
        point = (wt.POINT((anchor[0] + anchor[2]) // 2, (anchor[1] + anchor[3]) // 2)
                 if anchor else wt.POINT(0, 0))
        handle = user.MonitorFromPoint(point, 2)  # MONITOR_DEFAULTTONEAREST
        info = _MonitorInfo(size=ct.sizeof(_MonitorInfo))
        if user.GetMonitorInfoW(handle, ct.byref(info)):
            monitor, work = _rect(info.monitor), _rect(info.work)
        dpi, y_dpi = wt.UINT(), wt.UINT()
        if _get_dpi and _get_dpi(handle, 0, ct.byref(dpi), ct.byref(y_dpi)) == 0 and dpi.value:
            scale = dpi.value / 96
    anchor = anchor or (work[2] - 1, work[3], work[2], work[3] + 1)
    return Location(monitor, work, anchor, scale)


def frame_size(root):
    """Measure title bar and borders so the outer window also fits above the taskbar."""
    if sys.platform == "win32":
        hwnd = user.GetAncestor(root.winfo_id(), 2)  # GA_ROOT
        outer, client = wt.RECT(), wt.RECT()
        if hwnd and user.GetWindowRect(hwnd, ct.byref(outer)) and user.GetClientRect(hwnd, ct.byref(client)):
            w = outer.right - outer.left - client.right
            h = outer.bottom - outer.top - client.bottom
            if w >= 0 and h > 0:
                return w, h
        return 2 * user.GetSystemMetrics(7), user.GetSystemMetrics(4) + 2 * user.GetSystemMetrics(8)
    return 0, 0


def _color(rgb):
    return int.from_bytes(bytes.fromhex(rgb.lstrip("#")), "little")


PREVIEW_CLASS = "CivVLobbyNotes.PassivePreview"
PREVIEW_TITLE = "Civ V Lobby Watch — lobby marks"


class LobbyPreview:
    """Click-through, non-activating window. Tk stays withdrawn throughout its lifetime."""

    def __init__(self):
        self.hwnd = self.atom = self.brush = self.font = None
        self.colors = {}
        self.instance = tray.kernel.GetModuleHandleW(None)
        self.wndproc = tray.WNDPROC(self._dispatch)

    def _dispatch(self, hwnd, msg, wp, lp):
        if msg == 0x0138:  # WM_CTLCOLORSTATIC
            gdi.SetTextColor(wp, self.colors.get(lp, _color("#f3f0e4")))
            gdi.SetBkColor(wp, _color("#19201e"))
            return self.brush
        if msg == 0x0021:  # WM_MOUSEACTIVATE
            return 3  # MA_NOACTIVATE
        return user.DefWindowProcW(hwnd, msg, wp, lp)

    def show(self, where, count, rows):
        self.close()
        self.brush = gdi.CreateSolidBrush(_color("#19201e"))
        cls = tray._WindowClass(proc=self.wndproc, instance=self.instance, brush=self.brush, name=PREVIEW_CLASS)
        self.atom = user.RegisterClassW(ct.byref(cls))
        if not self.atom:
            self.close()
            return False
        px = lambda value: round(value * where.scale)
        width, height = where.fit(px(320), px(16 + 24 * (1 + len(rows))))
        x, y = where.position(width, height)
        # WS_EX_NOACTIVATE | TOOLWINDOW | TOPMOST | LAYERED | TRANSPARENT.
        self.hwnd = user.CreateWindowExW(0x080800A8, PREVIEW_CLASS, PREVIEW_TITLE, 0x80000000,
                                         x, y, width, height, None, None, self.instance, None)
        if not self.hwnd:
            self.close()
            return False
        self.font = gdi.CreateFontW(-px(14), 0, 0, 0, 500, 0, 0, 0, 1, 0, 0, 5, 0, "Segoe UI")
        def label(text, col, row, label_width, color):
            # A separate, ellipsized name column preserves the mark for long player names.
            child = user.CreateWindowExW(0, "STATIC", text, 0x50004280, col, px(6 + 24 * row),
                                         max(1, label_width), px(24), self.hwnd, None, self.instance, None)
            if child:
                self.colors[child] = _color(color)
                user.SendMessageW(child, 0x0030, self.font or 0, 0)  # WM_SETFONT
        label(f"Лобби · {count}", px(12), 0, width - px(24), "#e6c888")
        mark_x = width // 2
        for index, (name, mark, color) in enumerate(rows, 1):
            label(name, px(12), index, mark_x - px(16), "#f3f0e4")
            label(mark, mark_x, index, width - mark_x - px(8), color)
        user.SetLayeredWindowAttributes(self.hwnd, 0, 255, 2)  # LWA_ALPHA
        return bool(user.SetWindowPos(self.hwnd, -1, x, y, width, height, 0x50))  # SHOWWINDOW | NOACTIVATE

    def close(self):
        if self.hwnd:
            user.DestroyWindow(self.hwnd)
            self.hwnd = None
        self.colors.clear()
        if self.atom:
            user.UnregisterClassW(PREVIEW_CLASS, self.instance)
            self.atom = None
            self.brush = None  # UnregisterClass releases the registered class brush.
        if self.brush:
            gdi.DeleteObject(self.brush)
            self.brush = None
        if self.font:
            gdi.DeleteObject(self.font)
            self.font = None

"""Windows notification icon hosted by a hidden window on the Tk message thread."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
import sys
from uuid import UUID


TRAY_GUID = "{27C028CF-4814-4BA2-A3DF-16AF21499F64}"
WINDOW_CLASS = "CivVLobbyNotes.TrayWindow"
CALLBACK_MESSAGE = 0x8000 + 17  # WM_APP + 17
TOOLTIP = "Civ V Lobby Notes"
NIM_ADD, NIM_MODIFY, NIM_DELETE, NIM_SETFOCUS, NIM_SETVERSION = range(5)
WM_COMMAND, WM_TIMER, WM_CONTEXTMENU = 0x111, 0x113, 0x7B
NIN_SELECT, NIN_KEYSELECT = 0x400, 0x401
COMMANDS = {1: "show", 2: "hide", 3: "quit"}

WNDPROC = getattr(ct, "WINFUNCTYPE", ct.CFUNCTYPE)(
    ct.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)


class _GUID(ct.Structure):
    _fields_ = [("a", ct.c_uint32), ("b", ct.c_uint16), ("c", ct.c_uint16),
                ("d", ct.c_ubyte * 8)]


_GUID_VALUE = _GUID.from_buffer_copy(UUID(TRAY_GUID).bytes_le)


class _WindowClass(ct.Structure):
    _fields_ = [("style", wt.UINT), ("proc", WNDPROC), ("class_bytes", ct.c_int),
                ("window_bytes", ct.c_int), ("instance", wt.HINSTANCE), ("icon", wt.HICON),
                ("cursor", wt.HANDLE), ("brush", wt.HBRUSH), ("menu", wt.LPCWSTR),
                ("name", wt.LPCWSTR)]


class _NotifyData(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("hwnd", wt.HWND), ("uid", wt.UINT),
                ("flags", wt.UINT), ("callback", wt.UINT), ("icon", wt.HICON),
                ("tip", wt.WCHAR * 128), ("state", wt.DWORD), ("state_mask", wt.DWORD),
                ("info", wt.WCHAR * 256), ("version", wt.UINT), ("title", wt.WCHAR * 64),
                ("info_flags", wt.DWORD), ("guid", _GUID), ("balloon_icon", wt.HICON)]


class _Identifier(ct.Structure):
    _fields_ = [("size", wt.DWORD), ("hwnd", wt.HWND), ("uid", wt.UINT), ("guid", _GUID)]


def _bind(dll, name, result, *args):
    func = getattr(dll, name)
    func.argtypes, func.restype = args, result
    return func


if sys.platform == "win32":
    user = ct.WinDLL("user32", use_last_error=True)
    shell = ct.WinDLL("shell32", use_last_error=True)
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    _bind(kernel, "GetModuleHandleW", wt.HMODULE, wt.LPCWSTR)
    _bind(user, "RegisterClassW", wt.ATOM, ct.POINTER(_WindowClass))
    _bind(user, "UnregisterClassW", wt.BOOL, wt.LPCWSTR, wt.HINSTANCE)
    _bind(user, "CreateWindowExW", wt.HWND, wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD,
          ct.c_int, ct.c_int, ct.c_int, ct.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID)
    _bind(user, "DestroyWindow", wt.BOOL, wt.HWND)
    _bind(user, "DefWindowProcW", ct.c_ssize_t, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    _bind(user, "RegisterWindowMessageW", wt.UINT, wt.LPCWSTR)
    _bind(user, "LoadImageW", wt.HANDLE, wt.HINSTANCE, wt.LPCWSTR, wt.UINT,
          ct.c_int, ct.c_int, wt.UINT)
    _bind(user, "DestroyIcon", wt.BOOL, wt.HICON)
    _bind(user, "GetSystemMetrics", ct.c_int, ct.c_int)
    _bind(user, "SetTimer", ct.c_size_t, wt.HWND, ct.c_size_t, wt.UINT, wt.LPVOID)
    _bind(user, "KillTimer", wt.BOOL, wt.HWND, ct.c_size_t)
    _bind(user, "SetForegroundWindow", wt.BOOL, wt.HWND)
    _bind(user, "FindWindowW", wt.HWND, wt.LPCWSTR, wt.LPCWSTR)
    _bind(user, "PostMessageW", wt.BOOL, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)
    _bind(user, "CreatePopupMenu", wt.HMENU)
    _bind(user, "AppendMenuW", wt.BOOL, wt.HMENU, wt.UINT, ct.c_size_t, wt.LPCWSTR)
    _bind(user, "TrackPopupMenuEx", wt.BOOL, wt.HMENU, wt.UINT, ct.c_int, ct.c_int,
          wt.HWND, wt.LPVOID)
    _bind(user, "DestroyMenu", wt.BOOL, wt.HMENU)
    _bind(user, "GetCursorPos", wt.BOOL, ct.POINTER(wt.POINT))
    _bind(shell, "Shell_NotifyIconW", wt.BOOL, wt.DWORD, ct.POINTER(_NotifyData))
    _bind(shell, "Shell_NotifyIconGetRect", ct.c_long, ct.POINTER(_Identifier),
          ct.POINTER(wt.RECT))


def icon_rect():
    """Return Explorer's icon (or overflow) coordinates for the installed app."""
    if sys.platform != "win32":
        return None
    item = _Identifier(size=ct.sizeof(_Identifier), guid=_GUID_VALUE)
    box = wt.RECT()
    if (shell.Shell_NotifyIconGetRect(ct.byref(item), ct.byref(box)) >= 0
            and box.left < box.right and box.top < box.bottom):
        return box.left, box.top, box.right, box.bottom
    return None


def show_existing():
    """Forward a deliberate second launch to an already running tray window."""
    if sys.platform != "win32":
        return False
    hwnd = user.FindWindowW(WINDOW_CLASS, None)
    return bool(hwnd and user.PostMessageW(hwnd, WM_COMMAND, 1, 0))


class TrayIcon:
    def __init__(self, icon_path, emit_command):
        self.icon_path = str(icon_path)
        self.emit = emit_command
        self.registered = False
        self.version4 = False
        self.hwnd = self.icon = self.instance = None
        self.class_atom = self.restart_message = 0
        self.last_anchor = None
        self.wndproc = WNDPROC(self._dispatch)  # Keep Python callback alive with the window.

    def start(self):
        if self.hwnd or sys.platform != "win32":
            return self.registered
        self.instance = kernel.GetModuleHandleW(None)
        self.icon = user.LoadImageW(None, self.icon_path, 1, user.GetSystemMetrics(49),
                                    user.GetSystemMetrics(50), 0x10)  # IMAGE_ICON, LR_LOADFROMFILE
        if not self.icon:
            return False
        self.restart_message = user.RegisterWindowMessageW("TaskbarCreated")
        cls = _WindowClass(proc=self.wndproc, instance=self.instance, name=WINDOW_CLASS)
        self.class_atom = user.RegisterClassW(ct.byref(cls))
        if self.class_atom:
            # A hidden top-level window receives Explorer's TaskbarCreated broadcast.
            self.hwnd = user.CreateWindowExW(0x80, WINDOW_CLASS, TOOLTIP, 0, 0, 0, 0, 0,
                                             None, None, self.instance, None)
        if not self.hwnd:
            self.close()
            return False
        return self._register()

    def _data(self):
        return _NotifyData(size=ct.sizeof(_NotifyData), hwnd=self.hwnd, uid=1,
                           flags=0x20, guid=_GUID_VALUE)  # NIF_GUID

    def _register(self):
        data = self._data()
        data.flags |= 0x01 | 0x02 | 0x04 | 0x80  # NIF_MESSAGE | ICON | TIP | SHOWTIP
        data.icon, data.callback, data.tip = self.icon, CALLBACK_MESSAGE, TOOLTIP
        # TaskbarCreated can also mean a DPI change with the old icon still present.
        self.registered = bool(shell.Shell_NotifyIconW(NIM_ADD, ct.byref(data))
                               or shell.Shell_NotifyIconW(NIM_MODIFY, ct.byref(data)))
        if self.registered:
            data.version = 4
            self.version4 = bool(shell.Shell_NotifyIconW(NIM_SETVERSION, ct.byref(data)))
            user.KillTimer(self.hwnd, 1)
        else:
            user.SetTimer(self.hwnd, 1, 3000, None)
        return self.registered

    def _remember_anchor(self, position, keyboard=False):
        rect = icon_rect()
        point = wt.POINT(ct.c_short(position & 0xffff).value,
                         ct.c_short((position >> 16) & 0xffff).value)
        if not self.version4:
            user.GetCursorPos(ct.byref(point))
        if (point.x, point.y) == (-1, -1) or (keyboard and not position):
            self.last_anchor = rect
        elif rect and rect[0] <= point.x < rect[2] and rect[1] <= point.y < rect[3]:
            self.last_anchor = rect
        else:
            # Explorer can report the overflow arrow after the flyout has closed.
            self.last_anchor = (point.x, point.y, point.x + 1, point.y + 1)
        return self.last_anchor

    def _menu(self, hwnd, position):
        anchor = self._remember_anchor(position)
        if anchor:
            point = wt.POINT((anchor[0] + anchor[2]) // 2, (anchor[1] + anchor[3]) // 2)
        else:
            point = wt.POINT()
            user.GetCursorPos(ct.byref(point))
        menu = user.CreatePopupMenu()
        if not menu:
            return
        try:
            user.AppendMenuW(menu, 0, 1, "Показать панель")
            user.AppendMenuW(menu, 0, 2, "Скрыть панель")
            user.AppendMenuW(menu, 0x800, 0, None)  # MF_SEPARATOR
            user.AppendMenuW(menu, 0, 3, "Выйти")
            user.SetForegroundWindow(hwnd)
            # Return the command directly to preserve the location of this menu.
            command = user.TrackPopupMenuEx(menu, 0x102, point.x, point.y, hwnd, None)
            if command in COMMANDS:
                self.emit(COMMANDS[command])
            user.PostMessageW(hwnd, 0, 0, 0)  # Standard notification-menu dismissal.
            shell.Shell_NotifyIconW(NIM_SETFOCUS, ct.byref(self._data()))
        finally:
            user.DestroyMenu(menu)

    def _dispatch(self, hwnd, message, wparam, lparam):
        if self.hwnd and (message == self.restart_message or
                          (message == WM_TIMER and wparam == 1 and not self.registered)):
            self._register()
            return 0
        if message == WM_COMMAND:
            command = COMMANDS.get(wparam & 0xffff)
            if command:
                self.last_anchor = None  # A second launch has no click location.
                self.emit(command)
            return 0
        if message == CALLBACK_MESSAGE:
            event = lparam & 0xffff
            if event in (NIN_SELECT, NIN_KEYSELECT) or (not self.version4 and event == 0x202):
                self._remember_anchor(wparam, keyboard=event == NIN_KEYSELECT)
                self.emit("show")
            elif event == WM_CONTEXTMENU or (not self.version4 and event == 0x205):
                self._menu(hwnd, wparam)
            return 0
        return user.DefWindowProcW(hwnd, message, wparam, lparam)

    def close(self):
        if self.hwnd:
            user.KillTimer(self.hwnd, 1)
            if self.registered:
                shell.Shell_NotifyIconW(NIM_DELETE, ct.byref(self._data()))
            self.registered = False
            user.DestroyWindow(self.hwnd)
            self.hwnd = None
        if self.class_atom:
            user.UnregisterClassW(WINDOW_CLASS, self.instance)
            self.class_atom = 0
        if self.icon:
            user.DestroyIcon(self.icon)
            self.icon = None

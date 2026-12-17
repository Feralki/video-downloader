"""Move, resize and maximise the window, since it has no Windows title bar."""
import ctypes
import threading
import time
from ctypes import wintypes as w

user32 = ctypes.WinDLL("user32")
dwmapi = ctypes.WinDLL("dwmapi")


class MonitorInfo(ctypes.Structure):
    _fields_ = [("size", w.DWORD), ("monitor", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]


user32.GetWindowRect.argtypes = [w.HWND, ctypes.POINTER(w.RECT)]
user32.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
user32.SetWindowPos.argtypes = [w.HWND, w.HWND] + [ctypes.c_int] * 4 + [w.UINT]
user32.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
user32.GetDpiForWindow.argtypes = [w.HWND]
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short
user32.MonitorFromWindow.argtypes = [w.HWND, w.DWORD]
user32.MonitorFromWindow.restype = w.HMONITOR
user32.GetMonitorInfoW.argtypes = [w.HMONITOR, ctypes.POINTER(MonitorInfo)]
dwmapi.DwmSetWindowAttribute.argtypes = [w.HWND, w.DWORD, ctypes.c_void_p, w.DWORD]

NO_ZORDER_NO_ACTIVATE = 0x0004 | 0x0010


def new_rect(edge, start, dx, dy, min_w, min_h):
    """Where the window goes when the mouse has moved by dx, dy."""
    left, top, right, bottom = start
    if edge == "move":
        return left + dx, top + dy, right + dx, bottom + dy
    if "w" in edge:
        left = min(left + dx, right - min_w)
    if "e" in edge:
        right = max(right + dx, left + min_w)
    if "n" in edge:
        top = min(top + dy, bottom - min_h)
    if "s" in edge:
        bottom = max(bottom + dy, top + min_h)
    return left, top, right, bottom


class Frame:
    def __init__(self, hwnd, min_size):
        self.hwnd, self.min_size = hwnd, min_size
        self.normal = None  # size to go back to while maximised
        self.busy = threading.Lock()
        self._corners(True)

    def _corners(self, rounded):
        for attribute, value in ((33, 2 if rounded else 1), (34, 0xFFFFFFFE)):  # corners, no border colour
            number = w.DWORD(value)
            dwmapi.DwmSetWindowAttribute(self.hwnd, attribute, ctypes.byref(number), 4)

    def _rect(self):
        r = w.RECT()
        user32.GetWindowRect(self.hwnd, ctypes.byref(r))
        return r.left, r.top, r.right, r.bottom

    def _place(self, rect):
        left, top, right, bottom = rect
        user32.SetWindowPos(self.hwnd, None, left, top, right - left, bottom - top, NO_ZORDER_NO_ACTIVATE)

    @staticmethod
    def _cursor():
        p = w.POINT()
        user32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def minimize(self):
        user32.ShowWindow(self.hwnd, 6)

    def toggle_maximize(self):
        if self.normal:
            self._place(self.normal)
            self.normal = None
        else:
            info = MonitorInfo(size=ctypes.sizeof(MonitorInfo))
            user32.GetMonitorInfoW(user32.MonitorFromWindow(self.hwnd, 2), ctypes.byref(info))
            self.normal = self._rect()
            a = info.work  # leaves the taskbar visible
            self._place((a.left, a.top, a.right, a.bottom))
        self._corners(not self.normal)
        return bool(self.normal)

    def drag(self, edge):
        """Follow the mouse until the button is let go."""
        if not self.busy.acquire(blocking=False):
            return bool(self.normal)
        try:
            if self.normal and edge != "move":
                return True
            button = 2 if user32.GetSystemMetrics(23) else 1  # left/right swapped
            scale = (user32.GetDpiForWindow(self.hwnd) or 96) / 96
            min_w, min_h = (int(n * scale) for n in self.min_size)
            x0, y0 = self._cursor()
            start, last = self._rect(), (0, 0)
            while user32.GetAsyncKeyState(button) & 0x8000:
                x, y = self._cursor()
                moved = (x - x0, y - y0)
                if self.normal and max(map(abs, moved)) > 6:
                    # Pulling a maximised window makes it small again under the mouse.
                    share = (x0 - start[0]) / max(1, start[2] - start[0])
                    n = self.normal
                    width, height = n[2] - n[0], n[3] - n[1]
                    left = int(x0 - width * share)
                    start = (left, start[1], left + width, start[1] + height)
                    self.normal = None
                    self._corners(True)
                if not self.normal and moved != last:
                    self._place(new_rect(edge, start, *moved, min_w, min_h))
                    last = moved
                time.sleep(0.006)
            return bool(self.normal)
        finally:
            self.busy.release()

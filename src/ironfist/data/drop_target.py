"""Windows OS-level file drag-and-drop for tkinter via ctypes.

Uses WM_DROPFILES / DragAcceptFiles / DragQueryFile from the Windows API.
Standard library only — no external dependencies.

On non-Windows platforms, WindowsDropTarget is a no-op and the UI falls
back to click-to-browse.
"""

import sys

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    _user32 = ctypes.windll.user32
    _shell32 = ctypes.windll.shell32

    WM_DROPFILES = 0x0233
    GWL_WNDPROC = -4

    _WNDPROC = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        wintypes.HWND,
        wintypes.UINT,
        wintypes.WPARAM,
        wintypes.LPARAM,
    )

    # DragQueryFile index value meaning "return the number of files dropped"
    _DRAGQUERY_COUNT = 0xFFFFFFFF


class WindowsDropTarget:
    """Register a tkinter widget as an OS-level file drop target (Windows only).

    Usage:
        target = WindowsDropTarget(widget, callback)
        # callback receives a list of dropped file/directory paths
        target.cleanup()  # call on window close
    """

    def __init__(self, tk_widget, callback):
        self.tk_widget = tk_widget
        self.callback = callback
        self.hwnd = None
        self.original_wndproc = None
        self.new_wndproc = None
        self._active = False

        if not IS_WINDOWS:
            return

        self.hwnd = tk_widget.winfo_id()
        _shell32.DragAcceptFiles(self.hwnd, True)
        self._subclass()
        self._active = True

    def _subclass(self):
        self.original_wndproc = _user32.GetWindowLongPtrW(self.hwnd, GWL_WNDPROC)

        @_WNDPROC
        def _wndproc(hwnd, msg, wParam, lParam):
            if msg == WM_DROPFILES:
                self._handle_drop(wParam)
                return 0
            return _user32.CallWindowProcW(
                self.original_wndproc, hwnd, msg, wParam, lParam
            )

        self.new_wndproc = _wndproc
        _user32.SetWindowLongPtrW(
            self.hwnd, GWL_WNDPROC, ctypes.cast(_wndproc, ctypes.c_void_p).value
        )

    def _handle_drop(self, hDrop):
        count = _shell32.DragQueryFileW(hDrop, _DRAGQUERY_COUNT, None, 0)
        paths = []
        for i in range(count):
            length = _shell32.DragQueryFileW(hDrop, i, None, 0)
            buf = ctypes.create_unicode_buffer(length + 1)
            _shell32.DragQueryFileW(hDrop, i, buf, length + 1)
            paths.append(buf.value)
        _shell32.DragFinish(hDrop)

        # Marshal back to the tkinter main thread
        self.tk_widget.after(0, lambda: self.callback(paths))

    def cleanup(self):
        if not self._active:
            return
        _shell32.DragAcceptFiles(self.hwnd, False)
        if self.original_wndproc is not None:
            _user32.SetWindowLongPtrW(self.hwnd, GWL_WNDPROC, self.original_wndproc)
        self._active = False


def make_drop_target(tk_widget, callback):
    """Factory: returns a WindowsDropTarget on Windows, None elsewhere."""
    if not IS_WINDOWS:
        return None
    return WindowsDropTarget(tk_widget, callback)

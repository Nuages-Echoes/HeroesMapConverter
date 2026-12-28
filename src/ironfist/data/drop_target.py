"""Windows OS-level file drag-and-drop for tkinter via OLE IDropTarget.

Uses RegisterDragDrop / IDropTarget / IDataObject from the Windows OLE API.
This avoids window procedure subclassing (which is incompatible with
tkinter's event loop and causes fatal GIL crashes).

Standard library only — no external dependencies.

On non-Windows platforms, the factory returns None and the UI falls
back to click-to-browse.
"""

import sys

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    import ctypes
    import queue
    from ctypes import (
        wintypes,
        HRESULT,
        POINTER,
        Structure,
        c_void_p,
        c_ulong,
        c_long,
        c_uint,
        c_uint16,
        c_uint64,
        byref,
        pointer,
    )

    _ole32 = ctypes.windll.ole32
    _shell32 = ctypes.windll.shell32

    # --- Constants ---

    S_OK = 0
    S_FALSE = 1
    DROPEFFECT_COPY = 1
    CF_HDROP = 15
    DVASPECT_CONTENT = 1
    TYMED_HGLOBAL = 1
    DRAGQUERY_COUNT = 0xFFFFFFFF

    # --- Structures ---

    class FORMATETC(Structure):
        _fields_ = [
            ("cfFormat", c_uint16),  # CLIPFORMAT = unsigned short
            ("ptd", c_void_p),
            ("dwAspect", wintypes.DWORD),
            ("lindex", wintypes.LONG),
            ("tymed", wintypes.DWORD),
        ]

    class STGMEDIUM(Structure):
        _fields_ = [
            ("tymed", wintypes.DWORD),
            ("hGlobal", c_void_p),
            ("pUnkForRelease", c_void_p),
        ]

    # --- Function prototypes ---

    _ole32.OleInitialize.restype = HRESULT
    _ole32.OleInitialize.argtypes = [c_void_p]
    _ole32.OleUninitialize.restype = None
    _ole32.OleUninitialize.argtypes = []
    _ole32.RegisterDragDrop.restype = HRESULT
    _ole32.RegisterDragDrop.argtypes = [wintypes.HWND, c_void_p]
    _ole32.RevokeDragDrop.restype = HRESULT
    _ole32.RevokeDragDrop.argtypes = [wintypes.HWND]
    _ole32.ReleaseStgMedium.restype = None
    _ole32.ReleaseStgMedium.argtypes = [POINTER(STGMEDIUM)]

    _shell32.DragQueryFileW.restype = c_uint
    _shell32.DragQueryFileW.argtypes = [
        wintypes.HANDLE,
        c_uint,
        wintypes.LPWSTR,
        c_uint,
    ]

    # --- COM callback types (CFUNCTYPE auto-acquires the GIL) ---
    #
    # NOTE: POINTL (8 bytes: two LONGs) is passed by value in IDropTarget
    # methods. ctypes can be unreliable with Structure-by-value in reverse
    # callbacks, so we use c_uint64 (same 8-byte size, same register slot
    # on x64) and ignore the coordinates — we don't need them.

    _QUERYINTERFACE_FN = ctypes.CFUNCTYPE(
        HRESULT, c_void_p, c_void_p, POINTER(c_void_p)
    )
    _ADDREF_FN = ctypes.CFUNCTYPE(c_ulong, c_void_p)
    _RELEASE_FN = ctypes.CFUNCTYPE(c_ulong, c_void_p)
    _DRAGENTER_FN = ctypes.CFUNCTYPE(
        HRESULT, c_void_p, c_void_p, wintypes.DWORD, c_uint64, POINTER(wintypes.DWORD)
    )
    _DRAGOVER_FN = ctypes.CFUNCTYPE(
        HRESULT, c_void_p, wintypes.DWORD, c_uint64, POINTER(wintypes.DWORD)
    )
    _DRAGLEAVE_FN = ctypes.CFUNCTYPE(HRESULT, c_void_p)
    _DROP_FN = ctypes.CFUNCTYPE(
        HRESULT, c_void_p, c_void_p, wintypes.DWORD, c_uint64, POINTER(wintypes.DWORD)
    )
    _GETDATA_FN = ctypes.CFUNCTYPE(
        HRESULT, c_void_p, POINTER(FORMATETC), POINTER(STGMEDIUM)
    )

    # --- IDropTarget vtable ---

    class IDropTargetVtbl(Structure):
        _fields_ = [
            ("QueryInterface", _QUERYINTERFACE_FN),
            ("AddRef", _ADDREF_FN),
            ("Release", _RELEASE_FN),
            ("DragEnter", _DRAGENTER_FN),
            ("DragOver", _DRAGOVER_FN),
            ("DragLeave", _DRAGLEAVE_FN),
            ("Drop", _DROP_FN),
        ]

    class IDropTargetObj(Structure):
        _fields_ = [("lpVtbl", POINTER(IDropTargetVtbl))]

    # --- IDataObject vtable (only GetData is called; rest are padding) ---

    class IDataObjectVtbl(Structure):
        _fields_ = [
            ("QueryInterface", _QUERYINTERFACE_FN),
            ("AddRef", _ADDREF_FN),
            ("Release", _RELEASE_FN),
            ("GetData", _GETDATA_FN),
            ("GetDataHere", c_void_p),
            ("QueryGetData", c_void_p),
            ("GetCanonicalFormatEtc", c_void_p),
            ("SetData", c_void_p),
            ("EnumFormatEtc", c_void_p),
            ("DAdvise", c_void_p),
            ("DUnadvise", c_void_p),
            ("EnumDAdvise", c_void_p),
        ]

    class IDataObjectObj(Structure):
        _fields_ = [("lpVtbl", POINTER(IDataObjectVtbl))]

    _ole_init_count = 0

    def _ensure_ole():
        global _ole_init_count
        if _ole_init_count == 0:
            hr = _ole32.OleInitialize(None)
            if hr not in (S_OK, S_FALSE):
                raise RuntimeError(f"OleInitialize failed: 0x{hr & 0xFFFFFFFF:08X}")
        _ole_init_count += 1

    def _release_ole():
        global _ole_init_count
        _ole_init_count -= 1
        if _ole_init_count <= 0:
            _ole_init_count = 0
            _ole32.OleUninitialize()

    def _extract_hdrop_paths(hdrop):
        """Extract file paths from an HDROP handle."""
        count = _shell32.DragQueryFileW(hdrop, DRAGQUERY_COUNT, None, 0)
        paths = []
        for i in range(count):
            length = _shell32.DragQueryFileW(hdrop, i, None, 0)
            buf = ctypes.create_unicode_buffer(length + 1)
            _shell32.DragQueryFileW(hdrop, i, buf, length + 1)
            paths.append(buf.value)
        return paths

    class WindowsDropTarget:
        """Register a tkinter widget as an OLE file drop target (Windows only).

        Usage:
            target = WindowsDropTarget(widget, callback)
            # callback receives a list of dropped file/directory paths
            target.cleanup()  # call on window close
        """

        def __init__(self, tk_widget, callback):
            self.tk_widget = tk_widget
            self.callback = callback
            self.hwnd = tk_widget.winfo_id()
            self._ref_count = 1
            self._active = False
            self._drop_target_obj = None
            self._drop_target_vtbl = None
            self._callbacks = []
            self._queue = queue.Queue()

            _ensure_ole()
            self._build_com_object()
            hr = _ole32.RegisterDragDrop(
                self.hwnd, byref(self._drop_target_obj)
            )
            if hr != S_OK:
                _release_ole()
                raise RuntimeError(
                    f"RegisterDragDrop failed: 0x{hr & 0xFFFFFFFF:08X}"
                )
            self._active = True
            self._poll_queue()

        def _poll_queue(self):
            """Drain the thread-safe queue on the tkinter main thread.

            The OLE runtime calls Drop on its own thread. tkinter's after()
            is not thread-safe, so we use a queue + periodic poll instead.
            """
            if not self._active:
                return
            try:
                while True:
                    paths = self._queue.get_nowait()
                    self.callback(paths)
            except queue.Empty:
                pass
            self.tk_widget.after(50, self._poll_queue)

        def _build_com_object(self):
            """Construct the IDropTarget COM object with callback vtable."""

            @_QUERYINTERFACE_FN
            def query_interface(this, riid, ppv):
                ppv[0] = this
                return S_OK

            @_ADDREF_FN
            def add_ref(this):
                self._ref_count += 1
                return self._ref_count

            @_RELEASE_FN
            def release(this):
                self._ref_count -= 1
                return self._ref_count

            @_DRAGENTER_FN
            def drag_enter(this, data_obj, key_state, pt, effect):
                effect[0] = DROPEFFECT_COPY
                return S_OK

            @_DRAGOVER_FN
            def drag_over(this, key_state, pt, effect):
                effect[0] = DROPEFFECT_COPY
                return S_OK

            @_DRAGLEAVE_FN
            def drag_leave(this):
                return S_OK

            @_DROP_FN
            def drop(this, data_obj, key_state, pt, effect):
                try:
                    paths = self._extract_from_data_object(data_obj)
                except Exception as e:
                    import traceback
                    traceback.print_exc()
                    paths = []
                effect[0] = DROPEFFECT_COPY
                if paths:
                    # Thread-safe: put on queue, poll drains on main thread
                    self._queue.put(paths)
                return S_OK

            self._callbacks = [
                query_interface,
                add_ref,
                release,
                drag_enter,
                drag_over,
                drag_leave,
                drop,
            ]

            self._drop_target_vtbl = IDropTargetVtbl(
                query_interface,
                add_ref,
                release,
                drag_enter,
                drag_over,
                drag_leave,
                drop,
            )
            self._drop_target_obj = IDropTargetObj(
                pointer(self._drop_target_vtbl)
            )

        def _extract_from_data_object(self, data_obj_ptr):
            """Extract file paths from the IDataObject passed to Drop."""
            data_obj = IDataObjectObj.from_address(data_obj_ptr)
            vtbl = data_obj.lpVtbl.contents

            fmt = FORMATETC(
                cfFormat=CF_HDROP,
                ptd=None,
                dwAspect=DVASPECT_CONTENT,
                lindex=-1,
                tymed=TYMED_HGLOBAL,
            )
            medium = STGMEDIUM()

            hr = vtbl.GetData(data_obj_ptr, byref(fmt), byref(medium))
            if hr != S_OK:
                return []

            try:
                # For CF_HDROP, the HGLOBAL from STGMEDIUM is the HDROP
                # handle — pass it directly to DragQueryFile (no GlobalLock).
                return _extract_hdrop_paths(medium.hGlobal)
            finally:
                _ole32.ReleaseStgMedium(byref(medium))

        def cleanup(self):
            if not self._active:
                return
            self._active = False
            _ole32.RevokeDragDrop(self.hwnd)
            _release_ole()

    def make_drop_target(tk_widget, callback):
        """Factory: returns a WindowsDropTarget on Windows, None elsewhere."""
        return WindowsDropTarget(tk_widget, callback)

else:

    def make_drop_target(tk_widget, callback):
        """Factory: returns None on non-Windows platforms."""
        return None

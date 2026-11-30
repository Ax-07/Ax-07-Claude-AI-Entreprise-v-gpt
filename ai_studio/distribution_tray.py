"""Fixed native Windows notification-area adapter for the development launcher.

No subprocess, shell, network, browser bridge, arbitrary command or credential.
The controller receives only local reopen/stop events. Windows can suppress
balloons; API acceptance is not evidence that a human saw the notification.
"""
import os
import secrets
import threading

CALLBACK = 0x8001
ICON_ID = 1
OPEN_MESSAGE = 0x203  # WM_LBUTTONDBLCLK, legacy notification icon callback
MENU_MESSAGE = 0x205  # WM_RBUTTONUP


def icon_masks():
    """32x32 monochrome HQ monogram with transparent outer margin."""
    and_bits, xor_bits = bytearray(), bytearray()
    for y in range(32):
        a = x = 0
        for col in range(32):
            inside = 2 <= col < 30 and 2 <= y < 30
            h = (6 <= col < 9 or 13 <= col < 16 or (12 <= y < 16 and 6 <= col < 16)) and 7 <= y < 24
            q = ((19 <= col < 27 and (7 <= y < 10 or 21 <= y < 24))
                 or ((19 <= col < 22 or 24 <= col < 27) and 7 <= y < 24)
                 or (24 <= col < 29 and 23 <= y < 27))
            a = (a << 1) | int(not inside)
            x = (x << 1) | int(inside and (h or q))
        and_bits.extend(a.to_bytes(4, "big"))
        xor_bits.extend(x.to_bytes(4, "big"))
    return bytes(and_bits), bytes(xor_bits)


class WindowsTray:
    def __init__(self, reopen_event, stop_event, recovered=False):
        self.reopen_event = reopen_event
        self.stop_event = stop_event
        self.recovered = recovered
        self.ready = threading.Event()
        self.closing = threading.Event()
        self.hwnd = None
        self.window_created = False
        self.shell_present = False
        self.added = False
        self.notification_accepted = False
        self.removed = False
        self.error = None
        self.thread = None

    def start(self):
        if os.name != "nt":
            return False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
        return self.ready.wait(8) and self.added

    def close(self):
        self.closing.set()
        if self.hwnd:
            import ctypes as c
            from ctypes import wintypes as w
            post = c.WinDLL("user32", use_last_error=True).PostMessageW
            post.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
            post.restype = w.BOOL
            post(self.hwnd, 0x001F, 0, 0)  # WM_CANCELMODE (dismiss menu)
            post(self.hwnd, 0x0010, 0, 0)  # WM_CLOSE
        if self.thread is not None:
            self.thread.join(8)
        return self.thread is None or not self.thread.is_alive()

    def _run(self):
        try:
            self._native()
        except Exception:
            # Do not log paths, handles, native buffers or exception contents.
            self.error = "native-tray-unavailable"
        finally:
            self.hwnd = None
            self.ready.set()

    def _native(self):
        import ctypes as c
        from ctypes import wintypes as w
        user = c.WinDLL("user32", use_last_error=True)
        shell = c.WinDLL("shell32", use_last_error=True)
        kernel = c.WinDLL("kernel32", use_last_error=True)
        H = w.HANDLE
        LRESULT = c.c_ssize_t
        WNDPROC = c.WINFUNCTYPE(LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)

        class WNDCLASS(c.Structure):
            _fields_ = [("style", w.UINT), ("proc", WNDPROC),
                        ("extra_class", c.c_int), ("extra_window", c.c_int),
                        ("instance", H), ("icon", H), ("cursor", H), ("background", H),
                        ("menu", w.LPCWSTR), ("name", w.LPCWSTR)]

        class NOTIFY(c.Structure):
            _fields_ = [("size", w.DWORD), ("window", w.HWND), ("id", w.UINT),
                        ("flags", w.UINT), ("callback", w.UINT), ("icon", H),
                        ("tip", w.WCHAR * 128), ("state", w.DWORD), ("mask", w.DWORD),
                        ("info", w.WCHAR * 256), ("version", w.UINT),
                        ("title", w.WCHAR * 64), ("info_flags", w.DWORD),
                        ("guid", c.c_ubyte * 16), ("balloon_icon", H)]

        class MSG(c.Structure):
            _fields_ = [("hwnd", w.HWND), ("message", w.UINT),
                        ("wParam", w.WPARAM), ("lParam", w.LPARAM),
                        ("time", w.DWORD), ("point", w.POINT), ("private", w.DWORD)]

        def api(lib, name, args, restype):
            fn = getattr(lib, name)
            fn.argtypes, fn.restype = args, restype
            return fn

        get_module = api(kernel, "GetModuleHandleW", [w.LPCWSTR], H)
        register = api(user, "RegisterClassW", [c.POINTER(WNDCLASS)], w.WORD)
        unregister = api(user, "UnregisterClassW", [w.LPCWSTR, H], w.BOOL)
        create = api(user, "CreateWindowExW", [w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD,
                     c.c_int, c.c_int, c.c_int, c.c_int, H, H, H, c.c_void_p], w.HWND)
        destroy = api(user, "DestroyWindow", [w.HWND], w.BOOL)
        default = api(user, "DefWindowProcW", [w.HWND, w.UINT, w.WPARAM, w.LPARAM], LRESULT)
        quit_message = api(user, "PostQuitMessage", [c.c_int], None)
        get_message = api(user, "GetMessageW", [c.POINTER(MSG), w.HWND, w.UINT, w.UINT], c.c_int)
        translate = api(user, "TranslateMessage", [c.POINTER(MSG)], w.BOOL)
        dispatch = api(user, "DispatchMessageW", [c.POINTER(MSG)], LRESULT)
        post = api(user, "PostMessageW", [w.HWND, w.UINT, w.WPARAM, w.LPARAM], w.BOOL)
        find = api(user, "FindWindowW", [w.LPCWSTR, w.LPCWSTR], w.HWND)
        register_message = api(user, "RegisterWindowMessageW", [w.LPCWSTR], w.UINT)
        create_icon = api(user, "CreateIcon", [H, c.c_int, c.c_int, c.c_ubyte, c.c_ubyte,
                          c.c_void_p, c.c_void_p], H)
        destroy_icon = api(user, "DestroyIcon", [H], w.BOOL)
        notify = api(shell, "Shell_NotifyIconW", [w.DWORD, c.POINTER(NOTIFY)], w.BOOL)
        create_menu = api(user, "CreatePopupMenu", [], H)
        append_menu = api(user, "AppendMenuW", [H, w.UINT, c.c_size_t, w.LPCWSTR], w.BOOL)
        destroy_menu = api(user, "DestroyMenu", [H], w.BOOL)
        cursor = api(user, "GetCursorPos", [c.POINTER(w.POINT)], w.BOOL)
        foreground = api(user, "SetForegroundWindow", [w.HWND], w.BOOL)
        track = api(user, "TrackPopupMenu", [H, w.UINT, c.c_int, c.c_int, c.c_int,
                    w.HWND, c.c_void_p], c.c_int)

        instance = get_module(None)
        and_bits, xor_bits = icon_masks()
        a, x = c.create_string_buffer(and_bits), c.create_string_buffer(xor_bits)
        icon = create_icon(instance, 32, 32, 1, 1, a, x)
        if not icon:
            raise OSError("Native icon creation failed")
        name = "CommandHQDevelopment-" + secrets.token_hex(8)
        data = NOTIFY()
        data.size = c.sizeof(data)
        data.id, data.callback, data.icon = ICON_ID, CALLBACK, icon
        data.tip = "Command HQ — développement"
        taskbar_created = register_message("TaskbarCreated")

        def add_icon():
            data.flags = 1 | 2 | 4  # NIF_MESSAGE | NIF_ICON | NIF_TIP
            self.added = bool(notify(0, c.byref(data)))

        def menu(hwnd):
            handle = create_menu()
            if not handle:
                return
            try:
                if not append_menu(handle, 0, 1, "Ouvrir Command HQ") or not append_menu(handle, 0, 2, "Arrêter Command HQ"):
                    return
                point = w.POINT()
                if not cursor(c.byref(point)):
                    return
                foreground(hwnd)
                selected = track(handle, 0x100 | 0x80 | 2, point.x, point.y, 0, hwnd, None)
                post(hwnd, 0, 0, 0)
                if selected == 1:
                    self.reopen_event.set()
                elif selected == 2:
                    self.stop_event.set()
            finally:
                destroy_menu(handle)

        @WNDPROC
        def wndproc(hwnd, msg, wp, lp):
            # Fixed native events only, no arbitrary WM_COMMAND handling.
            try:
                if msg == CALLBACK and wp == ICON_ID:
                    if lp == OPEN_MESSAGE:
                        self.reopen_event.set()
                    elif lp == MENU_MESSAGE and self.added:
                        menu(hwnd)
                    return 0
                if taskbar_created and msg == taskbar_created:
                    if not self.closing.is_set():
                        add_icon()
                    return 0
                if msg == 0x0011:  # WM_QUERYENDSESSION
                    return 1
                if msg == 0x0016 and wp:  # WM_ENDSESSION
                    self.stop_event.set()
                    return 0
                if msg in (0x0010, 0x0002):  # WM_CLOSE, WM_DESTROY
                    quit_message(0)
                    return 0
            except Exception:
                self.error = "native-tray-event-failed"
                return 0
            return default(hwnd, msg, wp, lp)

        window_class = WNDCLASS()
        window_class.proc, window_class.instance = wndproc, instance
        window_class.icon, window_class.name = icon, name
        registered = False
        hwnd = None
        try:
            registered = bool(register(c.byref(window_class)))
            if not registered:
                raise OSError("Native tray class unavailable")
            hwnd = create(0, name, "Command HQ — développement", 0, 0, 0, 0, 0,
                          None, None, instance, None)
            if not hwnd:
                raise OSError("Native tray window unavailable")
            self.hwnd, self.window_created = hwnd, True
            data.window = hwnd
            self.shell_present = bool(find("Shell_TrayWnd", None))
            add_icon()
            if self.added:
                data.flags = 16  # NIF_INFO; fixed non-sensitive message
                data.title = "Command HQ"
                data.info = ("Reprise après arrêt inattendu. Données fictives vérifiées."
                             if self.recovered else "Instance locale prête. Double-cliquez pour ouvrir.")
                data.info_flags = 1  # NIIF_INFO
                self.notification_accepted = bool(notify(1, c.byref(data)))
            self.ready.set()
            message = MSG()
            while not self.closing.is_set():
                result = get_message(c.byref(message), None, 0, 0)
                if result <= 0:
                    if result < 0:
                        self.error = "native-tray-message-loop-failed"
                    break
                translate(c.byref(message))
                dispatch(c.byref(message))
        finally:
            if hwnd:
                if self.added:
                    self.removed = bool(notify(2, c.byref(data)))
                destroy(hwnd)
            if registered:
                unregister(name, instance)
            destroy_icon(icon)

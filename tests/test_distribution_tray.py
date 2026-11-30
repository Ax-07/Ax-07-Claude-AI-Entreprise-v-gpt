import os
import threading
import unittest

from ai_studio.distribution_tray import WindowsTray, icon_masks, CALLBACK, ICON_ID, OPEN_MESSAGE


class TrayTests(unittest.TestCase):
    def test_custom_icon_masks(self):
        a, x = icon_masks()
        self.assertEqual(len(a), 128)
        self.assertEqual(len(x), 128)
        self.assertEqual(a[:4], b"\xff" * 4)
        self.assertNotEqual(x, b"\0" * 128)
        self.assertTrue(all(not (u & v) for u, v in zip(a, x)))

    @unittest.skipUnless(os.name == "nt", "Windows native notification area")
    def test_real_native_window_event_and_cleanup(self):
        import ctypes as c
        from ctypes import wintypes as w
        reopen, stop = threading.Event(), threading.Event()
        tray = WindowsTray(reopen, stop)
        try:
            tray.start()
            self.assertTrue(tray.window_created, "Native message window creation failed")
            self.assertIsNotNone(tray.hwnd)
            if tray.shell_present:
                self.assertTrue(tray.added, "Explorer present but icon registration failed")
                self.assertTrue(tray.notification_accepted, "Shell did not accept notification")
                print("COMMANDHQ NATIVE TRAY SHELL ACCEPTED")
            else:
                print("COMMANDHQ NATIVE TRAY HEADLESS SHELL UNAVAILABLE")
            post = c.WinDLL("user32", use_last_error=True).PostMessageW
            post.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
            post.restype = w.BOOL
            self.assertTrue(post(tray.hwnd, CALLBACK, ICON_ID, OPEN_MESSAGE))
            self.assertTrue(reopen.wait(5), "Native message not delivered")
            self.assertFalse(stop.is_set())
            print("COMMANDHQ NATIVE TRAY EVENT OK")
        finally:
            self.assertTrue(tray.close(), "Native tray thread did not terminate")
        self.assertIsNone(tray.hwnd)
        self.assertIsNone(tray.error)
        if tray.added:
            self.assertTrue(tray.removed, "Native icon not removed")

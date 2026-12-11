"""08F.1 : diagnostic et frontière locale sans Qt, sans serveur."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ai_studio.studio import desktop_probe as p


class DesktopProbeTest(unittest.TestCase):
    def test_module_detection_missing_parent(self):
        with patch.object(p.importlib.util,"find_spec",side_effect=ModuleNotFoundError("missing")):
            result=p.capabilities()
        self.assertEqual(result["schema"],1)
        self.assertFalse(result["webengine_candidate"])
        self.assertFalse(result["native_candidate"])
        self.assertFalse(any(result["modules"].values()))

    def test_webview_is_not_webengine(self):
        available={"PySide6.QtWidgets","PySide6.QtQuick","PySide6.QtWebView","mlt7"}
        with patch.object(p,"module_available",side_effect=lambda name:name in available):
            result=p.capabilities()
        self.assertTrue(result["native_candidate"])
        self.assertFalse(result["webengine_candidate"])
        available.update(("PySide6.QtWebEngineCore","PySide6.QtWebEngineWidgets"))
        with patch.object(p,"module_available",side_effect=lambda name:name in available):
            self.assertTrue(p.capabilities()["webengine_candidate"])

    def test_exact_origin(self):
        for url in ("http://127.0.0.1:18765/react-preview/index.html#/studio",
                    "http://127.0.0.1:18765/api/studio-edit/projects",
                    "http://127.0.0.1:18765/"):
            self.assertTrue(p.local_url(url,18765))
        for url in ("http://localhost:18765/","https://127.0.0.1:18765/",
                    "http://127.0.0.1:8765/","http://127.0.0.1:18765@evil.test/",
                    "http://user@127.0.0.1:18765/","http://127.0.0.1.evil.test:18765/",
                    "file:///tmp/x","javascript:alert(1)","data:text/html,x",
                    "http://127.0.0.1:18765/\n","//127.0.0.1:18765/"):
            self.assertFalse(p.local_url(url,18765),url)

    def test_cookie_exact_format(self):
        token="a"*43
        session=SimpleNamespace(port=18765,_cookie="studio_session_18765="+token)
        self.assertEqual(p.cookie_parts(session),("http://127.0.0.1:18765","studio_session_18765",token))
        for cookie in ("studio_session_8765="+token,"studio_session_18765=bad",
                       "studio_session_18765="+token+"; another=bad","other="+token):
            with self.assertRaises(ValueError):
                p.cookie_parts(SimpleNamespace(port=18765,_cookie=cookie))
        for port in (0,-1,65536,True,"18765"):
            with self.assertRaises(ValueError):
                p.origin(port)

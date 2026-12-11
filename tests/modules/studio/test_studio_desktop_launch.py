"""Contrat du lanceur desktop, sans exécutable Windows ni données réelles."""
import io
import os
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from types import SimpleNamespace
from ai_studio.studio import desktop_launch as launch


class Config:
    def get(self,*_,default=None):
        return default


class Pipe(io.BytesIO):
    def close(self):
        if not self.closed:
            self.payload=self.getvalue()
        super().close()


class DesktopLaunchTest(unittest.TestCase):
    def setUp(self):
        self.cfg=Config()
        self.server=SimpleNamespace(server_port=18765)
        self.start=Mock(return_value=self.server)
        self.stop=Mock()
        self.emit=Mock()
        self.child=Mock()
        self.child.stdin=Pipe()
        self.child.wait.return_value=0
        self.link="http://127.0.0.1:18765/?cle="+"a"*43

    def execute(self):
        return launch.run(self.cfg,18765,self.start,self.stop,self.emit)

    def test_preflight_refusal_no_server(self):
        with patch.object(launch.sys,"platform","linux"):
            with self.assertRaisesRegex(RuntimeError,"Windows"):
                self.execute()
        self.start.assert_not_called()
        self.stop.assert_not_called()

    def test_pipe_only_and_shutdown(self):
        with patch.object(launch,"preflight",return_value=launch.EXE), \
             patch.object(launch.auth,"login_url",return_value=self.link), \
             patch.dict(os.environ,{"OPENAI_API_KEY":"secret-test"}), \
             patch.object(launch.subprocess,"Popen",return_value=self.child) as popen:
            self.execute()
        self.start.assert_called_once_with(self.cfg,18765,False)
        args,kw=popen.call_args
        self.assertEqual(args[0],[str(launch.EXE),"--launch-stdin"])
        self.assertFalse(kw["shell"])
        self.assertEqual(kw["stdin"],launch.subprocess.PIPE)
        self.assertNotIn("OPENAI_API_KEY",kw["env"])
        self.assertEqual(self.child.stdin.payload,self.link.encode("ascii"))
        self.assertNotIn(self.link,str(popen.call_args)+str(self.emit.call_args_list))
        self.stop.assert_called_once_with(self.server)

    def test_spawn_failure_stops_server(self):
        with patch.object(launch,"preflight",return_value=launch.EXE), \
             patch.object(launch.auth,"login_url",return_value=self.link), \
             patch.object(launch.subprocess,"Popen",side_effect=OSError("internal")):
            with self.assertRaisesRegex(RuntimeError,"Démarrage"):
                self.execute()
        self.stop.assert_called_once_with(self.server)

    def test_child_failure_and_interrupt(self):
        for result in (1,KeyboardInterrupt()):
            with self.subTest(result=result):
                self.stop.reset_mock()
                self.child.stdin=Pipe()
                self.child.wait.side_effect=[result]
                with patch.object(launch,"preflight",return_value=launch.EXE), \
                     patch.object(launch.auth,"login_url",return_value=self.link), \
                     patch.object(launch.subprocess,"Popen",return_value=self.child):
                    if result==1:
                        with self.assertRaisesRegex(RuntimeError,"code 1"):
                            self.execute()
                    else:
                        self.execute()
                self.stop.assert_called_once_with(self.server)

    def test_divergent_port_refused(self):
        with patch.object(launch,"preflight",return_value=launch.EXE), \
             patch.object(launch.auth,"login_url",return_value=self.link.replace("18765","8765")), \
             patch.object(launch.subprocess,"Popen") as popen:
            with self.assertRaisesRegex(RuntimeError,"divergent"):
                self.execute()
        popen.assert_not_called()
        self.stop.assert_called_once_with(self.server)

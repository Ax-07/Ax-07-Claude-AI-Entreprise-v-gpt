"""Cycle de vie des processus FFmpeg du montage : arrêt confirmé ou refus explicite, superviseur Windows."""
import io
import subprocess
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

from ai_studio.studio.render import process, process_child


class FakeProc:
    def __init__(self, running=True, wait_effects=()):
        self.running = running
        self.wait_effects = list(wait_effects)
        self.calls = []

    def poll(self):
        return None if self.running else 0

    def terminate(self):
        self.calls.append("terminate")

    def kill(self):
        self.calls.append("kill")

    def wait(self, timeout=None):
        self.calls.append(("wait", timeout))
        if self.wait_effects:
            effect = self.wait_effects.pop(0)
            if effect is not None:
                raise effect
        self.running = False
        return 0


class StopDirectTest(unittest.TestCase):
    def test_processus_actif_arrete_poliment(self):
        proc = FakeProc()
        process._stop_direct(proc)
        self.assertEqual(proc.calls, ["terminate", ("wait", 5)])

    def test_processus_sourd_tue_apres_delai(self):
        proc = FakeProc(wait_effects=[subprocess.TimeoutExpired("ffmpeg", 5), None])
        process._stop_direct(proc)
        self.assertEqual(proc.calls, ["terminate", ("wait", 5), "kill", ("wait", 10)])

    def test_processus_termine_seulement_recolte(self):
        proc = FakeProc(running=False)
        process._stop_direct(proc)
        self.assertEqual(proc.calls, [("wait", 1)])

    def test_arret_non_confirme_jamais_considere_comme_reussi(self):
        for effects in ([subprocess.TimeoutExpired("ffmpeg", 5), subprocess.TimeoutExpired("ffmpeg", 10)],
                        [OSError("accès refusé")]):
            with self.subTest(effects=effects), self.assertRaises(process.ProcessUnconfirmed):
                process._stop_direct(FakeProc(wait_effects=effects))

    def test_processus_reel_arrete_a_la_sortie_du_contexte(self):
        with process.managed_process([sys.executable, "-c", "import time; time.sleep(30)"],
                                     subprocess.DEVNULL, subprocess.DEVNULL) as proc:
            self.assertIsNone(proc.poll())
        self.assertIsNotNone(proc.poll())


class ProcessChildTest(unittest.TestCase):
    def run_child(self, argv, signal):
        stdin = SimpleNamespace(buffer=io.BytesIO(signal))
        with mock.patch.object(sys, "argv", argv), mock.patch.object(sys, "stdin", stdin), \
                mock.patch.object(subprocess, "call", return_value=7) as call:
            return process_child.main(), call

    def test_rien_n_est_lance_sans_signal_de_demarrage(self):
        for argv, signal in ((["process_child.py", "ffmpeg"], b""), (["process_child.py", "ffmpeg"], b"0"),
                             (["process_child.py"], b"1")):
            with self.subTest(argv=argv, signal=signal):
                code, call = self.run_child(argv, signal)
                self.assertEqual(code, 2)
                call.assert_not_called()

    def test_descendant_lance_apres_le_signal_sans_stdin(self):
        code, call = self.run_child(["process_child.py", "ffmpeg", "-version"], b"1")
        self.assertEqual(code, 7)
        call.assert_called_once_with(["ffmpeg", "-version"], stdin=subprocess.DEVNULL)


if __name__ == "__main__":
    unittest.main()

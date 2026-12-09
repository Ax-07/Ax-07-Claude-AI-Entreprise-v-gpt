"""Contrats PCM et demandes vidéo du POC 02, sans moteur MLT ni Qt."""
import importlib.util
from array import array
from concurrent.futures import Future
import math
from pathlib import Path
import tempfile
import unittest
import wave
from unittest.mock import Mock, patch

SCRIPT = Path(__file__).resolve().parents[3] / "outils/parcours/studio_native_multipiste.py"
spec = importlib.util.spec_from_file_location("studio_native_multipiste", SCRIPT)
poc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(poc)


def fixture(second=True, outside=False):
    pcm = array("h")
    for i in range(poc.TOTAL * poc.SAMPLES):
        t = i / poc.RATE
        v = 3000 * math.sin(2 * math.pi * 440 * t)
        if second and (outside or 2 <= t < 4):
            v += 3000 * math.sin(2 * math.pi * 880 * t)
        n = round(v)
        pcm.extend((n, n))
    return pcm


class MultipistePcmTest(unittest.TestCase):
    def test_mix_and_peaks(self):
        pcm = fixture()
        report = poc.verify_audio(pcm)
        self.assertEqual(report["frequency_hz"], [440, 880])
        self.assertEqual(report["pcm_frames"], 288000)
        self.assertLess(report["before"][1], .005)
        self.assertGreater(report["during"][1], .025)
        self.assertGreater(poc.peak_at(pcm, 90), poc.peak_at(pcm, 0))

    def test_reject_missing_or_out_of_range_second_track(self):
        for pcm in (fixture(second=False), fixture(outside=True)):
            with self.assertRaises(RuntimeError):
                poc.verify_audio(pcm)

    def test_wav_validation(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "short.wav"
            with wave.open(str(path), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(48000)
                w.writeframes(b"\0" * 400)
            with self.assertRaises(RuntimeError):
                poc.read_pcm(path)


class PendingFrameTest(unittest.TestCase):
    def test_completion_checks_future_not_generation(self):
        future = Future()
        request = poc.PendingFrame(90, 3, future)
        self.assertFalse(request.ready())
        future.set_result(b"rgb")
        self.assertTrue(request.ready())
        self.assertEqual(request.future.result(), b"rgb")
        self.assertTrue(request.matches(3, 90, False))

    def test_seek_invalidates_old_generation_even_during_playback(self):
        request = poc.PendingFrame(90, 3, Future())
        self.assertFalse(request.matches(4, 90, True))
        self.assertFalse(request.matches(4, 90, False))
        self.assertFalse(request.matches(3, 91, False))
        self.assertTrue(request.matches(3, 91, True))

    def test_failed_future_is_completed_and_propagates_error(self):
        future = Future()
        request = poc.PendingFrame(10, 0, future)
        future.set_exception(RuntimeError("decode failed"))
        self.assertTrue(request.ready())
        with self.assertRaisesRegex(RuntimeError, "decode failed"):
            request.future.result()


class PcmClockTest(unittest.TestCase):
    def test_seek_offsets_are_exact_stereo_int16(self):
        self.assertEqual(poc.pcm_offset(0), 0)
        self.assertEqual(poc.pcm_offset(90), 576000)
        self.assertEqual(poc.pcm_offset(179), 1145600)
        for pos in (-1, 180):
            with self.assertRaises(ValueError):
                poc.pcm_offset(pos)

    def test_audio_clock_is_relative_to_seek_and_bounded(self):
        self.assertEqual(poc.audio_clock_frame(90, 0), 90)
        self.assertEqual(poc.audio_clock_frame(90, 100000), 93)
        self.assertEqual(poc.audio_clock_frame(90, -1000), 90)
        self.assertEqual(poc.audio_clock_frame(90, 4000000), 179)


class FrameCacheTest(unittest.TestCase):
    def test_capacity_and_lru(self):
        cache = poc.FrameCache(12)
        for i in range(12):
            cache.put(i, bytes([i]))
        self.assertEqual(cache.get(0), b"\0")
        cache.put(12, b"new")
        self.assertIsNone(cache.get(1))
        self.assertEqual(len(cache.frames), 12)

    def test_prefetch_and_never_select_future(self):
        cache = poc.FrameCache()
        for i in (0, 1, 3, 5, 179):
            cache.put(i, b"rgb")
        self.assertEqual(cache.missing(0, 8), 2)
        self.assertEqual(cache.latest(0, 4), 3)
        self.assertIsNone(cache.latest(6, 8))
        self.assertIsNone(cache.missing(179, 8))

    def test_p95(self):
        self.assertIsNone(poc.p95([]))
        self.assertEqual(poc.p95(list(range(1, 101))), 95)


class ExplicitFrameAccessTest(unittest.TestCase):
    def test_every_request_seeks_even_when_contiguous(self):
        graph = poc.Graph.__new__(poc.Graph)
        graph.mlt = Mock()
        graph.video = Mock()
        frame = graph.video.get_frame.return_value
        frame.is_valid.return_value = True
        frame.get_image.return_value = b"abc"
        with patch.object(poc, "WIDTH", 1), patch.object(poc, "HEIGHT", 1):
            for pos in (58, 59, 60, 59, 0):
                self.assertEqual(graph.frame(pos), b"abc")
        self.assertEqual([c.args[0] for c in graph.video.seek.call_args_list],
                         [58, 59, 60, 59, 0])

    def test_benchmark_checks_all_positions_in_two_orders(self):
        graph = poc.Graph.__new__(poc.Graph)
        graph.proxies = True
        graph.check_video = Mock(return_value=[0, 59, 60, 75, 119, 120, 179])
        graph.frame = Mock(side_effect=lambda pos: pos.to_bytes(2, "little"))
        report = graph.benchmark()
        self.assertEqual(report["frame_identity_checks"], 180)
        self.assertEqual(report["frame_access"], "explicit_seek")
        self.assertEqual(graph.frame.call_count, 100 + 180 + 180)

    def test_benchmark_rejects_order_dependent_frame(self):
        graph = poc.Graph.__new__(poc.Graph)
        graph.proxies = True
        graph.check_video = Mock(return_value=[59])
        count = 0
        def read(pos):
            nonlocal count
            count += 1
            return bytes([pos, int(count > 280 and pos == 59)])
        graph.frame = Mock(side_effect=read)
        with self.assertRaisesRegex(RuntimeError, "Image 59 différente"):
            graph.benchmark()

"""POC 02 : composition MLT, mixage PCM préparé et aperçu Qt Quick isolés."""
from __future__ import annotations

import argparse
from array import array
from collections import OrderedDict
from concurrent.futures import Future, ThreadPoolExecutor
import gc
import hashlib
import json
import math
from pathlib import Path
import random
import runpy
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import wave
from typing import NamedTuple

FPS, TOTAL, RATE = 30, 180, 48000
WIDTH, HEIGHT = 960, 540
OVERLAY_START, OVERLAY_END = 60, 120
SAMPLES = RATE // FPS
CACHE_FRAMES = 24
LOOKAHEAD = 12
PREBUFFER = 8


def generate(folder, proxies=True):
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    def run(*args):
        subprocess.run([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", *args],
                       check=True, timeout=90, stdin=subprocess.DEVNULL)
    for name, source in (("base", "testsrc2=size=1920x1080:rate=30"),
                         ("overlay", "color=c=blue:s=1920x1080:r=30")):
        run("-f", "lavfi", "-i", source, "-frames:v", str(TOTAL), "-an",
            "-c:v", "libx264", "-preset", "ultrafast", "-g", "30",
            "-pix_fmt", "yuv420p", "-threads", "2", str(folder / (name + ".mp4")))
    if proxies:
        for name in ("base", "overlay"):
            run("-i", str(folder / (name + ".mp4")), "-an", "-vf", "scale=960:540",
                "-c:v", "libx264", "-preset", "ultrafast", "-g", "1",
                "-crf", "18", "-pix_fmt", "yuv420p", "-threads", "2",
                str(folder / (name + "-proxy.mp4")))
    for name, frequency in (("a", 440), ("b", 880)):
        run("-f", "lavfi", "-i", f"sine=frequency={frequency}:sample_rate={RATE}:duration=6",
            "-ac", "2", "-c:a", "pcm_s16le", str(folder / (name + ".wav")))


def read_pcm(path):
    with wave.open(str(path), "rb") as wav:
        if (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) != (RATE, 2, 2):
            raise RuntimeError("Format PCM inattendu")
        count = wav.getnframes()
        if abs(count - TOTAL * SAMPLES) > SAMPLES:
            raise RuntimeError(f"Durée PCM inattendue : {count} échantillons")
        pcm = array("h", wav.readframes(count))
    if sys.byteorder != "little":
        pcm.byteswap()
    return pcm


def pcm_offset(frame):
    """Octet du premier échantillon stéréo Int16 de l'image demandée."""
    if not 0 <= frame < TOTAL:
        raise ValueError("Position PCM hors timeline")
    return frame * SAMPLES * 4


def audio_clock_frame(origin, processed_us):
    return min(TOTAL - 1, origin + max(0, processed_us) * FPS // 1_000_000)


def peak_at(pcm, frame):
    start = frame * SAMPLES * 2
    chunk = pcm[start:start + SAMPLES * 2]
    return max((abs(s) for s in chunk), default=0) / 32768


def tone(pcm, frequency, start_frame, frames=15):
    first = start_frame * SAMPLES * 2
    samples = pcm[first:first + frames * SAMPLES * 2:2]
    if not samples:
        return 0.0
    phase = 2 * math.pi * frequency / RATE
    sine = sum(v * math.sin(i * phase) for i, v in enumerate(samples))
    cosine = sum(v * math.cos(i * phase) for i, v in enumerate(samples))
    return 2 * math.hypot(sine, cosine) / (len(samples) * 32768)


def verify_audio(pcm):
    # La seconde piste est silencieuse avant 2s et après 4s.
    before, during, after = [
        [round(tone(pcm, f, frame), 5) for f in (440, 880)]
        for frame in (15, 75, 135)
    ]
    if not (before[0] > .025 and before[1] < .005
            and during[0] > .025 and during[1] > .025
            and after[0] > .025 and after[1] < .005):
        raise RuntimeError(f"Mixage MLT non conforme : {before}, {during}, {after}")
    if max(map(abs, pcm)) >= 32767:
        raise RuntimeError("Mixage écrêté")
    return {"before": before, "during": during, "after": after,
            "frequency_hz": [440, 880], "pcm_frames": len(pcm) // 2}


class Graph:
    """Toutes les opérations MLT sont exécutées sur un seul thread propriétaire."""

    def __init__(self, mlt, folder, proxies=True):
        self.mlt, self.folder = mlt, folder
        self.proxies = proxies
        self.repo = mlt.Factory().init(None)
        p = self.profile = mlt.Profile()
        p.set_explicit(1)
        p.set_width(WIDTH)
        p.set_height(HEIGHT)
        p.set_frame_rate(FPS, 1)
        p.set_progressive(1)
        p.set_sample_aspect(1, 1)
        p.set_display_aspect(16, 9)
        p.set_colorspace(709)
        self.refs = []
        self.video = mlt.Tractor(p)
        self.base_name = "base-proxy.mp4" if proxies else "base.mp4"
        top_name = "overlay-proxy.mp4" if proxies else "overlay.mp4"
        base = self.track(self.base_name, 0, TOTAL, 0)
        top = self.track(top_name, OVERLAY_START, OVERLAY_END - OVERLAY_START, TOTAL - OVERLAY_END)
        self.set_track(self.video, base, 0, 2)
        self.set_track(self.video, top, 1, 2)
        affine = self.transition("affine")
        affine.set("rect", "576 54 336 189 1")
        affine.set("distort", 0)
        affine.set("fill", 1)
        affine.set("halign", "left")
        affine.set("valign", "top")
        self.video.plant_transition(affine, 0, 1)
        self.finish(self.video)
        self.video.set_speed(1)

        # Graphe indépendant pour produire le mix PCM sans accès aux VST.
        self.audio = mlt.Tractor(p)
        a = self.track("a.wav", 0, TOTAL, 0)
        b = self.track("b.wav", OVERLAY_START, OVERLAY_END - OVERLAY_START, TOTAL - OVERLAY_END)
        self.set_track(self.audio, a, 0, 1)
        self.set_track(self.audio, b, 1, 1)
        mix = self.transition("mix")
        mix.set("sum", 1)
        mix.set("always_active", 1)
        self.audio.plant_transition(mix, 0, 1)
        self.finish(self.audio)

    def track(self, name, start, duration, tail):
        mlt, p = self.mlt, self.profile
        source = mlt.Producer(p, (self.folder / name).as_posix())
        if not source.is_valid() or source.get_length() < duration:
            raise RuntimeError(f"Source MLT indisponible : {name}")
        playlist = mlt.Playlist(p)
        if start:
            playlist.blank(start - 1)
        if playlist.append(source, 0, duration - 1):
            raise RuntimeError("Ajout MLT refusé")
        if tail:
            playlist.blank(tail - 1)
        if playlist.get_length() != TOTAL:
            raise RuntimeError("Durée de piste incorrecte")
        self.refs.extend((source, playlist))
        return playlist

    def set_track(self, tractor, playlist, index, hide):
        playlist.set("hide", hide)  # 1 = vidéo masquée, 2 = audio masqué
        if tractor.set_track(playlist, index):
            raise RuntimeError("Piste MLT refusée")

    def transition(self, name):
        transition = self.mlt.Transition(self.profile, name)
        if not transition.is_valid():
            raise RuntimeError(f"Service MLT absent : {name}")
        transition.set_in_and_out(0, TOTAL - 1)
        self.refs.append(transition)
        return transition

    def finish(self, tractor):
        tractor.refresh()
        tractor.set_in_and_out(0, TOTAL - 1)
        if tractor.get_length() != TOTAL:
            raise RuntimeError("Durée du graphe incorrecte")

    def frame(self, pos, service=None):
        if not 0 <= pos < TOTAL:
            raise ValueError("Position hors timeline")
        service = self.video if service is None else service
        # Le chemin sans seek explicite a échoué à l'image 59 sous Windows.
        # Ne jamais supposer que le curseur interne du graphe a avancé.
        service.seek(pos)
        frame = service.get_frame()
        if not frame or not frame.is_valid():
            raise RuntimeError("Image MLT indisponible")
        raw = bytes(frame.get_image(self.mlt.mlt_image_rgb, WIDTH, HEIGHT))
        if len(raw) != WIDTH * HEIGHT * 3:
            raise RuntimeError("Taille RGB incorrecte")
        return raw

    def render_audio(self):
        path = self.folder / "mix.wav"
        consumer = self.mlt.Consumer(self.profile, "avformat", path.as_posix())
        if not consumer.is_valid():
            raise RuntimeError("Consumer avformat indisponible")
        for key, value in (("f", "wav"), ("acodec", "pcm_s16le"), ("vn", 1),
                           ("frequency", RATE), ("channels", 2), ("real_time", -1),
                           ("terminate_on_pause", 1)):
            consumer.set(key, value)
        self.audio.seek(0)
        self.audio.set_speed(1)
        if consumer.connect(self.audio) or consumer.start():
            raise RuntimeError("Démarrage du mixage impossible")
        deadline = time.monotonic() + 30
        try:
            while not consumer.is_stopped():
                if time.monotonic() >= deadline:
                    raise RuntimeError("Délai de mixage dépassé")
                time.sleep(.02)
        finally:
            consumer.stop()
        del consumer
        pcm = read_pcm(path)
        verify_audio(pcm)
        return pcm

    def check_video(self):
        ref = self.mlt.Producer(self.profile, (self.folder / self.base_name).as_posix())
        if not ref.is_valid():
            raise RuntimeError("Référence vidéo invalide")
        positions = [0, 59, 60, 75, 119, 120, 179]
        def pixel(raw, x, y):
            k = (y * WIDTH + x) * 3
            return raw[k:k+3]
        for pos in positions:
            actual, base = self.frame(pos), self.frame(pos, ref)
            # Vérifier la piste de fond et l'apparition/disparition du rectangle bleu.
            outside = pixel(actual, 100, 440)
            expected = pixel(base, 100, 440)
            if max(abs(x-y) for x, y in zip(outside, expected)) > 20:
                raise RuntimeError(f"Fond vidéo différent à l'image {pos}")
            inside = pixel(actual, 720, 140)
            if OVERLAY_START <= pos < OVERLAY_END:
                if not (inside[2] > 170 and inside[0] < 65 and inside[1] < 65):
                    raise RuntimeError(f"Superposition absente à l'image {pos}: {list(inside)}")
            elif max(abs(x-y) for x,y in zip(inside, pixel(base, 720, 140))) > 20:
                raise RuntimeError(f"Superposition hors intervalle à l'image {pos}")
        return positions

    def benchmark(self):
        positions = self.check_video()
        rng = random.Random(42)
        samples = []
        for _ in range(100):
            pos = rng.randrange(TOTAL)
            start = time.perf_counter()
            self.frame(pos)
            samples.append((time.perf_counter() - start) * 1000)
        # Deux parcours de toutes les images avec le même chemin que le worker.
        # Les empreintes sont calculées hors du chronométrage de décodage.
        expected = {}
        elapsed = 0.0
        for pos in range(TOTAL):
            start = time.perf_counter()
            raw = self.frame(pos)
            elapsed += time.perf_counter() - start
            expected[pos] = hashlib.sha256(raw).digest()
        order = list(range(TOTAL))
        rng.shuffle(order)
        for pos in order:
            actual = hashlib.sha256(self.frame(pos)).digest()
            if actual != expected[pos]:
                raise RuntimeError(f"Image {pos} différente après seek explicite "
                                   f"(ordre croissant vs aléatoire ; "
                                   f"{expected[pos].hex()[:16]} != {actual.hex()[:16]})")
        return {"source": "H264 1920x1080 CFR 30",
                "media": "proxy H264 960x540 all-intra" if self.proxies else "original H264 1080p",
                "preview": [WIDTH, HEIGHT],
                "verified_video_frames": positions, "seek_samples": 100,
                "seek_median_ms": round(statistics.median(samples), 3),
                "seek_p95_ms": round(sorted(samples)[94], 3),
                "seek_each_frame_fps": round(TOTAL / elapsed, 2),
                "decode_composite_rgb_fps": round(TOTAL / elapsed, 2),
                "frame_identity_checks": TOTAL,
                "frame_access": "explicit_seek"}


class PendingFrame(NamedTuple):
    position: int
    generation: int
    future: Future

    def ready(self):
        return self.future.done()

    def matches(self, generation, desired, playing):
        return self.generation == generation and (playing or self.position == desired)


class FrameCache:
    """LRU d'images RGB immuables, utilisé uniquement sur le thread GUI."""

    def __init__(self, capacity=CACHE_FRAMES):
        if capacity < LOOKAHEAD:
            raise ValueError("Capacité inférieure à la fenêtre de prélecture")
        self.capacity = capacity
        self.frames = OrderedDict()

    def put(self, pos, raw):
        self.frames[pos] = raw
        self.frames.move_to_end(pos)
        while len(self.frames) > self.capacity:
            self.frames.popitem(last=False)

    def get(self, pos):
        if pos not in self.frames:
            return None
        self.frames.move_to_end(pos)
        return self.frames[pos]

    def missing(self, pos, count):
        return next((i for i in range(pos, min(TOTAL, pos + count))
                     if i not in self.frames), None)

    def latest(self, lower, upper):
        return max((i for i in self.frames if lower <= i <= upper), default=None)


def p95(values):
    return round(sorted(values)[math.ceil(.95 * len(values)) - 1], 3) if values else None


class Worker:
    """Une seule demande vidéo en vol, graphe créé et détruit sur le worker."""

    def __init__(self, mlt, folder, proxies=True):
        self.proxies = proxies
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mlt-poc")
        self.graph = None
        try:
            self.pcm = self.pool.submit(self.setup, mlt, folder).result()
        except BaseException:
            self.close()
            raise

    def setup(self, mlt, folder):
        self.graph = Graph(mlt, folder, self.proxies)
        self.graph.check_video()
        return self.graph.render_audio()

    def request(self, pos):
        return self.pool.submit(self.graph.frame, pos)

    def close(self):
        def release():
            self.graph = None
            gc.collect()
        try:
            self.pool.submit(release).result()
        finally:
            self.pool.shutdown(wait=True, cancel_futures=True)


def gui(worker, folder, smoke, playback_check=False):
    from PySide6.QtCore import QByteArray, QBuffer, QIODevice, QObject, Property, QTimer, QUrl, Signal, Slot, Qt
    from PySide6.QtGui import QGuiApplication, QImage
    from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices, QtAudio
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickImageProvider
    from PySide6.QtQuickControls2 import QQuickStyle
    from shiboken6 import delete

    class Provider(QQuickImageProvider):
        def __init__(self):
            super().__init__(QQuickImageProvider.ImageType.Image)
            self.image = QImage()

        def requestImage(self, identifier, size, requested):
            if size is not None:
                size.setWidth(self.image.width())
                size.setHeight(self.image.height())
            return self.image

    class Bridge(QObject):
        changed = Signal()

        def __init__(self, provider):
            super().__init__()
            self.provider = provider
            self.pos = self.desired = self.serial = 0
            self.generation = 0
            self.pending = None
            self.cache = FrameCache()
            self.preparing = False
            self.peaks = [peak_at(worker.pcm, i) for i in range(TOTAL)]
            self.decode_ms = []
            self.tick_gaps = []
            self.last_tick = None
            self.request_start = 0.0
            self.played_positions = set()
            self.play_start = None
            self.play_end = None
            self.play_wall_start = None
            self.play_cpu_start = None
            self.play_wall_ms = None
            self.buffer_started = None
            self.startup_buffer_ms = None
            self.play_cpu_ms = None
            self.completed_playback = False
            self.playing_now = False
            self.error = ""
            self.delivered = self.skipped = 0
            self.drifts = []
            self.level = 0.0
            self.audio_origin = 0
            self.audio_elapsed_us = 0
            self.audio_format = QAudioFormat()
            self.audio_format.setSampleRate(RATE)
            self.audio_format.setChannelCount(2)
            self.audio_format.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            device = QMediaDevices.defaultAudioOutput()
            self.device_available = not device.isNull()
            self.format_supported = self.device_available and device.isFormatSupported(self.audio_format)
            self.buffer = QBuffer(self)
            self.buffer.setData(QByteArray(worker.pcm.tobytes()))
            if not self.buffer.open(QIODevice.OpenModeFlag.ReadOnly):
                raise RuntimeError("Ouverture du tampon PCM impossible")
            self.sink = None
            if self.format_supported:
                self.sink = QAudioSink(device, self.audio_format, self)
                self.sink.setVolume(0.0 if smoke or playback_check else .18)
                self.sink.setBufferSize(RATE * 4 // 10)
            self.audio_problem = ("" if self.format_supported else
                                  "Sortie audio absente" if not self.device_available else
                                  "Sortie incompatible PCM 48 kHz stéréo Int16")
            self.timer = QTimer(self)
            self.timer.setTimerType(Qt.TimerType.PreciseTimer)
            self.timer.setInterval(5)
            self.timer.timeout.connect(self.tick)
            self.timer.start()

        @Property(int, notify=changed)
        def frameIndex(self):
            return self.pos

        @Property(int, notify=changed)
        def revision(self):
            return self.serial

        @Property(bool, notify=changed)
        def playing(self):
            return self.playing_now or self.preparing

        @Property(float, notify=changed)
        def peak(self):
            return self.level

        @Property(bool, notify=changed)
        def ready(self):
            return self.serial > 0 and not self.error and self.sink is not None

        @Property(str, notify=changed)
        def status(self):
            if self.preparing:
                return "Préchargement des images…"
            return self.error or self.audio_problem or (f"Images livrées : {self.delivered} | Sauts : {self.skipped} | Cache : {len(self.cache.frames)}/{CACHE_FRAMES}" +
                                  (f" | Écart position audio / image : {self.drifts[-1]:.0f} ms"
                                   if self.drifts else " | Prêt si audio chargé"))

        @Property("QVariantList", constant=True)
        def waveform(self):
            return self.peaks

        @Property(str, constant=True)
        def mediaMode(self):
            return "Proxy 540p all-intra" if worker.proxies else "Original 1080p"

        def halt_audio(self):
            self.preparing = False
            self.playing_now = False
            if self.sink is not None:
                self.sink.reset()

        def audio_position_ms(self):
            return self.audio_origin * 1000 / FPS + self.audio_elapsed_us / 1000

        def start_audio(self):
            if not self.ready:
                return
            self.halt_audio()
            if self.desired == TOTAL - 1:
                self.desired = 0
            self.preparing = True
            self.buffer_started = time.perf_counter()
            self.generation += 1

        def begin_buffered_audio(self):
            self.preparing = False
            self.startup_buffer_ms = (time.perf_counter() - self.buffer_started) * 1000
            self.audio_origin = self.desired
            self.audio_elapsed_us = 0
            if not self.buffer.seek(pcm_offset(self.audio_origin)):
                raise RuntimeError("Recherche PCM impossible")
            self.sink.start(self.buffer)
            if self.sink.error() != QtAudio.Error.NoError:
                raise RuntimeError("Ouverture audio : " + self.sink.error().name)
            self.play_start = self.desired
            self.play_end = None
            self.completed_playback = False
            self.played_positions = {self.pos} if self.serial and self.pos == self.desired else set()
            self.skipped = 0
            self.drifts = []
            self.tick_gaps = []
            self.last_tick = None
            self.play_wall_start = time.perf_counter()
            self.play_cpu_start = time.process_time()
            self.play_wall_ms = self.play_cpu_ms = None
            self.playing_now = True
            self.changed.emit()

        def finish_play(self, end, complete=False):
            self.play_end = end
            self.completed_playback = complete
            if self.play_wall_start is not None:
                self.play_wall_ms = (time.perf_counter() - self.play_wall_start) * 1000
                self.play_cpu_ms = (time.process_time() - self.play_cpu_start) * 1000
            self.halt_audio()

        def performance(self):
            expected = (self.play_end - self.play_start + 1
                        if self.play_start is not None and self.play_end is not None else None)
            covered = (sum(self.play_start <= i <= self.play_end for i in self.played_positions)
                       if expected is not None else None)
            drift = p95(self.drifts)
            quality = (bool(expected and covered is not None and (expected - covered) / expected < .01
                            and drift is not None and drift <= 33.4 and not self.error)
                       if self.completed_playback else None)
            return {"completed_playback": self.completed_playback,
                    "fluidity_target_met": quality,
                    "startup_buffer_ms": round(self.startup_buffer_ms, 2) if self.startup_buffer_ms is not None else None,
                    "expected_playback_frames": expected, "covered_playback_frames": covered,
                    "missed_playback_frames": expected - covered if expected is not None else None,
                    "missed_playback_pct": round(100 * (expected - covered) / expected, 3) if expected else None,
                    "audio_position_delta_p95_ms": drift,
                    "worker_request_p95_ms": p95(self.decode_ms),
                    "gui_tick_gap_p95_ms": p95(self.tick_gaps),
                    "play_wall_ms": round(self.play_wall_ms, 2) if self.play_wall_ms is not None else None,
                    "process_cpu_ms": round(self.play_cpu_ms, 2) if self.play_cpu_ms is not None else None,
                    "cache_rgb_limit_mib": round(CACHE_FRAMES * WIDTH * HEIGHT * 3 / 1048576, 2),
                    "scope": "provider deliveries and software audio clock; not actual screen presentation or physical sync"}

        def fail(self, exc):
            self.error = str(exc)
            self.timer.stop()
            self.halt_audio()
            self.changed.emit()

        @Slot(int)
        def seek(self, pos):
            self.generation += 1
            if self.playing_now:
                self.finish_play(self.desired)
            self.halt_audio()
            self.desired = max(0, min(TOTAL - 1, pos))
            self.changed.emit()

        @Slot()
        def toggle(self):
            if not self.ready:
                return
            try:
                if self.preparing:
                    self.halt_audio()
                    self.generation += 1
                elif self.playing_now:
                    self.audio_elapsed_us = self.sink.processedUSecs()
                    self.desired = audio_clock_frame(self.audio_origin, self.audio_elapsed_us)
                    self.finish_play(self.desired)
                    self.generation += 1
                else:
                    self.start_audio()
                self.changed.emit()
            except Exception as exc:
                self.fail(exc)

        def present(self, pos, raw):
            image = QImage(raw, WIDTH, HEIGHT, WIDTH * 3, QImage.Format.Format_RGB888).copy()
            if image.isNull():
                raise RuntimeError("Image Qt invalide")
            if self.playing_now:
                self.skipped += max(0, pos - self.pos - 1)
                self.drifts.append(abs(self.audio_position_ms() - pos * 1000 / FPS))
                self.played_positions.add(pos)
            self.provider.image = image
            self.pos = pos
            self.serial += 1
            self.delivered += 1
            self.level = self.peaks[pos]
            self.changed.emit()

        def tick(self):
            if self.error:
                return
            try:
                now = time.perf_counter()
                if self.playing_now:
                    if self.last_tick is not None:
                        self.tick_gaps.append((now - self.last_tick) * 1000)
                    self.last_tick = now
                if self.pending is not None and self.pending.ready():
                    pending = self.pending
                    self.pending = None
                    raw = pending.future.result()
                    self.decode_ms.append((now - self.request_start) * 1000)
                    # Le montage est fixe : un résultat d'un seek précédent peut
                    # rester en cache, mais seul l'index demandé peut être affiché.
                    self.cache.put(pending.position, raw)
                if self.playing_now:
                    if self.sink.error() != QtAudio.Error.NoError:
                        raise RuntimeError("Sortie audio : " + self.sink.error().name)
                    self.audio_elapsed_us = self.sink.processedUSecs()
                    self.desired = audio_clock_frame(self.audio_origin, self.audio_elapsed_us)
                    if self.sink.state() == QtAudio.State.IdleState and self.buffer.atEnd():
                        self.desired = TOTAL - 1
                        raw = self.cache.get(self.desired)
                        if raw is not None and self.pos != self.desired:
                            self.present(self.desired, raw)
                        self.finish_play(TOTAL - 1, complete=True)
                        self.changed.emit()
                    elif self.sink.state() == QtAudio.State.StoppedState:
                        raise RuntimeError("Sortie audio arrêtée prématurément")
                # Ne jamais afficher une image future ou revenir en arrière en lecture.
                pos = (self.cache.latest(self.pos + 1, self.desired)
                       if self.playing_now and self.pos >= self.audio_origin else self.desired)
                if pos is not None and (not self.serial or pos != self.pos):
                    raw = self.cache.get(pos)
                    if raw is not None:
                        self.present(pos, raw)
                if self.preparing and self.pos == self.desired and self.cache.missing(self.desired, PREBUFFER) is None:
                    self.begin_buffered_audio()
                if self.pending is None:
                    count = LOOKAHEAD if self.playing_now or self.preparing else PREBUFFER
                    target = self.cache.missing(self.desired, count)
                    if target is not None:
                        self.request_start = time.perf_counter()
                        self.pending = PendingFrame(target, self.generation, worker.request(target))
            except Exception as exc:
                self.fail(f"Lecture audio/vidéo : {exc}")

        def stop(self):
            self.timer.stop()
            if self.playing_now:
                self.finish_play(self.desired)
            self.halt_audio()
            self.buffer.close()

    app = QGuiApplication([sys.argv[0]])
    QQuickStyle.setStyle("Basic")
    engine = QQmlApplicationEngine()
    provider = Provider()
    bridge = Bridge(provider)
    warnings = []
    def on_warnings(errors):
        warnings.extend(error.toString() for error in errors)
    engine.warnings.connect(on_warnings)
    engine.addImageProvider("preview", provider)
    engine.rootContext().setContextProperty("studio", bridge)
    smoke_result = False
    phase = "first_frame"
    reason = None
    observed = {}
    try:
        engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("StudioMultipiste.qml").resolve())))
        if not engine.rootObjects():
            raise RuntimeError("Chargement QML impossible")
        if smoke or playback_check:
            deadline = time.monotonic() + 25
            def check():
                nonlocal smoke_result, phase, reason
                if bridge.error or time.monotonic() > deadline:
                    reason = bridge.error or "Délai : " + phase
                    app.exit(1)
                    return
                if phase == "first_frame" and bridge.serial:
                    bridge.seek(0 if playback_check else 90)
                    phase = "video_seek"
                elif phase == "video_seek" and bridge.pos == (0 if playback_check else 90):
                    if bridge.audio_problem:
                        reason = bridge.audio_problem
                        app.exit(1)
                        return
                    bridge.toggle()  # Volume nul uniquement pendant le smoke test.
                    phase = "audio_clock"
                elif phase == "audio_clock" and ((playback_check and bridge.completed_playback)
                        or (not playback_check and bridge.audio_elapsed_us >= 100_000 and bridge.pos > 90)):
                    smoke_result = True
                    phase = "complete"
                    app.exit(0)
                    return
                QTimer.singleShot(50, check)
            QTimer.singleShot(50, check)
        code = app.exec()
    finally:
        observed = {
            "phase": phase,
            "video_frame": bridge.pos,
            "images_delivered": bridge.delivered,
            "audio_device_available": bridge.device_available,
            "audio_format_supported": bridge.format_supported,
            "audio_processed_ms": round(bridge.audio_elapsed_us / 1000, 3),
            "audio_state": bridge.sink.state().name if bridge.sink is not None else None,
            "audio_error": bridge.sink.error().name if bridge.sink is not None else None,
        }
        bridge.stop()
        delete(engine)
    if smoke or playback_check:
        ok = code == 0 and smoke_result and not warnings
        print(json.dumps({"qml_smoke": "ok" if ok else "failed",
                          "qml_warning_count": len(warnings), **observed, **bridge.performance(),
                          "media": bridge.mediaMode,
                          "error": reason or bridge.error or (None if smoke_result else "Fermeture avant validation")},
                         ensure_ascii=False))
        return 0 if ok else 1
    print(json.dumps({"delivered": bridge.delivered, "clock_skips": bridge.skipped,
                      "media": bridge.mediaMode, **bridge.performance(),
                      "error": bridge.error or None}, ensure_ascii=False))
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--playback-check", action="store_true", help="Lecture complète muette et mesure")
    parser.add_argument("--original", action="store_true", help="Comparer sans proxy")
    args = parser.parse_args()
    isolate = runpy.run_path(str(Path(__file__).with_name("studio_native_poc.py")))["isolate_audio_plugins"]
    with tempfile.TemporaryDirectory(prefix="studio-native-multi-", ignore_cleanup_errors=True) as temp:
        folder = Path(temp)
        isolate(folder)
        import mlt7 as mlt
        generate(folder, proxies=not args.original)
        worker = Worker(mlt, folder, proxies=not args.original)
        try:
            if args.check:
                report = worker.pool.submit(worker.graph.benchmark).result()
                report["mix"] = verify_audio(worker.pcm)
                report["status"] = "ok"
                report["scope"] = "MLT decode/composition/RGB and offline PCM; no physical AV sync"
                print(json.dumps(report, indent=2))
                return 0
            return gui(worker, folder, args.smoke, args.playback_check)
        finally:
            worker.close()


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ImportError, OSError, subprocess.SubprocessError) as exc:
        print(f"POC 02 non qualifié : {exc}", file=sys.stderr)
        sys.exit(1)

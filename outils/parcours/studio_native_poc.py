"""Prototype MLT / Qt Quick autonome. Fixtures temporaires, aucune API Command HQ."""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
from pathlib import Path
import random
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

WIDTH, HEIGHT, FPS = 640, 360, 30
CLIP_FRAMES = 90
TOTAL = 2 * CLIP_FRAMES
SOURCE_IN = 30


def isolate_audio_plugins(folder: Path) -> None:
    """Pas de découverte des plugins audio tiers dans ce processus expérimental."""
    # UCRT64 : ne corriger le profil par défaut que si le fichier existe.
    if sys.platform=="win32" and not os.environ.get("MLT_PROFILES_PATH"):
        for prefix in (Path(sys.prefix),Path(sys.executable).resolve().parent.parent):
            for sub in ("share/mlt/profiles","share/mlt-7/profiles"):
                profiles=prefix/sub
                if (profiles/"dv_pal").is_file():
                    os.environ["MLT_PROFILES_PATH"]=profiles.as_posix()
                    break
            if os.environ.get("MLT_PROFILES_PATH"):
                break
    empty = folder / "empty-audio-plugins"
    empty.mkdir()
    # MLT 7.42: liste de noms de modules sans extension, séparés par ':'.
    # Le module LADSPA héberge aussi les scanners LV2/VST2.
    denied = [name for name in os.environ.get("MLT_REPOSITORY_DENY", "").split(":") if name]
    if "libmltladspa" not in denied:
        denied.append("libmltladspa")
    os.environ["MLT_REPOSITORY_DENY"] = ":".join(denied)
    # Un chemin explicitement vide de plugins empêche les chemins de recherche par défaut.
    for key in ("VST_PATH", "LADSPA_PATH", "LV2_PATH"):
        os.environ[key] = empty.as_posix()


def fixtures(folder: Path) -> list[Path]:
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent du PATH UCRT64")
    paths = []
    for i, effect in enumerate(("", ",negate")):
        path = folder / f"clip-{i}.mp4"
        command = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
                   "-f", "lavfi", "-i", f"testsrc2=size={WIDTH}x{HEIGHT}:rate={FPS}{effect}",
                   "-frames:v", "120", "-an", "-c:v", "mpeg4", "-g", "30",
                   "-q:v", "3", "-pix_fmt", "yuv420p", "-threads", "2", str(path)]
        subprocess.run(command, check=True, timeout=60, stdin=subprocess.DEVNULL)
        paths.append(path)
    return paths


class Montage:
    """Graphe MLT fixe : deux sources, offsets inclusifs, playlist unique."""

    def __init__(self, mlt, paths):
        self.mlt = mlt
        self.repository = mlt.Factory().init(None)
        self.profile = mlt.Profile()
        p = self.profile
        p.set_explicit(1)
        p.set_width(WIDTH)
        p.set_height(HEIGHT)
        p.set_frame_rate(FPS, 1)
        p.set_progressive(1)
        p.set_sample_aspect(1, 1)
        p.set_display_aspect(16, 9)
        p.set_colorspace(709)
        self.producers = [mlt.Producer(p, path.as_posix()) for path in paths]
        if any(not source.is_valid() or source.get_length() < 120 for source in self.producers):
            raise RuntimeError("MLT ne parvient pas à décoder les fixtures")
        self.playlist = mlt.Playlist(p)
        for source in self.producers:
            self.playlist.append(source, SOURCE_IN, SOURCE_IN + CLIP_FRAMES - 1)
        if self.playlist.get_length() != TOTAL:
            raise RuntimeError("Durée MLT différente des 180 images attendues")

    def read(self, service, index: int) -> bytes:
        service.seek(index)
        frame = service.get_frame()
        if not frame or not frame.is_valid():
            raise RuntimeError(f"Image MLT indisponible : {index}")
        data = bytes(frame.get_image(self.mlt.mlt_image_rgb, WIDTH, HEIGHT))
        if len(data) != WIDTH * HEIGHT * 3:
            raise RuntimeError("Taille RGB inattendue")
        return data

    def frame(self, index: int) -> bytes:
        if not 0 <= index < TOTAL:
            raise ValueError("Position hors timeline")
        return self.read(self.playlist, index)

    def verify(self, paths):
        # Producteurs de référence indépendants : pas de réutilisation des coupes.
        reference = [self.mlt.Producer(self.profile, path.as_posix()) for path in paths]
        boundary = [0, 1, 44, 88, 89, 90, 91, 135, 178, 179]
        observed = []
        for pos in boundary:
            clip, relative = divmod(pos, CLIP_FRAMES)
            actual = self.frame(pos)
            expected = self.read(reference[clip], SOURCE_IN + relative)
            if actual != expected:
                raise RuntimeError(f"Image différente de la source attendue à {pos}")
            observed.append(hashlib.sha256(actual).hexdigest())
        if len(set(observed)) < 3 or observed[4] == observed[5]:
            raise RuntimeError("Fixtures non discriminantes")
        # Mesure du décodage + copie RGB, pas de l'affichage ni du GPU.
        rng = random.Random(42)
        samples = []
        for _ in range(100):
            position = rng.randrange(TOTAL)
            start = time.perf_counter()
            self.frame(position)
            samples.append((time.perf_counter() - start) * 1000)
        start = time.perf_counter()
        for pos in range(TOTAL):
            self.frame(pos)
        elapsed = time.perf_counter() - start
        return {
            "status": "ok",
            "fixture": "mpeg4_cfr_640x360_30fps_silent_two_clips",
            "timeline_frames": TOTAL,
            "cut_frame": CLIP_FRAMES,
            "verified_source_frames": boundary,
            "seek_samples": len(samples),
            "seek_median_ms": round(statistics.median(samples), 3),
            "seek_p95_ms": round(sorted(samples)[94], 3),
            "sequential_seconds": round(elapsed, 3),
            "sequential_frames_per_second": round(TOTAL / elapsed, 2),
            "scope": "MLT seek/decode/RGB copy only; no audio or display measurement",
        }


def gui(montage, smoke=False):
    from PySide6.QtCore import QObject, Property, QTimer, QUrl, Signal, Slot
    from PySide6.QtGui import QGuiApplication, QImage
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuick import QQuickImageProvider
    from PySide6.QtQuickControls2 import QQuickStyle
    from shiboken6 import delete as delete_qt

    class Provider(QQuickImageProvider):
        def __init__(self):
            super().__init__(QQuickImageProvider.ImageType.Image)
            self.image = QImage()

        def requestImage(self, identifier, size, requestedSize):
            # Provider synchrone, image autonome copiée hors de la mémoire MLT.
            if size is not None:
                size.setWidth(self.image.width())
                size.setHeight(self.image.height())
            return self.image

    class Bridge(QObject):
        changed = Signal()

        def __init__(self, provider):
            super().__init__()
            self.provider = provider
            self.position = 0
            self.serial = 0
            self.running = False
            self.message = ""
            self.delivered = 0
            self.skipped = 0
            self.origin = 0
            self.clock = 0.0
            self.timer = QTimer(self)
            self.timer.setInterval(10)
            self.timer.timeout.connect(self.tick)
            self.present(0)

        @Property(int, notify=changed)
        def frameIndex(self):
            return self.position

        @Property(int, notify=changed)
        def revision(self):
            return self.serial

        @Property(bool, notify=changed)
        def playing(self):
            return self.running

        @Property(str, notify=changed)
        def status(self):
            return self.message or f"Images livrées : {self.delivered} | Sauts horloge : {self.skipped}"

        def present(self, position):
            try:
                raw = montage.frame(position)
                image = QImage(raw, WIDTH, HEIGHT, WIDTH * 3, QImage.Format.Format_RGB888).copy()
                if image.isNull():
                    raise RuntimeError("Image Qt invalide")
                self.provider.image = image
                self.position = position
                self.serial += 1
                self.delivered += 1
            except Exception as exc:
                self.message = str(exc)
                self.running = False
                self.timer.stop()
            self.changed.emit()

        @Slot(int)
        def seek(self, position):
            self.timer.stop()
            self.running = False
            self.present(max(0, min(TOTAL - 1, position)))

        @Slot()
        def toggle(self):
            if self.message:
                return
            if self.running:
                self.timer.stop()
                self.running = False
            else:
                if self.position == TOTAL - 1:
                    self.present(0)
                if self.message:
                    return
                self.origin = self.position
                self.clock = time.perf_counter()
                self.running = True
                self.timer.start()
            self.changed.emit()

        def tick(self):
            target = min(TOTAL - 1, self.origin + int((time.perf_counter() - self.clock) * FPS))
            if target > self.position:
                self.skipped += max(0, target - self.position - 1)
                self.present(target)
            if target == TOTAL - 1:
                self.timer.stop()
                self.running = False
                self.changed.emit()

    app = QGuiApplication([sys.argv[0]])
    QQuickStyle.setStyle('Basic')
    engine = QQmlApplicationEngine()
    provider = Provider()
    bridge = Bridge(provider)
    if bridge.message:
        raise RuntimeError(bridge.message)
    engine.addImageProvider("preview", provider)
    engine.rootContext().setContextProperty("studio", bridge)
    warnings = []
    def on_warnings(errors):
        warnings.extend(error.toString() for error in errors)

    engine.warnings.connect(on_warnings)
    result = {"status": "not_run"}
    try:
        engine.load(QUrl.fromLocalFile(str(Path(__file__).with_name("StudioPrototype.qml").resolve())))
        if not engine.rootObjects():
            raise RuntimeError("Chargement QML impossible")
        if smoke:
            def finish():
                bridge.seek(90)
                ok = bridge.frameIndex == 90 and not bridge.message and not provider.image.isNull()
                result["status"] = "ok" if ok else "failed"
                app.exit(0 if ok else 1)
            QTimer.singleShot(500, finish)
        code = app.exec()
    finally:
        bridge.timer.stop()
        # Détruire le moteur et ses objets QML alors que le bridge Python est
        # encore vivant. Le moteur possède aussi le fournisseur d'images.
        delete_qt(engine)
    if smoke:
        ok = code == 0 and result["status"] == "ok" and not warnings
        print(json.dumps({"qml_smoke": "ok" if ok else "failed",
                          "qml_warning_count": len(warnings)}))
        return 0 if ok else 1
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Contrôle des coupes et mesure RGB sans interface")
    mode.add_argument("--smoke", action="store_true", help="Charge QML, cherche image 90 et ferme")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="studio-native-poc-", ignore_cleanup_errors=True) as temp:
        folder = Path(temp)
        isolate_audio_plugins(folder)
        import mlt7 as mlt
        paths = fixtures(folder)
        montage = Montage(mlt, paths)
        try:
            if args.check:
                print(json.dumps(montage.verify(paths), indent=2))
                return 0
            return gui(montage, args.smoke)
        finally:
            # Libérer les handles médias avant suppression du dossier temporaire Windows.
            del montage
            gc.collect()

if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ImportError, OSError, subprocess.SubprocessError) as exc:
        print(f"Prototype non qualifié : {exc}", file=sys.stderr)
        sys.exit(1)

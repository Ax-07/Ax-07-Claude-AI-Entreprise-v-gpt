"""Lot 04B : prévisualisation MLT révisionnée, fixtures uniquement."""
from __future__ import annotations

import argparse
from array import array
from concurrent.futures import ThreadPoolExecutor
import gc
from itertools import chain
import json
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
import time
import wave
import uuid

HERE = Path(__file__).resolve().parent
editor = runpy.run_path(str(HERE / "studio_native_timeline.py"))
multi = runpy.run_path(str(HERE / "studio_native_multipiste.py"))
FRAME, TICKS = editor["FRAME"], editor["TICKS"]
ac = editor["ac"]
TOTAL = editor["HORIZON"] // FRAME
WIDTH, HEIGHT, FPS, RATE = (multi[k] for k in ("WIDTH", "HEIGHT", "FPS", "RATE"))
SAMPLES = RATE // FPS
FILES = {f"{i:032x}": name for i, name in enumerate(
    ("base-proxy.mp4", "overlay-proxy.mp4", "a.wav", "b.wav"), 1)}
BLACK, SILENCE = "black.mp4", "silence.wav"


def plan(doc):
    """Adaptation fermée : validation canonique, ordre du bas vers le haut."""
    _, assets = editor["fixture"]()
    model = editor["Timeline"](doc, assets, automation_enabled=True)
    doc = model.document
    if doc["archived"]:
        raise ValueError("POC : projet archivé")
    result = {"video": [], "audio": []}
    for track in reversed(doc["tracks"]):
        kind = track["type"]
        segments = []
        if not (track["hidden"] if kind == "video" else track["muted"]):
            for clip in sorted(track["clips"], key=lambda c: c["start"]):
                name = FILES[clip["asset_id"]]
                segments.append((name, clip["start"]//FRAME, clip["source_in"]//FRAME,
                                 clip["duration"]//FRAME))
        result[kind].append(segments)
    return result


def visual_entries(doc):
    """Chaque clip devient une couche MLT bornée dans le temps, ordre des pistes conservé."""
    plan(doc)
    layers = []
    for track in reversed(doc["tracks"]):
        if track["type"] != "video" or track["hidden"]:
            continue
        for c in sorted(track["clips"], key=lambda item: item["start"]):
            layers.append((c["id"], (FILES[c["asset_id"]], c["start"]//FRAME,
                            c["source_in"]//FRAME, c["duration"]//FRAME),
                           {**editor["VISUAL_DEFAULTS"], **c.get("effects", {})}))
    if len(layers) > 24:
        raise ValueError("POC : 24 clips vidéo visibles maximum")
    return layers


def visual_layers(doc):
    return [(segment, effects) for _, segment, effects in visual_entries(doc)]


def transient_matches(active, request):
    """Aucun résultat d'un ancien geste ou d'une ancienne révision."""
    return active is not None and active == request


ROTATION_FILTERS = {90: "transpose=clock", 180: "hflip,vflip", 270: "transpose=cclock"}


def fitted_rect(effects):
    """Cadre canonique ; média portrait centré et ajusté après rotation."""
    w, h = max(2, int(WIDTH*effects["scale"]//200)*2), max(2, int(HEIGHT*effects["scale"]//200)*2)
    x = (WIDTH-w)//2 + round(WIDTH*effects["x"]/100)
    y = (HEIGHT-h)//2 + round(HEIGHT*effects["y"]/100)
    if effects.get("rotation", 0) in (90, 270):
        # Portrait 9:16 issu des proxies 16:9 ; mêmes bornes que le pad transparent de l'export.
        fitted_w = max(2, min(w, h*HEIGHT//(2*WIDTH)*2))
        x += (w-fitted_w)//2
        w = fitted_w
    return x, y, w, h


def fade_factor(position, duration, incoming, outgoing):
    """Enveloppe linéaire en unités homogènes (images ou échantillons)."""
    return max(0.0, min(1.0, position/incoming if incoming else 1.0,
                        (duration-position)/outgoing if outgoing else 1.0))


def rect_for(effects, alpha=1.0):
    x, y, w, h = fitted_rect(effects)
    return f"{x} {y} {w} {h} {effects['opacity']/100*alpha:.6f}"


def sample_values(curve, count, default):
    """Échantillonnage monotone en temps local, sans Fraction par sample."""
    if curve is None:
        for _ in range(count):
            yield default
        return
    points = curve["points"]
    # À 48 kHz, un échantillon correspond exactement à cinq ticks.
    if TICKS % RATE:
        raise RuntimeError("Fréquence PCM non alignée")
    step = TICKS//RATE
    i = 0
    for sample in range(count):
        tick = sample*step
        while i+1 < len(points) and tick >= points[i+1]["offset"]:
            i += 1
        left = points[i]
        value = left["value"]
        mode = ac.segment_mode(curve,left)
        if i+1 < len(points) and tick > left["offset"] and mode != "hold":
            right = points[i+1]
            ratio = (tick-left["offset"])/(right["offset"]-left["offset"])
            if mode == "bezier":
                value = ac.bezier_at(left,right,ratio)
            else:
                value += (right["value"]-value)*ratio
        yield value/ac.UNIT


def visual_at(clip, pos):
    effects = {**editor["VISUAL_DEFAULTS"], **clip.get("effects", {})}
    offset = pos*FRAME-clip["start"]
    for param in clip.get("automation", {}):
        if param in ac.VISUAL:
            effects[param] = float(ac.effective_value(clip,param,offset))
    return effects


def faded_audio_segment(folder, segment, effects, automation=None):
    name, start, source_in, duration = segment
    incoming = effects.get("audio_in",0)//FRAME*SAMPLES
    outgoing = effects.get("audio_out",0)//FRAME*SAMPLES
    automation = automation or {}
    volume, gain = effects.get("volume",100), effects.get("gain_db",0)
    if not incoming and not outgoing and not automation and volume == 100 and gain == 0:
        return segment
    if name not in ("a.wav","b.wav"):
        raise ValueError("Source audio invalide")
    count = duration*SAMPLES
    with wave.open(str(folder/name),"rb") as w:
        if (w.getframerate(),w.getnchannels(),w.getsampwidth()) != (RATE,2,2):
            raise RuntimeError("Format audio fixture inattendu")
        w.setpos(source_in*SAMPLES)
        pcm = array("h",w.readframes(count))
    if len(pcm) != 2*count:
        raise RuntimeError("Source audio trop courte")
    if sys.byteorder != "little":
        pcm.byteswap()
    # Les enveloppes audio sont évaluées à la cadence des échantillons,
    # les fondus multiplient le volume et le gain en dB.
    if automation or volume != 100 or gain != 0:
        values = zip(sample_values(automation.get("volume"),count,volume),
                     sample_values(automation.get("gain_db"),count,gain))
        for i,(v,g) in enumerate(values):
            alpha = fade_factor(i,count,incoming,outgoing)*v/100*10**(g/20)
            left,right = round(pcm[2*i]*alpha),round(pcm[2*i+1]*alpha)
            if max(abs(left),abs(right)) >= 32767:
                raise RuntimeError("Automation audio : niveau écrêté")
            pcm[2*i],pcm[2*i+1] = left,right
    else:
        for i in chain(range(incoming), range(count-outgoing,count)):
            alpha = fade_factor(i,count,incoming,outgoing)
            pcm[2*i] = round(pcm[2*i]*alpha)
            pcm[2*i+1] = round(pcm[2*i+1]*alpha)
    if sys.byteorder != "little":
        pcm.byteswap()
    target = folder/f"fade-{uuid.uuid4().hex}.wav"
    with wave.open(str(target),"wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    return target.name,start,0,duration


def audio_layers(doc, folder):
    result = []
    for track in reversed(doc["tracks"]):
        if track["type"] != "audio":
            continue
        segments = []
        if not track["muted"]:
            for c in sorted(track["clips"],key=lambda c:c["start"]):
                segment = (FILES[c["asset_id"]], c["start"]//FRAME, c["source_in"]//FRAME, c["duration"]//FRAME)
                segments.append(faded_audio_segment(folder,segment,c.get("effects",{}),c.get("automation",{})))
        result.append(segments)
    return result


def rotation_proxy(folder, name, rotation):
    """Sources fermées, proxies all-intra temporaires ; aucune mutation du média."""
    if rotation == 0:
        return name
    if name not in ("base-proxy.mp4", "overlay-proxy.mp4") or rotation not in ROTATION_FILTERS:
        raise ValueError("Rotation proxy invalide")
    target = folder / f"{Path(name).stem}-r{rotation}.mp4"
    if target.is_file():
        return target.name
    tmp = target.with_suffix(".tmp.mp4")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    try:
        subprocess.run([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                        "-i", str(folder/name), "-vf", ROTATION_FILTERS[rotation],
                        "-an", "-c:v", "libx264", "-preset", "ultrafast", "-g", "1",
                        "-crf", "18", "-pix_fmt", "yuv420p", "-threads", "2", str(tmp)],
                       check=True, timeout=90, stdin=subprocess.DEVNULL)
        tmp.replace(target)
    finally:
        tmp.unlink(missing_ok=True)
    return target.name


def cache_key(revision, position):
    return revision, position


def accept_result(wanted_revision, result_revision):
    return wanted_revision == result_revision


def scrub_candidate(desired, shown, positions):
    """Image disponible la plus proche ; ne jamais dégrader la précision."""
    candidate = min(positions, key=lambda pos: (abs(pos-desired), pos), default=None)
    if candidate is None or (shown is not None and abs(candidate-desired) >= abs(shown-desired)):
        return None
    return candidate


def clock_frame(origin, us):
    return min(TOTAL-1, origin + max(0, us)*FPS//1_000_000)


def generate(folder):
    multi["generate"](folder)
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg absent")
    subprocess.run([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=black:s=960x540:r=30",
                    "-frames:v", str(TOTAL), "-an", "-c:v", "libx264",
                    "-preset", "ultrafast", "-g", "1", "-threads", "2",
                    "-pix_fmt", "yuv420p", str(folder / BLACK)],
                   check=True, timeout=90, stdin=subprocess.DEVNULL)
    with wave.open(str(folder / SILENCE), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(bytes(TOTAL*SAMPLES*4))


class Graph:
    def __init__(self, mlt, folder, doc):
        self.mlt, self.folder = mlt, folder
        layout = plan(doc)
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
        self.audio = mlt.Tractor(p)
        self.attach(self.video, self.playlist([(BLACK, 0, 0, TOTAL)]), 0, 2)
        self.attach(self.audio, self.playlist([(SILENCE, 0, 0, TOTAL)]), 0, 1)
        self.transforms = {}
        self.fading = {}
        self.clips = {c["id"]:c for track in doc["tracks"] for c in track["clips"]}
        for index, (cid, segment, effects) in enumerate(visual_entries(doc), 1):
            rotated = rotation_proxy(folder, segment[0], effects["rotation"])
            self.attach(self.video, self.playlist([(rotated, *segment[1:])]), index, 2)
            effect = self.transition("affine")
            effect.set("rect", rect_for(effects))
            effect.set_in_and_out(segment[1], segment[1]+segment[3]-1)
            effect.set("distort", 0)
            effect.set("fill", 1)
            effect.set("halign", "left")
            effect.set("valign", "top")
            self.video.plant_transition(effect, 0, index)
            self.transforms[cid] = (effect, dict(effects), segment[1], segment[1]+segment[3])
            if effects.get("video_in",0) or effects.get("video_out",0) or self.clips[cid].get("automation"):
                self.fading[cid] = self.transforms[cid]
        for index, segments in enumerate(audio_layers(doc, folder), 1):
            self.attach(self.audio, self.playlist(segments), index, 1)
            mix = self.transition("mix")
            mix.set("sum", 1)
            mix.set("always_active", 1)
            self.audio.plant_transition(mix, 0, index)
        for tractor in (self.video, self.audio):
            tractor.refresh()
            tractor.set_in_and_out(0, TOTAL-1)
            if tractor.get_length() != TOTAL:
                raise RuntimeError("Durée du graphe incorrecte")
            tractor.set_speed(1)

    def playlist(self, segments):
        playlist = self.mlt.Playlist(self.profile)
        cursor = 0
        for name, start, source_in, duration in segments:
            if start > cursor:
                playlist.blank(start-cursor-1)
            source = self.mlt.Producer(self.profile, (self.folder/name).as_posix())
            if not source.is_valid() or source.get_length() < source_in+duration:
                raise RuntimeError("Source fixture MLT invalide : "+name)
            if playlist.append(source, source_in, source_in+duration-1):
                raise RuntimeError("Clip MLT refusé")
            self.refs.append(source)
            cursor = start+duration
        if cursor < TOTAL:
            playlist.blank(TOTAL-cursor-1)
        if playlist.get_length() != TOTAL:
            raise RuntimeError("Durée playlist incorrecte")
        self.refs.append(playlist)
        return playlist

    def attach(self, tractor, playlist, index, hide):
        playlist.set("hide", hide)
        if tractor.set_track(playlist, index):
            raise RuntimeError("Piste MLT refusée")

    def transition(self, name):
        effect = self.mlt.Transition(self.profile, name)
        if not effect.is_valid():
            raise RuntimeError("Transition indisponible : "+name)
        effect.set_in_and_out(0, TOTAL-1)
        self.refs.append(effect)
        return effect

    @staticmethod
    def alpha_at(pos, effects, start, end):
        return fade_factor(pos-start,end-start,effects.get("video_in",0)/FRAME,
                           effects.get("video_out",0)/FRAME)

    def frame(self, pos, override=None):
        if not 0 <= pos < TOTAL:
            raise ValueError("Image hors timeline")
        for cid,(effect, fx, start,end) in self.fading.items():
            if start <= pos < end and (override is None or cid != override[0]):
                effect.set("rect",rect_for(visual_at(self.clips[cid],pos),self.alpha_at(pos,fx,start,end)))
        self.video.seek(pos)
        frame = self.video.get_frame()
        if not frame or not frame.is_valid():
            raise RuntimeError("Image MLT indisponible")
        raw = bytes(frame.get_image(self.mlt.mlt_image_rgb, WIDTH, HEIGHT))
        if len(raw) != WIDTH*HEIGHT*3:
            raise RuntimeError("Taille RGB incorrecte")
        return raw

    def transient_frame(self, cid, pos, effects):
        effect, original, start, end = self.transforms[cid]
        if not start <= pos < end:
            raise ValueError("Clip hors de la tête de lecture")
        alpha = self.alpha_at(pos,original,start,end)
        try:
            effect.set("rect", rect_for({**visual_at(self.clips[cid],pos), **effects},alpha))
            return self.frame(pos, override=(cid,))
        finally:
            effect.set("rect", rect_for(visual_at(self.clips[cid],pos),alpha))

    def pcm(self):
        path = self.folder/"edit-mix.wav"
        path.unlink(missing_ok=True)
        consumer = self.mlt.Consumer(self.profile, "avformat", path.as_posix())
        if not consumer.is_valid():
            raise RuntimeError("Consumer PCM indisponible")
        for key, value in (("f", "wav"), ("acodec", "pcm_s16le"), ("vn", 1),
                           ("frequency", RATE), ("channels", 2), ("real_time", -1),
                           ("terminate_on_pause", 1)):
            consumer.set(key, value)
        self.audio.seek(0)
        if consumer.connect(self.audio) or consumer.start():
            raise RuntimeError("Mixage impossible")
        deadline = time.monotonic()+30
        try:
            while not consumer.is_stopped():
                if time.monotonic() >= deadline:
                    raise RuntimeError("Délai mixage")
                time.sleep(.02)
        finally:
            consumer.stop()
        del consumer
        with wave.open(str(path), "rb") as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()) != (RATE, 2, 2, TOTAL*SAMPLES):
                raise RuntimeError("Format ou durée PCM incorrecte")
            pcm = array("h", w.readframes(w.getnframes()))
        if sys.byteorder != "little":
            pcm.byteswap()
        if max(map(abs, pcm), default=0) >= 32767:
            raise RuntimeError("Mixage écrêté")
        return pcm


def check(mlt, folder):
    repo = mlt.Factory().init(None)
    generate(folder)
    doc, assets = editor["fixture"]()
    timeline = editor["Timeline"](doc, assets)
    top, base, a2, a1 = doc["tracks"]
    vid, aud = top["clips"][0]["id"], a2["clips"][0]["id"]

    def blue(raw):
        i = (140*WIDTH+720)*3
        r,g,b = raw[i:i+3]
        return b > 170 and r < 65 and g < 65

    def test(expected):
        graph = Graph(mlt, folder, timeline.document)
        pcm = graph.pcm()
        observed = []
        reference = mlt.Producer(graph.profile, (folder/"base-proxy.mp4").as_posix())
        if not reference.is_valid():
            raise RuntimeError("Référence vidéo indisponible")
        for pos, overlay, second in expected:
            raw = graph.frame(pos)
            got = blue(raw)
            amplitude = multi["tone"](pcm, 880, pos, frames=5)
            base_tone = multi["tone"](pcm, 440, pos, frames=5)
            if (overlay and not got) or (second and amplitude <= .025) or (not second and amplitude >= .005):
                raise RuntimeError(f"Montage non conforme à {pos}: bleu={got}, 880Hz={amplitude}")
            if pos < 180:
                reference.seek(pos)
                frame = reference.get_frame()
                base = bytes(frame.get_image(mlt.mlt_image_rgb, WIDTH, HEIGHT))
                points = [(100,440)] + ([] if overlay else [(720,140)])
                for x,y in points:
                    k = (y*WIDTH+x)*3
                    if max(abs(a-b) for a,b in zip(raw[k:k+3],base[k:k+3])) > 20:
                        raise RuntimeError(f"Fond vidéo différent à {pos}")
                if base_tone <= .025:
                    raise RuntimeError(f"Tonalité 440 Hz absente à {pos}")
            elif not overlay and (max(raw) > 20 or base_tone >= .005):
                raise RuntimeError(f"Trou vidéo/audio non noir ou non silencieux à {pos}")
            observed.append({"frame": pos, "overlay_expected": overlay, "tone_880": round(amplitude, 5),
                             "tone_440": round(base_tone, 5)})
        return observed

    initial = test([(90, True, True), (150, False, False), (240, False, False)])
    fade_model = editor["Timeline"](doc, assets)
    fade_model.set_fades(vid,TICKS,TICKS)
    fade_model.set_fades(aud,TICKS,TICKS)
    faded = Graph(mlt,folder,fade_model.document)
    full = Graph(mlt,folder,doc)
    base_only = editor["Timeline"](doc,assets)
    base_only.toggle_track(top["id"],"hidden")
    background = Graph(mlt,folder,base_only.document)
    pcm = faded.pcm()
    full_pcm = full.pcm()
    fade_measurements = []
    # Comparaison au mélange attendu sur une zone intérieure de l'incrustation.
    for pos in (60,75,90,105,119,75,60):
        alpha = fade_factor(pos-60,60,30,30)
        raw, fg, bg = faded.frame(pos), full.frame(pos), background.frame(pos)
        for x,y in ((700,120),(720,140),(740,160)):
            k = (y*WIDTH+x)*3
            if max(abs(raw[k+c]-(fg[k+c]*alpha+bg[k+c]*(1-alpha))) for c in range(3)) > 24:
                raise RuntimeError(f"Fondu vidéo incorrect à {pos}")
        tone = multi["tone"](pcm,880,pos,frames=1)
        reference_tone = multi["tone"](full_pcm,880,pos,frames=1)
        expected = reference_tone*fade_factor(pos-60+0.5,60,30,30)
        if abs(tone-expected) > .012:
            raise RuntimeError(f"Fondu audio incorrect à {pos}: {tone} vs {expected}")
        fade_measurements.append({"frame":pos,"alpha":round(alpha,4),"tone_880":round(tone,5)})
    before = faded.frame(75)
    faded.transient_frame(vid,75,dict(scale=50,x=0,y=0,opacity=100))
    if faded.frame(75) != before:
        raise RuntimeError("Fondu perdu après transformation temporaire")
    del faded,full,background
    transient = Graph(mlt, folder, doc)
    before = transient.frame(90)
    preview = transient.transient_frame(vid, 90, dict(scale=50, x=0, y=0, opacity=100))
    k = (270*WIDTH+480)*3
    r,g,b = preview[k:k+3]
    if preview == before or not (b > 170 and r < 65 and g < 65):
        raise RuntimeError("Transformation temporaire non appliquée")
    if transient.frame(90) != before:
        raise RuntimeError("Transformation temporaire non restaurée")
    del transient
    overwritten = editor["Timeline"](doc, assets)
    overwritten.move([vid], 0, base["id"], magnet=False, overwrite=True)
    overwrite_graph = Graph(mlt, folder, overwritten.document)
    original = mlt.Producer(overwrite_graph.profile, (folder/"base-proxy.mp4").as_posix())
    if not original.is_valid():
        raise RuntimeError("Référence écrasement indisponible")
    for pos in (59, 60, 119, 120, 179):
        raw = overwrite_graph.frame(pos)
        k = (440*WIDTH+100)*3
        r,g,b = raw[k:k+3]
        if 60 <= pos < 120:
            if max(r,g,b) > 20 or not blue(raw):
                raise RuntimeError(f"Transformation perdue après écrasement à {pos}")
        else:
            original.seek(pos)
            frame = original.get_frame()
            ref = bytes(frame.get_image(mlt.mlt_image_rgb, WIDTH, HEIGHT))
            for x,y in ((100,440), (720,140)):
                i = (y*WIDTH+x)*3
                if max(abs(a-b) for a,b in zip(raw[i:i+3],ref[i:i+3])) > 20:
                    raise RuntimeError(f"Source résiduelle incorrecte après écrasement à {pos}")
    del original, overwrite_graph
    overwritten.move([aud], 0, a1["id"], magnet=False, overwrite=True)
    overwrite_audio = Graph(mlt, folder, overwritten.document)
    pcm = overwrite_audio.pcm()
    for pos, hz, absent in ((30,440,880), (90,880,440), (150,440,880)):
        if multi["tone"](pcm, hz, pos, frames=5) <= .025 or multi["tone"](pcm, absent, pos, frames=5) >= .005:
            raise RuntimeError(f"Écrasement audio incorrect à {pos}")
    del overwrite_audio
    timeline.move([vid, aud], 2*TICKS, magnet=False)
    moved = test([(90, False, False), (150, True, True)])
    timeline.trim(vid, "left", 5*TICKS, magnet=False)
    timeline.split(aud, 5*TICKS)
    edited = test([(135, False, True), (165, True, True)])
    timeline.delete([vid])
    deleted = test([(165, False, True)])
    timeline.undo()
    restored = test([(165, True, True)])
    timeline.toggle_track(top["id"], "hidden")
    timeline.toggle_track(a2["id"], "muted")
    hidden_muted = test([(165, False, False)])
    timeline.undo()
    timeline.undo()
    added_video = timeline.add_track("video")
    added_audio = timeline.add_track("audio")
    # Nouvelle piste vide : déplacer un clip vers elle, puis vérifier sa composition.
    timeline.move([vid], 0, added_video, magnet=False)
    right_audio = next(c["id"] for track in timeline.document["tracks"] if track["id"] == a2["id"]
                       for c in track["clips"] if c["start"] == 5*TICKS)
    timeline.move([right_audio], 0, added_audio, magnet=False)
    expanded = test([(165, True, True)])
    timeline.move([right_audio], 0, a2["id"], magnet=False)
    timeline.remove_track(top["id"])
    timeline.remove_track(added_audio)
    reduced = test([(165, True, True)])
    timeline.reorder_track(added_video, 1)
    reordered = Graph(mlt, folder, timeline.document)
    raw = reordered.frame(165)
    k = (440*WIDTH+100)*3
    r,g,b = raw[k:k+3]
    reference = mlt.Producer(reordered.profile, (folder/"base-proxy.mp4").as_posix())
    reference.seek(165)
    expected_frame = reference.get_frame()
    expected = bytes(expected_frame.get_image(mlt.mlt_image_rgb, WIDTH, HEIGHT))
    for x,y in ((100,440), (720,140)):
        i = (y*WIDTH+x)*3
        if max(abs(a-b) for a,b in zip(raw[i:i+3],expected[i:i+3])) > 20:
            raise RuntimeError("Ordre vidéo non répercuté dans la composition")
    del expected_frame, reference
    del reordered
    timeline.undo()
    transformed = editor["Timeline"](doc, assets)
    transformed.transform(vid, dict(scale=50, x=0, y=0, opacity=100))
    changed = Graph(mlt, folder, transformed.document)
    raw = changed.frame(90)
    center = (270*WIDTH+480)*3
    r,g,b = raw[center:center+3]
    if not (b > 170 and r < 65 and g < 65):
        raise RuntimeError("Transformation centrée non appliquée")
    del changed
    transformed.transform(vid, dict(scale=50, x=0, y=0, opacity=0))
    transparent = Graph(mlt, folder, transformed.document)
    raw = transparent.frame(90)
    reference = mlt.Producer(transparent.profile, (folder/"base-proxy.mp4").as_posix())
    reference.seek(90)
    expected_frame = reference.get_frame()
    expected = bytes(expected_frame.get_image(mlt.mlt_image_rgb, WIDTH, HEIGHT))
    if max(abs(a-b) for a,b in zip(raw[center:center+3],expected[center:center+3])) > 20:
        raise RuntimeError("Opacité nulle non appliquée")
    del expected_frame, reference, transparent
    # Comparaison de l'aperçu natif à un rendu FFmpeg indépendant de la composition MLT.
    rotation_errors = {}
    ffmpeg = shutil.which("ffmpeg")
    for rotation in (90, 180, 270):
        rotated = editor["Timeline"](doc, assets)
        rotated.transform(base["clips"][0]["id"], dict(scale=100, x=0, y=0, opacity=100,
                                                       rotation=rotation))
        rotated_graph = Graph(mlt, folder, rotated.document)
        actual = rotated_graph.frame(30)
        reference_filter = (ROTATION_FILTERS[rotation]+
                            ",scale=960:540:force_original_aspect_ratio=decrease:force_divisible_by=2"
                            ",pad=960:540:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,format=rgb24")
        ref = subprocess.run([ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
                              "-ss", "1", "-i", str(folder/"base-proxy.mp4"), "-vf", reference_filter,
                              "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-threads", "1", "-"],
                             check=True, stdout=subprocess.PIPE, timeout=30, stdin=subprocess.DEVNULL).stdout
        if len(ref) != len(actual):
            raise RuntimeError("Référence rotation FFmpeg invalide")
        errors = [abs(actual[k+c]-ref[k+c]) for y in range(8, HEIGHT-8, 8)
                  for x in range(8, WIDTH-8, 8) for k in ((y*WIDTH+x)*3,) for c in range(3)]
        mae = sum(errors)/len(errors)
        if mae > 15:
            raise RuntimeError(f"Rotation {rotation}° différente de la référence : MAE {mae:.2f}")
        rotation_errors[str(rotation)] = round(mae, 3)
        if rotation in (90, 270) and max(actual[(270*WIDTH+60)*3:(270*WIDTH+60)*3+3]) > 20:
            raise RuntimeError("Rotation portrait : fond latéral non noir")
        # Une manipulation directe ne doit pas perdre la rotation du clip.
        changed_rect = rotated_graph.transient_frame(base["clips"][0]["id"], 30,
                                                      dict(scale=50, x=0, y=0, opacity=100))
        if changed_rect == actual or rotated_graph.frame(30) != actual:
            raise RuntimeError("Transformation temporaire du clip tourné incorrecte")
        del rotated_graph
    automated = editor["Timeline"](doc, assets, automation_enabled=True)
    def curve(*points, interpolation="linear"):
        return {"interpolation":interpolation,"points":[{"offset":t,"value":v} for t,v in points]}
    automated.set_envelope(vid,"opacity",curve((0,0),(TICKS,100000),(2*TICKS,0)))
    automated.set_envelope(aud,"volume",curve((0,0),(TICKS,100000),(2*TICKS,0)))
    automated.set_envelope(aud,"gain_db",curve((0,-6000)))
    graph_auto = Graph(mlt,folder,automated.document)
    auto_pcm = graph_auto.pcm()
    full = Graph(mlt,folder,doc)
    full_pcm = full.pcm()
    hidden = editor["Timeline"](doc,assets)
    hidden.toggle_track(top["id"],"hidden")
    background = Graph(mlt,folder,hidden.document)
    automation_measurements = []
    for pos in (60,75,90,105,119,75,60):
        alpha = fade_factor(pos-60,60,30,30)
        raw, fg, bg = graph_auto.frame(pos), full.frame(pos), background.frame(pos)
        for x,y in ((700,120),(720,140),(740,160)):
            k=(y*WIDTH+x)*3
            if max(abs(raw[k+c]-(fg[k+c]*alpha+bg[k+c]*(1-alpha))) for c in range(3)) > 24:
                raise RuntimeError(f"Automation opacité incorrecte à {pos}")
        tone=multi["tone"](auto_pcm,880,pos,frames=1)
        expected=multi["tone"](full_pcm,880,pos,frames=1)*fade_factor(pos-60+.5,60,30,30)*10**(-6/20)
        if abs(tone-expected)>.012:
            raise RuntimeError(f"Automation volume/gain incorrecte à {pos}")
        automation_measurements.append({"frame":pos,"alpha":round(alpha,4),"tone_880":round(tone,5)})
    del graph_auto
    bezier = {"interpolation":"bezier","points":[
        {"offset":0,"value":0,"in_value":0,"out_value":0},
        {"offset":2*TICKS,"value":100000,"in_value":100000,"out_value":100000}]}
    automated.set_envelope(vid,"opacity",bezier)
    automated.set_envelope(aud,"volume",bezier)
    curved = Graph(mlt,folder,automated.document)
    curved_pcm = curved.pcm()
    bezier_measurements = []
    for pos in (60,75,90,105,119,75,60):
        t = (pos-60)/60
        alpha = t*t*(3-2*t)
        raw, fg, bg = curved.frame(pos), full.frame(pos), background.frame(pos)
        for x,y in ((700,120),(720,140),(740,160)):
            k=(y*WIDTH+x)*3
            if max(abs(raw[k+c]-(fg[k+c]*alpha+bg[k+c]*(1-alpha))) for c in range(3))>24:
                raise RuntimeError(f"Bézier vidéo incorrecte à {pos}")
        tone=multi["tone"](curved_pcm,880,pos,frames=1)
        mid=(pos-60+.5)/60
        expected=multi["tone"](full_pcm,880,pos,frames=1)*mid*mid*(3-2*mid)*10**(-6/20)
        if abs(tone-expected)>.012:
            raise RuntimeError(f"Bézier audio incorrecte à {pos}")
        bezier_measurements.append({"frame":pos,"alpha":round(alpha,4),"tone_880":round(tone,5)})
    del curved
    # x(t)=t² pour les contrôles x1=0 et x2=1/3. Référence indépendante.
    free_bezier = {"interpolation":"bezier","points":[
        {"offset":0,"value":0,"in_value":0,"out_value":0,"out_time":0},
        {"offset":2*TICKS,"value":100000,"in_value":100000,"out_value":100000,
         "in_time":2*ac.DEFAULT_HANDLE}]}
    automated.set_envelope(vid,"opacity",free_bezier)
    automated.set_envelope(aud,"volume",free_bezier)
    free_started=time.perf_counter()
    free_graph=Graph(mlt,folder,automated.document)
    free_pcm=free_graph.pcm()
    free_rebuild_ms=round((time.perf_counter()-free_started)*1000,3)
    free_measurements=[]
    for pos in (60,67,75,90,105,119,75,60):
        t=((pos-60)/60)**.5
        alpha=t*t*(3-2*t)
        raw,fg,bg=free_graph.frame(pos),full.frame(pos),background.frame(pos)
        for x,y in ((700,120),(720,140),(740,160)):
            k=(y*WIDTH+x)*3
            if max(abs(raw[k+c]-(fg[k+c]*alpha+bg[k+c]*(1-alpha))) for c in range(3))>24:
                raise RuntimeError(f"Bézier libre vidéo incorrecte à {pos}")
        tone=multi["tone"](free_pcm,880,pos,frames=1)
        mid=((pos-60+.5)/60)**.5
        expected=multi["tone"](full_pcm,880,pos,frames=1)*mid*mid*(3-2*mid)*10**(-6/20)
        if abs(tone-expected)>.012:
            raise RuntimeError(f"Bézier libre audio incorrecte à {pos}")
        free_measurements.append({"frame":pos,"alpha":round(alpha,4),"tone_880":round(tone,5)})
    del free_graph
    mixed = {"interpolation":"mixed","points":[
        {"offset":i*TICKS//2,"value":v,"in_value":v,"out_value":v,"segment":mode}
        for i,(v,mode) in enumerate(((0,"linear"),(60000,"hold"),(20000,"bezier"),(100000,"linear"),(100000,"linear")))]}
    automated.set_envelope(vid,"opacity",mixed)
    automated.set_envelope(aud,"volume",mixed)
    composite = Graph(mlt,folder,automated.document)
    mixed_pcm = composite.pcm()
    def expected_mixed(frame):
        if frame < 15:
            return .6*frame/15
        if frame < 30:
            return .6
        if frame < 45:
            t = (frame-30)/15
            return .2+.8*t*t*(3-2*t)
        return 1.0
    mixed_measurements = []
    for pos in (60,67,75,89,90,94,105,119,89,60):
        alpha = expected_mixed(pos-60)
        raw, fg, bg = composite.frame(pos), full.frame(pos), background.frame(pos)
        for x,y in ((700,120),(720,140),(740,160)):
            k=(y*WIDTH+x)*3
            if max(abs(raw[k+c]-(fg[k+c]*alpha+bg[k+c]*(1-alpha))) for c in range(3))>24:
                raise RuntimeError(f"Interpolation mixte vidéo incorrecte à {pos}")
        tone=multi["tone"](mixed_pcm,880,pos,frames=1)
        expected=multi["tone"](full_pcm,880,pos,frames=1)*expected_mixed(pos-60+.5)*10**(-6/20)
        if abs(tone-expected)>.012:
            raise RuntimeError(f"Interpolation mixte audio incorrecte à {pos}")
        mixed_measurements.append({"frame":pos,"alpha":round(alpha,4),"tone_880":round(tone,5)})
    del composite,full,background
    automated.set_envelope(vid,"opacity",None)
    automated.set_envelope(vid,"scale",curve((0,25000),(2*TICKS,75000)))
    automated.set_envelope(vid,"x",curve((0,28000),(TICKS,0),(2*TICKS,-28000)))
    automated.set_envelope(vid,"y",curve((0,-22000),(TICKS,0),(2*TICKS,22000)))
    geometry = Graph(mlt,folder,automated.document)
    raw = geometry.frame(90)
    k=(270*WIDTH+480)*3
    r,g,b=raw[k:k+3]
    if not (b>170 and r<65 and g<65):
        raise RuntimeError("Automation géométrique centrée absente")
    before=geometry.frame(75)
    geometry.transient_frame(vid,75,dict(scale=50,x=0,y=0,opacity=100))
    if geometry.frame(75)!=before:
        raise RuntimeError("Aperçu temporaire : automation non restaurée")
    del geometry
    empty = editor["Timeline"](doc, assets)
    for track in doc["tracks"]:
        empty.delete([c["id"] for c in track["clips"]])
        empty.remove_track(track["id"])
    graph = Graph(mlt, folder, empty.document)
    silent = graph.pcm()
    if max(graph.frame(90)) > 20 or max(map(abs, silent), default=0) > 0:
        raise RuntimeError("Montage sans piste non noir/silencieux")
    return {"status": "ok", "initial": initial, "moved": moved, "trim_split": edited,
            "deleted": deleted, "undo": restored, "hidden_muted": hidden_muted,
            "expanded_tracks": expanded, "removed_empty_tracks": reduced,
            "reordered_video": True, "empty_timeline": True,
            "overwrite_video": True, "overwrite_audio": True,
            "clip_transform": True, "opacity_zero": True, "transient_transform": True,
            "rotation_reference_mae": rotation_errors, "fade_measurements": fade_measurements,
            "automation_measurements": automation_measurements, "automation_geometry": True,
            "bezier_measurements": bezier_measurements, "mixed_measurements": mixed_measurements,
            "free_bezier_measurements": free_measurements, "free_bezier_rebuild_ms":free_rebuild_ms,
            "revision": timeline.revision,
            "scope": "synthetic MLT content and offline PCM, not physical AV sync"}


class Worker:
    def __init__(self, mlt, folder):
        self.mlt, self.folder = mlt, folder
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="studio-edit-mlt")
        self.graph = self.repo = None
        self.generated = False

    def rebuild(self, doc):
        if self.repo is None:
            self.repo = self.mlt.Factory().init(None)
        if not self.generated:
            generate(self.folder)
            self.generated = True
        self.graph = None
        gc.collect()
        # Le graphe précédent est libéré avant d'effacer ses sources PCM temporaires.
        for path in self.folder.glob("fade-*.wav"):
            path.unlink()
        self.graph = Graph(self.mlt, self.folder, doc)
        pcm = self.graph.pcm()
        return pcm.tobytes(), [multi["peak_at"](pcm, i) for i in range(TOTAL)]

    def close(self):
        def release():
            self.graph = None
            gc.collect()
        try:
            self.pool.submit(release).result()
        finally:
            self.pool.shutdown(wait=True, cancel_futures=True)


def make_controller(bridge, engine, smoke, mlt, folder):
    from collections import OrderedDict
    from PySide6.QtCore import QObject, Signal, Property, Slot, QTimer, Qt, QBuffer, QByteArray, QIODevice
    from PySide6.QtGui import QImage
    from PySide6.QtQuick import QQuickImageProvider
    from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices, QtAudio

    class Provider(QQuickImageProvider):
        def __init__(self):
            super().__init__(QQuickImageProvider.ImageType.Image)
            self.image = QImage()

        def requestImage(self, identifier, size, requested):
            if size is not None:
                size.setWidth(self.image.width())
                size.setHeight(self.image.height())
            return self.image

    provider = Provider()
    engine.addImageProvider("editpreview", provider)

    class Controller(QObject):
        changed = Signal()

        def __init__(self):
            super().__init__()
            self.worker = Worker(mlt, folder)
            self.pending = None
            self.cache = OrderedDict()
            self.wanted_revision = 0
            self.active_revision = -1
            self.snapshot = bridge.model.document
            self.desired = self.shown = 0
            self.serial = 0
            self.shown_revision = -1
            self.failure = ""
            self.playing = self.preparing = False
            self.scrubbing = False
            self.scrub_requests = self.scrub_delivered = 0
            self.scrub_final_ms = []
            self.scrub_final_started = None
            self.transform_epoch = 0
            self.transform_target = None
            self.transform_shown = None
            self.transform_baseline = None
            self.transform_delivered = 0
            self.elapsed_us = 0
            self.origin = 0
            self.peaks = []
            self.rebuilds = self.discarded = self.delivered = self.skipped = 0
            self.rebuild_ms = []
            self.drifts = []
            self.buffer = QBuffer(self)
            if not self.buffer.open(QIODevice.OpenModeFlag.ReadOnly):
                raise RuntimeError("Tampon PCM indisponible")
            fmt = QAudioFormat()
            fmt.setSampleRate(RATE)
            fmt.setChannelCount(2)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            device = QMediaDevices.defaultAudioOutput()
            self.sink = None
            if not device.isNull() and device.isFormatSupported(fmt):
                self.sink = QAudioSink(device, fmt, self)
                self.sink.setVolume(0.0 if smoke else .18)
                self.sink.setBufferSize(RATE*4//10)
            self.timer = QTimer(self)
            self.timer.setTimerType(Qt.TimerType.PreciseTimer)
            self.timer.setInterval(5)
            self.timer.timeout.connect(self.tick)
            self.timer.start()

        @Property(bool, notify=changed)
        def visibleImage(self):
            # Conserver la dernière image de cette révision pendant un seek.
            return self.serial > 0 and self.active_revision == self.wanted_revision and self.shown_revision == self.wanted_revision

        @Property(bool, notify=changed)
        def validImage(self):
            return self.visibleImage and self.shown == self.desired

        @Property(int, notify=changed)
        def imageSerial(self):
            return self.serial

        @Property(bool, notify=changed)
        def ready(self):
            return self.validImage and not self.scrubbing and self.transform_target is None and not self.failure and self.sink is not None

        @Property(bool, notify=changed)
        def playingOrPreparing(self):
            return self.playing or self.preparing

        @Property(float, notify=changed)
        def peak(self):
            return self.peaks[self.shown] if self.visibleImage and self.peaks else 0.0

        @Property(str, notify=changed)
        def status(self):
            if self.failure:
                return self.failure
            if self.active_revision != self.wanted_revision:
                return "Reconstruction MLT · révision "+str(self.wanted_revision)
            if self.transform_target is not None:
                return "Transformation interactive · aperçu temporaire"
            if self.scrubbing:
                return f"Scrubbing · image {self.shown if self.visibleImage else '—'} / cible {self.desired}"
            if self.preparing:
                return "Prélecture…"
            if not self.validImage:
                return f"Recherche · image {self.desired}"
            if self.sink is None:
                return "Audio PCM non compatible"
            return f"Révision {self.active_revision} · cache {len(self.cache)}/24 · sauts {self.skipped}"

        def end_transform(self):
            if self.transform_target is None:
                return
            self.transform_target = self.transform_shown = None
            if self.transform_baseline is not None:
                provider.image = self.transform_baseline
                self.serial += 1
            self.transform_baseline = None
            self.changed.emit()

        def begin_transform(self, cid, scale, x, y, opacity):
            if not self.validImage or self.playingOrPreparing or self.scrubbing or self.failure:
                return False
            self.end_transform()
            self.transform_epoch += 1
            self.transform_baseline = provider.image
            self.transform_target = (self.transform_epoch, self.wanted_revision, cid, self.desired, scale, x, y, opacity)
            # L'image affichée correspond déjà aux valeurs initiales.
            self.transform_shown = self.transform_target
            self.changed.emit()
            return True

        def update_transform(self, scale, x, y, opacity):
            if self.transform_target is not None:
                self.transform_target = (*self.transform_target[:4], scale, x, y, opacity)

        def pause(self):
            self.end_transform()
            self.playing = self.preparing = self.scrubbing = False
            self.scrub_final_started = None
            if self.sink is not None:
                self.sink.reset()
            self.changed.emit()

        def load(self, revision, doc, ticks):
            self.pause()
            self.wanted_revision, self.snapshot = revision, doc
            self.active_revision = -1
            self.desired = min(TOTAL-1, ticks//FRAME)
            self.cache.clear()
            self.peaks = []
            self.failure = ""
            self.changed.emit()

        def seek(self, ticks):
            was_scrubbing = self.scrubbing
            self.pause()
            self.desired = min(TOTAL-1, max(0, ticks//FRAME))
            if was_scrubbing:
                if self.validImage:
                    self.scrub_final_ms.append(0.0)
                else:
                    self.scrub_final_started = time.perf_counter()
            self.changed.emit()

        def begin_scrub(self, ticks):
            self.pause()
            self.scrubbing = True
            self.desired = min(TOTAL-1, max(0, ticks//FRAME))
            self.scrub_requests += 1
            self.changed.emit()

        def update_scrub(self, ticks):
            if not self.scrubbing:
                return
            pos = min(TOTAL-1, max(0, ticks//FRAME))
            if pos != self.desired:
                # Remplacer la cible, pas de file d'attente par événement souris.
                self.desired = pos
                self.scrub_requests += 1
                self.changed.emit()

        @Slot()
        def toggle(self):
            if self.playingOrPreparing:
                self.pause()
            elif self.ready:
                if self.desired == TOTAL-1:
                    self.desired = 0
                    bridge.from_transport(0)
                self.preparing = True
                self.changed.emit()

        def put(self, pos, raw):
            key = cache_key(self.wanted_revision, pos)
            self.cache[key] = raw
            self.cache.move_to_end(key)
            while len(self.cache) > 24:
                self.cache.popitem(last=False)

        def get(self, pos):
            key = cache_key(self.wanted_revision, pos)
            raw = self.cache.get(key)
            if raw is not None:
                self.cache.move_to_end(key)
            return raw

        def missing(self, count):
            return next((pos for pos in range(self.desired, min(TOTAL, self.desired+count))
                         if cache_key(self.wanted_revision, pos) not in self.cache), None)

        def present(self, pos, raw):
            image = QImage(raw, WIDTH, HEIGHT, WIDTH*3, QImage.Format.Format_RGB888).copy()
            if image.isNull():
                raise RuntimeError("Image Qt invalide")
            if self.playing:
                self.skipped += max(0, pos-self.shown-1)
                self.drifts.append(abs((self.origin-pos)*1000/FPS + self.elapsed_us/1000))
            if self.scrubbing:
                self.scrub_delivered += 1
            if not self.scrubbing and self.scrub_final_started is not None and pos == self.desired:
                self.scrub_final_ms.append((time.perf_counter()-self.scrub_final_started)*1000)
                self.scrub_final_started = None
            self.shown = pos
            self.shown_revision = self.wanted_revision
            provider.image = image
            self.serial += 1
            self.delivered += 1
            self.changed.emit()

        def tick(self):
            try:
                self.advance()
            except Exception as exc:
                self.failure = str(exc)
                self.pause()

        def advance(self):
            if self.pending is not None and self.pending[3].done():
                kind, revision, pos, future, started = self.pending
                self.pending = None
                if not accept_result(self.wanted_revision, revision) or (
                        kind == "transform" and (self.transform_target is None or
                                                pos[:4] != self.transform_target[:4])):
                    self.discarded += 1
                else:
                    value = future.result()
                    if kind == "build":
                        pcm, self.peaks = value
                        self.buffer.close()
                        self.buffer.setData(QByteArray(pcm))
                        if not self.buffer.open(QIODevice.OpenModeFlag.ReadOnly):
                            raise RuntimeError("Tampon PCM indisponible")
                        self.active_revision = revision
                        self.rebuilds += 1
                        self.rebuild_ms.append((time.perf_counter()-started)*1000)
                        self.changed.emit()
                    elif kind == "transform":
                        # Un résultat intermédiaire du même geste est utile ; un
                        # résultat d'un autre geste ou après relâchement est interdit.
                        if (self.transform_target is not None
                                and pos[:4] == self.transform_target[:4]):
                            image = QImage(value, WIDTH, HEIGHT, WIDTH*3, QImage.Format.Format_RGB888).copy()
                            if image.isNull():
                                raise RuntimeError("Image temporaire Qt invalide")
                            provider.image = image
                            self.serial += 1
                            self.transform_shown = pos
                            self.transform_delivered += 1
                            self.changed.emit()
                        else:
                            self.discarded += 1
                    else:
                        self.put(pos, value)
            if self.failure:
                return
            if self.active_revision != self.wanted_revision:
                if self.pending is None:
                    self.pending = ("build", self.wanted_revision, None,
                                    self.worker.pool.submit(self.worker.rebuild, self.snapshot), time.perf_counter())
                return
            if self.transform_target is not None:
                request = self.transform_target
                if self.pending is None and not transient_matches(self.transform_shown, request):
                    _, revision, cid, pos, scale, x, y, opacity = request
                    effects = dict(scale=scale, x=x, y=y, opacity=opacity)
                    self.pending = ("transform", revision, request,
                                    self.worker.pool.submit(self.worker.graph.transient_frame, cid, pos, effects),
                                    time.perf_counter())
                return
            if self.playing:
                if self.sink.error() != QtAudio.Error.NoError:
                    raise RuntimeError("Audio : "+self.sink.error().name)
                self.elapsed_us = self.sink.processedUSecs()
                self.desired = clock_frame(self.origin, self.elapsed_us)
                bridge.from_transport(self.desired*FRAME)
                if self.sink.state() == QtAudio.State.IdleState and self.buffer.atEnd():
                    self.desired = TOTAL-1
                    bridge.from_transport(self.desired*FRAME)
                    self.pause()
                elif self.sink.state() == QtAudio.State.StoppedState:
                    raise RuntimeError("Sortie audio arrêtée")
            pos = self.desired
            if self.playing:
                pos = max((i for rev,i in self.cache if rev == self.wanted_revision and self.shown < i <= self.desired), default=None)
            elif self.scrubbing:
                pos = scrub_candidate(self.desired, self.shown if self.visibleImage else None,
                                      (i for rev,i in self.cache if rev == self.wanted_revision))
            if pos is not None and (self.shown_revision != self.wanted_revision or self.shown != pos):
                raw = self.get(pos)
                if raw is not None:
                    self.present(pos, raw)
            if self.preparing and self.shown == self.desired and self.validImage and self.missing(8) is None:
                self.origin = self.desired
                self.elapsed_us = 0
                self.sink.reset()
                if not self.buffer.seek(self.origin*SAMPLES*4):
                    raise RuntimeError("Seek PCM impossible")
                self.sink.start(self.buffer)
                if self.sink.error() != QtAudio.Error.NoError:
                    raise RuntimeError("Démarrage audio impossible")
                self.playing, self.preparing = True, False
                self.changed.emit()
            if self.pending is None:
                # En scrub, seule la position la plus récente compte ; suspendre la prélecture.
                target = self.missing(1 if self.scrubbing else 12 if self.playing or self.preparing else 8)
                if target is not None:
                    self.pending = ("frame", self.wanted_revision, target,
                                    self.worker.pool.submit(self.worker.graph.frame, target), time.perf_counter())

        def close(self):
            self.timer.stop()
            self.pause()
            self.buffer.close()
            self.worker.close()

        def report(self):
            return {"revision": self.wanted_revision, "active_revision": self.active_revision,
                    "rebuilds": self.rebuilds, "discarded_results": self.discarded,
                    "rebuild_ms": [round(x, 2) for x in self.rebuild_ms],
                    "images_delivered": self.delivered, "clock_skips": self.skipped,
                    "audio_position_delta_p95_ms": multi["p95"](self.drifts),
                    "transform_preview_images": self.transform_delivered,
                    "scrub_requests": self.scrub_requests, "scrub_images_delivered": self.scrub_delivered,
                    "scrub_release_to_exact_p95_ms": multi["p95"](self.scrub_final_ms),
                    "error": self.failure or None}

    return Controller()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--smoke", action="store_true")
    mode.add_argument("--projects", action="store_true", help="Lot 08A.1 : consulter les projets réels en lecture seule")
    args = parser.parse_args()
    if args.projects:
        return runpy.run_path(str(HERE/"studio_native_projects.py"))["main"]()
    isolate = runpy.run_path(str(HERE/"studio_native_poc.py"))["isolate_audio_plugins"]
    with tempfile.TemporaryDirectory(prefix="studio-native-edit-", ignore_cleanup_errors=True) as temp:
        folder = Path(temp)
        isolate(folder)
        import mlt7 as mlt
        if args.check:
            print(json.dumps(check(mlt, folder), ensure_ascii=False, indent=2))
            return 0
        export_ui=runpy.run_path(str(HERE/"studio_native_export_job.py"))["make_export_controller"]
        return editor["gui"](args.smoke, lambda b,e,s: make_controller(b,e,s,mlt,folder),
                             automation_edit=True, export_factory=lambda b:export_ui(b,folder))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (RuntimeError, ValueError, ImportError, OSError, subprocess.SubprocessError) as exc:
        print("POC 04B non qualifié : "+str(exc), file=sys.stderr)
        sys.exit(1)

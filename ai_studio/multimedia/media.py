"""Local-only fixture production and simulated transfer; never accepts URLs or paths."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess

from .catalog import validate_local, is_image, IMAGE_SIZES, is_audio, is_transcript
from .transcript_fixture import render_transcript, inspect_transcript
from .wav_fixture import render_wav, inspect_wav
from .png_fixture import render, inspect_png
from .contracts import Conflict, Request

MAX_FILE = 4 * 1024 * 1024
MAX_STORAGE = 128 * 1024 * 1024
RATIOS = {"16:9": (160,90), "9:16": (90,160), "1:1": (128,128)}
TOKEN = re.compile(r"[0-9a-f]{32}\Z")


class MediaError(RuntimeError):
    pass


def _digest(path):
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while True:
            data = stream.read(65536)
            if not data:
                break
            size += len(data)
            if size > MAX_FILE:
                raise MediaError("file_too_large")
            h.update(data)
    if not size:
        raise MediaError("empty_media")
    return h.hexdigest(), size


def _root(repository):
    root = repository.path.with_name(repository.path.name + ".media")
    root.mkdir(mode=0o700, exist_ok=True)
    if root.is_symlink() or not root.is_dir():
        raise MediaError("unsafe_storage")
    return root


def _quota(root):
    total = 0
    for folder in root.iterdir():
        if folder.is_symlink() or not folder.is_dir() or not TOKEN.fullmatch(folder.name):
            raise MediaError("unsafe_storage")
        for path in folder.iterdir():
            if path.is_symlink() or not path.is_file():
                raise MediaError("unsafe_storage")
            total += path.stat().st_size
    if total + 2 * MAX_FILE > MAX_STORAGE:
        raise MediaError("storage_limit")


def _tool(name):
    exe = shutil.which(name)
    if not exe:
        raise MediaError("ffmpeg_unavailable")
    return exe


def media_filename(request):
    return "result.json" if is_transcript(request) else "result.wav" if is_audio(request) else "result.png" if is_image(request) else "result.mp4"


def media_content_type(request):
    return "application/json" if is_transcript(request) else "audio/wav" if is_audio(request) else "image/png" if is_image(request) else "video/mp4"


def _generate(path, request):
    if is_image(request) or is_audio(request) or is_transcript(request):
        with path.open("xb") as stream:
            stream.write(render_transcript(request) if is_transcript(request) else render_wav(request) if is_audio(request) else render(request))
            stream.flush()
            os.fsync(stream.fileno())
        return
    width, height = RATIOS[request.ratio]
    # Only fixed lavfi inputs; no prompt, user path, URL, shell or GPU.
    command = [_tool("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error", "-n",
               "-f", "lavfi", "-i", f"color=c=blue:s={width}x{height}:r=12",
               "-t", str(request.duration), "-an", "-c:v", "libx264", "-threads", "1",
               "-pix_fmt", "yuv420p", "-fs", str(MAX_FILE), "-f", "mp4", str(path)]
    subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                   stderr=subprocess.DEVNULL, check=True, timeout=30)


def _inspect(path, request):
    digest, size = _digest(path)
    if is_transcript(request):
        try:
            with path.open("rb") as stream:
                info=inspect_transcript(stream.read(4097),request)
        except (ValueError,OSError):
            raise MediaError("invalid_media") from None
        return {"sha256":digest,"size_bytes":size,"width":0,"height":0,"duration_ms":info["source"]["duration_ms"]}
    if is_audio(request):
        try:
            with path.open("rb") as stream:
                info=inspect_wav(stream.read(MAX_FILE+1),request.duration)
        except (ValueError,OSError):
            raise MediaError("invalid_media") from None
        return {"sha256":digest,"size_bytes":size,"width":0,"height":0,"duration_ms":info["duration_ms"]}
    if is_image(request):
        try:
            with path.open("rb") as stream:
                data=stream.read(MAX_FILE+1)
            w,h=inspect_png(data,IMAGE_SIZES[request.ratio])
        except (ValueError, OSError):
            raise MediaError("invalid_media") from None
        return {"sha256":digest,"size_bytes":size,"width":w,"height":h,"duration_ms":0}
    command = [_tool("ffprobe"), "-v", "error", "-protocol_whitelist", "file",
               "-f", "mov", "-enable_drefs", "0", "-use_absolute_path", "0",
               "-show_entries", "stream=codec_name,codec_type,width,height:format=duration",
               "-of", "json", str(path)]
    probe = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, check=True, timeout=15)
    data = json.loads(probe.stdout)
    streams = data["streams"]
    w,h = RATIOS[request.ratio]
    duration_ms = round(float(data["format"]["duration"]) * 1000)
    if len(streams) != 1 or streams[0].get("codec_type") != "video" or streams[0].get("codec_name") != "h264":
        raise MediaError("invalid_media")
    if (streams[0].get("width"),streams[0].get("height")) != (w,h) or abs(duration_ms-request.duration*1000)>100:
        raise MediaError("invalid_media")
    return {"sha256":digest,"size_bytes":size,"width":w,"height":h,"duration_ms":duration_ms}


def _transfer(source, target, fail):
    total = 0
    with source.open("rb") as src, target.open("xb") as dst:
        while True:
            data = src.read(65536)
            if not data:
                break
            total += len(data)
            if total > MAX_FILE:
                raise MediaError("file_too_large")
            if fail:
                dst.write(data[:max(1,len(data)//2)])
                dst.flush()
                os.fsync(dst.fileno())
                raise MediaError("simulated_download_failure")
            dst.write(data)
        dst.flush()
        os.fsync(dst.fileno())


def download_demo(repository, job_id):
    with repository.operation_lock():
        job = repository.get(job_id)
        request = Request(**json.loads(job["request_json"]))
        validate_local(request)
        attempt = repository.begin_media(job_id)
        if attempt is None:
            raise Conflict("download_attempt_limit")
        token = attempt["token"]
        if not TOKEN.fullmatch(token):
            raise Conflict("invalid_media_token")
        if attempt["state"] == "verified":
            try:
                root = _root(repository)
            except (MediaError, OSError):
                raise Conflict("media_integrity") from None
            folder = root / token
            final = folder / media_filename(request)
            # Never silently replace a corrupted/missing previously published result.
            if folder.is_symlink() or final.is_symlink() or not final.is_file():
                raise Conflict("media_integrity")
            try:
                digest, size = _digest(final)
            except (MediaError, OSError):
                raise Conflict("media_integrity") from None
            if (digest,size) != (attempt["sha256"],attempt["size_bytes"]):
                raise Conflict("media_integrity")
            return attempt
        try:
            root = _root(repository)
            _quota(root)
            folder = root / token
            final = folder / media_filename(request)
            folder.mkdir(mode=0o700)
            source = folder / ("fixture.json" if is_transcript(request) else "fixture.wav" if is_audio(request) else "fixture.png" if is_image(request) else "fixture.mp4")
            part = folder / "transfer.part"
            _generate(source,request)
            _transfer(source,part,request.scenario=="download_failure" and attempt["attempt"]==1)
            metadata = _inspect(part,request)
            if _digest(source) != (metadata["sha256"],metadata["size_bytes"]):
                raise MediaError("transfer_integrity")
            if final.exists():
                raise MediaError("publication_conflict")
            # Unique private directory and mutex; no replacement of prior assets.
            part.rename(final)
        except MediaError as exc:
            return repository.finish_media(token,code=str(exc))
        except (OSError,ValueError,KeyError,TypeError,OverflowError,subprocess.SubprocessError):
            return repository.finish_media(token,code="local_media_error")
        # A crash before this commit leaves an unreferenced file, never auto-adopted.
        return repository.finish_media(token,metadata=metadata)

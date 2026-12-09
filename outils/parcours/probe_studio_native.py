"""Sonde facultative, sans installation, réseau, profil Command HQ ni média réel."""
import argparse
import json
import platform
import shutil
import subprocess
import sys
import time

MODULES = {
    "PySide6": ("QtCore", "QtQuick"),
    "mlt7": ("Factory", "Producer", "Consumer", "Tractor", "Playlist"),
    "mlt": ("Factory", "Producer", "Consumer", "Tractor", "Playlist"),
    "openshot": ("Timeline", "Clip", "FFmpegReader", "QtPlayer"),
}
CHILD = """
import importlib, json, sys
name, *symbols = sys.argv[1:]
m = importlib.import_module(name)
if name == 'PySide6':
    for symbol in symbols:
        importlib.import_module(name + '.' + symbol)
else:
    missing = [s for s in symbols if not hasattr(m, s)]
    if missing:
        raise RuntimeError('API manquante: ' + ', '.join(missing))
print(json.dumps({'version': str(getattr(m, '__version__', 'non exposee'))}))
"""


def run(args, timeout):
    start = time.perf_counter()
    try:
        result = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True,
                                text=True, errors="replace", timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "unavailable", "reason": type(exc).__name__}
    elapsed = round(time.perf_counter() - start, 3)
    if result.returncode:
        # Pas de chemins, variables d'environnement ou traces dans le rapport partageable.
        return {"status": "failed", "exit_code": result.returncode, "seconds": elapsed}
    return {"status": "ok", "seconds": elapsed, "stdout": result.stdout}


def module_probe(name, symbols):
    result = run([sys.executable, "-I", "-c", CHILD, name, *symbols], 20)
    if result["status"] == "ok":
        try:
            result["version"] = json.loads(result.pop("stdout").strip().splitlines()[-1])["version"]
        except (ValueError, KeyError, IndexError, TypeError):
            return {"status": "invalid_response"}
    return result


def baseline(ffmpeg):
    # Deux sources synthétiques, superposition et mixage audio, sans encodage ni fichier.
    args = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error",
            "-filter_complex_threads", "2", "-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=5",
            "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=5",
            "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=5",
            "-f", "lavfi", "-i", "sine=frequency=880:sample_rate=48000:duration=5",
            "-filter_complex", "[0:v][1:v]overlay=20:20[v];[2:a][3:a]amix=inputs=2[a]",
            "-map", "[v]", "-map", "[a]", "-t", "5", "-f", "null", "-"]
    result = run(args, 60)
    result.pop("stdout", None)
    return {"workload": "synthetic_ffmpeg_720p30_5s_overlay_amix_null", **result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", action="store_true", help="Test CPU FFmpeg synthetique, sans fichier")
    args = parser.parse_args()
    report = {"platform": platform.system(), "architecture": platform.machine(),
              "python": platform.python_version(), "modules": {}, "tools": {}}
    for name, symbols in MODULES.items():
        report["modules"][name] = module_probe(name, symbols)
    for name in ("ffmpeg", "ffprobe", "melt"):
        report["tools"][name] = {"on_path": shutil.which(name) is not None}
    if args.baseline:
        ffmpeg = shutil.which("ffmpeg")
        report["baseline"] = baseline(ffmpeg) if ffmpeg else {"status": "unavailable"}
    print(json.dumps(report, indent=2, ensure_ascii=True))


if __name__ == "__main__":
    main()

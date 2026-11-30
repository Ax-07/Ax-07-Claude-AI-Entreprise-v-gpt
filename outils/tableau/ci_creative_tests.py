"""Mandatory real FFmpeg/FFprobe smoke check and no media skip in CI.

Reuses the Studio CI principle, but keeps Cloud's original unittest discovery
and contract patterns. No external provider, new dependency or media mock.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


def check_tools():
    binaries={name:shutil.which(name) for name in ("ffmpeg","ffprobe")}
    print("CI media tools:",binaries,flush=True)
    if not all(binaries.values()):
        print("CI: FFmpeg et FFprobe obligatoires",file=sys.stderr)
        return False
    try:
        for path in binaries.values():
            subprocess.run([path,"-version"],check=True,timeout=30,stdin=subprocess.DEVNULL)
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/"probe.mp4"
            subprocess.run([binaries["ffmpeg"],"-nostdin","-v","error","-f","lavfi","-i",
                            "color=c=blue:s=160x90:r=12","-t","1","-an","-c:v","libx264",
                            "-threads","1","-pix_fmt","yuv420p",str(path)],
                           check=True,timeout=30,stdin=subprocess.DEVNULL)
            probe=subprocess.run([binaries["ffprobe"],"-v","error","-show_entries",
                                  "stream=codec_name,codec_type,width,height",
                                  "-of","json",str(path)],check=True,timeout=30,
                                 stdin=subprocess.DEVNULL,stdout=subprocess.PIPE)
            streams=json.loads(probe.stdout)["streams"]
            if len(streams)!=1 or any(streams[0].get(k)!=v for k,v in
                    {"codec_name":"h264","codec_type":"video","width":160,"height":90}.items()):
                raise ValueError("unexpected probe result")
    except (OSError,subprocess.SubprocessError,ValueError,TypeError,KeyError) as exc:
        print(f"CI: recette FFmpeg/FFprobe impossible ({type(exc).__name__})",file=sys.stderr)
        return False
    print("CI: FFmpeg et FFprobe exécutés ; H.264 réel généré et sondé",flush=True)
    return True


def forbidden_skip(test,reason):
    message=str(reason).casefold()
    return ("ffmpeg" in message or "ffprobe" in message
            or test.id().startswith(("test_multimedia_", "contracts_finance_backup.")))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-tools",action="store_true")
    parser.add_argument("--pattern",default="test*.py")
    args=parser.parse_args()
    if not check_tools():
        return 1
    if args.check_tools:
        return 0
    sys.path.insert(0,str(Path.cwd()))
    suite=unittest.defaultTestLoader.discover("tests",pattern=args.pattern)
    result=unittest.TextTestRunner(verbosity=2).run(suite)
    invalid=[(test,reason) for test,reason in result.skipped if forbidden_skip(test,reason)]
    for test,reason in invalid:
        print(f"CI: recette média obligatoire ignorée : {test.id()} ({reason})",file=sys.stderr)
    return 0 if result.wasSuccessful() and not invalid and result.testsRun else 1


if __name__=="__main__":
    sys.exit(main())

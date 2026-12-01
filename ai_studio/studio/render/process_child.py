"""Superviseur interne Windows : barrière de démarrage avant création du descendant."""
import subprocess
import sys


def main():
    if len(sys.argv)<2 or sys.stdin.buffer.read(1)!=b"1":
        return 2
    # stdin du descendant fermé ; stdout/stderr hérités du superviseur.
    return subprocess.call(sys.argv[1:],stdin=subprocess.DEVNULL)


if __name__=="__main__":
    raise SystemExit(main())

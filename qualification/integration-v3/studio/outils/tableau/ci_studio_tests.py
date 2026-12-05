"""CI Studio : les outils réels et les recettes médias ne sont pas facultatifs."""
import argparse
import subprocess
import sys
import unittest

from ai_studio import video


def check_tools():
    status = video.tools_status(None)
    print(status, flush=True)
    for name in ("ffmpeg", "ffprobe"):
        path = status[name]
        if not path:
            print(f"CI: {name} introuvable ; aucune validation réelle possible", file=sys.stderr)
            return False
        try:
            subprocess.run([path, "-version"], check=True, timeout=30,
                           stdin=subprocess.DEVNULL)
        except (OSError, subprocess.SubprocessError) as exc:
            print(f"CI: {name} inutilisable : {exc}", file=sys.stderr)
            return False
    return True


def forbidden_skip(test, reason):
    """Le skip Windows Job Object sous Linux reste légitime."""
    message = str(reason).casefold()
    return ("ffmpeg" in message or "ffprobe" in message
            or test.id().startswith("test_studio_arrangement_h2."))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-tools", action="store_true")
    args = parser.parse_args()
    if not check_tools():
        return 1
    if args.check_tools:
        return 0
    suite = unittest.defaultTestLoader.discover("tests")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    invalid = [(test, reason) for test, reason in result.skipped if forbidden_skip(test, reason)]
    for test, reason in invalid:
        print(f"CI: recette réelle obligatoire ignorée : {test.id()} ({reason})", file=sys.stderr)
    return 0 if result.wasSuccessful() and not invalid and result.testsRun else 1


if __name__ == "__main__":
    sys.exit(main())

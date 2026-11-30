"""Scoped Python socket egress guard for the dedicated development executable.
Not an OS sandbox, and does not control separately launched browser/FFmpeg.
"""
import sys

LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})


def enforce_local_socket(event, args):
    if event in {"socket.connect", "socket.bind", "socket.sendto"}:
        address = args[1]
        if not isinstance(address, tuple) or not address or address[0] not in {"127.0.0.1", "::1"}:
            raise PermissionError("Development launcher: non-loopback socket refused")
    elif event in {"socket.getaddrinfo", "socket.gethostbyname", "socket.gethostbyname_ex",
                   "socket.gethostbyaddr"}:
        if args[0] not in LOOPBACK:
            raise PermissionError("Development launcher: external name lookup refused")


def install():
    sys.addaudithook(enforce_local_socket)

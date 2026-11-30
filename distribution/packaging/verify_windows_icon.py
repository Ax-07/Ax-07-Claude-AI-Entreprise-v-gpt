"""Check embedded icon image bytes without executing the PE or using third-party tools."""
import ctypes as c
from ctypes import wintypes as w
from pathlib import Path
import struct
import sys


def expected_images(path):
    raw = path.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", raw)
    assert (reserved, kind) == (0, 1) and count >= 4
    images = {}
    for i in range(count):
        width, height, _, _, planes, bits, size, offset = struct.unpack_from("<BBBBHHII", raw, 6 + 16 * i)
        assert width == height and planes == 1 and bits == 32
        assert offset >= 6 + 16 * count and offset + size <= len(raw)
        images[width or 256] = raw[offset:offset + size]
    return images


def check(exe, expected):
    k = c.WinDLL("kernel32", use_last_error=True)
    cbtype = c.WINFUNCTYPE(w.BOOL, w.HMODULE, c.c_void_p, c.c_void_p, w.LPARAM)
    def api(name, args, restype):
        f = getattr(k, name)
        f.argtypes, f.restype = args, restype
        return f
    load = api("LoadLibraryExW", [w.LPCWSTR, w.HANDLE, w.DWORD], w.HMODULE)
    free = api("FreeLibrary", [w.HMODULE], w.BOOL)
    enum = api("EnumResourceNamesW", [w.HMODULE, c.c_void_p, cbtype, w.LPARAM], w.BOOL)
    find = api("FindResourceW", [w.HMODULE, c.c_void_p, c.c_void_p], w.HANDLE)
    size = api("SizeofResource", [w.HMODULE, w.HANDLE], w.DWORD)
    load_res = api("LoadResource", [w.HMODULE, w.HANDLE], w.HANDLE)
    lock = api("LockResource", [w.HANDLE], c.c_void_p)
    module = load(str(exe.resolve()), None, 2 | 32)
    assert module, "Cannot map PE as data"
    matches = []
    errors = []
    def read(name, kind):
        info = find(module, name, kind)
        assert info
        length = size(module, info)
        data = lock(load_res(module, info))
        assert data and length
        return c.string_at(data, length)
    @cbtype
    def visit(mod, kind, name, unused):
        try:
            group = read(name, 14)
            reserved, typ, count = struct.unpack_from("<HHH", group)
            assert (reserved, typ) == (0, 1)
            matched = set()
            for i in range(count):
                width, height, _, _, planes, bits, length, rid = struct.unpack_from("<BBBBHHIH", group, 6 + 14 * i)
                raw = read(rid, 3)
                if width == height and len(raw) == length and raw == expected.get(width or 256):
                    matched.add(width or 256)
            matches.append(matched)
        except Exception as exc:
            errors.append(type(exc).__name__)
        return True
    try:
        assert enum(module, 14, visit, 0)
        assert not errors, "Malformed icon resource"
        assert any(set(expected) == matched for matched in matches), "HQ icon sizes missing from PE"
    finally:
        assert free(module)
    print("COMMANDHQ PE HQ ICON VERIFIED", exe.name)


if __name__ == "__main__":
    check(Path(sys.argv[1]), expected_images(Path(__file__).with_name("commandhq.ico")))

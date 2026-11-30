"""Identité de fichier par descripteur, compatible POSIX et NTFS.

Sous Windows, stat(path) et fstat(fd) ne garantissent pas la même représentation
des identifiants et dates. Ne jamais ignorer une différence en désactivant le
contrôle : comparer deux descripteurs avec la même API native.
"""
import os
import stat

from .models import require
from .security import checked

OPEN_FLAGS = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)


def posix_identity(st):
    require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1, "Fichier de stockage invalide")
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


if os.name == "nt":
    import ctypes
    from ctypes import wintypes
    import msvcrt

    class _FileInfo(ctypes.Structure):
        _fields_ = [
            ("attributes", wintypes.DWORD),
            ("creation", wintypes.FILETIME),
            ("access", wintypes.FILETIME),
            ("write", wintypes.FILETIME),
            ("volume", wintypes.DWORD),
            ("size_high", wintypes.DWORD),
            ("size_low", wintypes.DWORD),
            ("links", wintypes.DWORD),
            ("index_high", wintypes.DWORD),
            ("index_low", wintypes.DWORD),
        ]

    _get_info = ctypes.WinDLL("kernel32", use_last_error=True).GetFileInformationByHandle
    _get_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(_FileInfo)]
    _get_info.restype = wintypes.BOOL

    def _time(value):
        return (value.dwHighDateTime << 32) | value.dwLowDateTime

    def descriptor_identity(fd):
        st = os.fstat(fd)
        require(stat.S_ISREG(st.st_mode), "Fichier de stockage invalide")
        info = _FileInfo()
        if not _get_info(msvcrt.get_osfhandle(fd), ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        # Refus des répertoires, reparse points, périphériques et hardlinks.
        require(not info.attributes & (0x10 | 0x40 | 0x400) and info.links == 1,
                "Fichier de stockage invalide")
        index = (info.index_high << 32) | info.index_low
        size = (info.size_high << 32) | info.size_low
        require(index != 0 and size == st.st_size, "Identité de fichier indisponible")
        return info.volume, index, size, _time(info.write), _time(info.creation)

else:
    def descriptor_identity(fd):
        return posix_identity(os.fstat(fd))


def verify_path(path, identity):
    """Le nom doit désigner le fichier ouvert, sans suivre de lien autorisé."""
    path = checked(path, "file")
    if os.name == "nt":
        fd = os.open(path, OPEN_FLAGS)
        try:
            require(descriptor_identity(fd) == identity, "Média modifié")
        finally:
            os.close(fd)
        checked(path, "file")
    else:
        require(posix_identity(path.lstat()) == identity, "Média modifié")

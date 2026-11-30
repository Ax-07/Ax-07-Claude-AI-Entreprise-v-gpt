"""Cycle de vie FFmpeg. Sous Windows, le relais et ses descendants sont confinés
dans un Job Object avant que le superviseur soit autorisé à créer un enfant.
Aucun taskkill global, aucun arrêt par nom de processus.
"""
from contextlib import contextmanager
import os
import subprocess
import sys
import time

from ..models import StudioError


class ProcessUnconfirmed(StudioError):
    """Impossible de prouver l'arrêt : garder le job actif et bloquer la file."""


if os.name == "nt":
    import ctypes as C
    from ctypes import wintypes as W

    class BasicLimit(C.Structure):
        _fields_ = [
            ("PerProcessUserTimeLimit", C.c_int64), ("PerJobUserTimeLimit", C.c_int64),
            ("LimitFlags", W.DWORD), ("MinimumWorkingSetSize", C.c_size_t),
            ("MaximumWorkingSetSize", C.c_size_t), ("ActiveProcessLimit", W.DWORD),
            ("Affinity", C.c_size_t), ("PriorityClass", W.DWORD), ("SchedulingClass", W.DWORD)]

    class IoCounters(C.Structure):
        _fields_ = [(name,C.c_uint64) for name in (
            "ReadOperationCount","WriteOperationCount","OtherOperationCount",
            "ReadTransferCount","WriteTransferCount","OtherTransferCount")]

    class ExtendedLimit(C.Structure):
        _fields_ = [("BasicLimitInformation",BasicLimit),("IoInfo",IoCounters),
                    ("ProcessMemoryLimit",C.c_size_t),("JobMemoryLimit",C.c_size_t),
                    ("PeakProcessMemoryUsed",C.c_size_t),("PeakJobMemoryUsed",C.c_size_t)]

    class Accounting(C.Structure):
        _fields_ = [(name,C.c_int64) for name in (
            "TotalUserTime","TotalKernelTime","ThisPeriodTotalUserTime","ThisPeriodTotalKernelTime")] + [
            (name,W.DWORD) for name in ("TotalPageFaultCount","TotalProcesses","ActiveProcesses","TotalTerminatedProcesses")]

    _kernel = C.WinDLL("kernel32",use_last_error=True)

    def bind(name, result, *args):
        f=getattr(_kernel,name);f.restype=result;f.argtypes=list(args);return f

    _create=bind("CreateJobObjectW",W.HANDLE,C.c_void_p,W.LPCWSTR)
    _set=bind("SetInformationJobObject",W.BOOL,W.HANDLE,C.c_int,C.c_void_p,W.DWORD)
    _assign=bind("AssignProcessToJobObject",W.BOOL,W.HANDLE,W.HANDLE)
    _query=bind("QueryInformationJobObject",W.BOOL,W.HANDLE,C.c_int,C.c_void_p,W.DWORD,C.c_void_p)
    _terminate=bind("TerminateJobObject",W.BOOL,W.HANDLE,W.UINT)
    _close=bind("CloseHandle",W.BOOL,W.HANDLE)
    _open=bind("OpenProcess",W.HANDLE,W.DWORD,W.BOOL,W.DWORD)

    def check(value):
        if not value:
            raise OSError(C.get_last_error(),"Gestion du Job Object Windows impossible")
        return value

    class WindowsJob:
        def __init__(self):
            self.handle=check(_create(None,None))
            try:
                limits=ExtendedLimit()
                limits.BasicLimitInformation.LimitFlags=0x2000  # KILL_ON_JOB_CLOSE
                check(_set(self.handle,9,C.byref(limits),C.sizeof(limits)))
            except BaseException:
                self.close()
                raise

        def attach(self,proc):
            # Le superviseur attend un octet sur stdin, donc pas de descendant à cet instant.
            handle=check(_open(0x0100 | 0x0001,False,proc.pid))  # SET_QUOTA | TERMINATE
            try:
                check(_assign(self.handle,handle))
            finally:
                _close(handle)

        def active(self):
            info=Accounting()
            check(_query(self.handle,1,C.byref(info),C.sizeof(info),None))
            return info.ActiveProcesses

        def stop(self):
            if self.active():
                check(_terminate(self.handle,1))
            end=time.monotonic()+15
            while self.active():
                if time.monotonic()>=end:
                    raise ProcessUnconfirmed("Arrêt des processus FFmpeg non confirmé")
                time.sleep(.05)

        def close(self):
            if self.handle:
                _close(self.handle)
                self.handle=None


def _stop_direct(proc):
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
        else:
            proc.wait(timeout=1)
    except (OSError,subprocess.TimeoutExpired):
        raise ProcessUnconfirmed("Arrêt du processus FFmpeg non confirmé") from None


@contextmanager
def managed_process(args, stdout, stderr, cwd=None):
    if os.name!="nt":
        proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=stdout,stderr=stderr,cwd=cwd)
        try:
            yield proc
        finally:
            _stop_direct(proc)
        return
    job=WindowsJob()
    proc=None
    attached=False
    try:
        # Le module n'exécute rien avant la réception du signal de démarrage.
        proc=subprocess.Popen([sys.executable,os.path.join(os.path.dirname(os.path.abspath(__file__)),"process_child.py"),*args],
                              stdin=subprocess.PIPE,stdout=stdout,stderr=stderr,cwd=cwd)
        job.attach(proc)
        attached=True
        proc.stdin.write(b"1")
        proc.stdin.flush()
        proc.stdin.close()
        yield proc
        # Un superviseur terminé avec des descendants actifs n'est pas un succès.
        if proc.poll() is not None and job.active():
            raise StudioError("FFmpeg : processus descendants encore actifs")
    finally:
        try:
            if proc is not None:
                if attached:
                    try:
                        job.stop()
                        proc.wait(timeout=10)
                    except (OSError,subprocess.TimeoutExpired):
                        raise ProcessUnconfirmed("Arrêt des processus FFmpeg non confirmé") from None
                else:
                    _stop_direct(proc)
        finally:
            try:
                if proc is not None and proc.stdin is not None and not proc.stdin.closed:
                    proc.stdin.close()
            finally:
                job.close()

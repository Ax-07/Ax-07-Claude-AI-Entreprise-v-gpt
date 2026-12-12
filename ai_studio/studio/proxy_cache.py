"""Private, bounded, in-process cache. Never expose a cached path to MLT."""
from collections import OrderedDict
import hashlib
from pathlib import Path
import shutil
import tempfile
from threading import RLock
from .project_media_transport import _check

MAX_CACHE=512*1024*1024
MAX_ENTRIES=64


def digest(path,cancel,deadline):
    h=hashlib.sha256()
    with path.open("rb") as f:
        while True:
            _check(cancel,deadline)
            chunk=f.read(1024*1024)
            if not chunk:
                return h.hexdigest()
            h.update(chunk)


class ProxyCache:
    def __init__(self,limit=MAX_CACHE):
        self.limit=limit
        self.lock=RLock()
        self.directory=tempfile.TemporaryDirectory(prefix="studio-proxy-cache-")
        self.root=Path(self.directory.name)
        self.entries=OrderedDict()
        self.size=0
        self.closed=False

    def close(self):
        with self.lock:
            self.closed=True
            self.entries.clear()
            self.size=0
            self.directory.cleanup()

    def _remove(self,key):
        path,size,_,_=self.entries.pop(key)
        self.size-=size
        path.unlink(missing_ok=True)

    def restore(self,key,target,cancel,deadline):
        with self.lock:
            if self.closed or key not in self.entries:
                return None
            path,size,checksum,meta=self.entries[key]
            try:
                if path.stat().st_size!=size or digest(path,cancel,deadline)!=checksum:
                    self._remove(key)
                    return None
                shutil.copyfile(path,target)
                _check(cancel,deadline)
            except OSError:
                target.unlink(missing_ok=True)
                self._remove(key)
                return None
            self.entries.move_to_end(key)
            return dict(meta)

    def remember(self,key,source,meta,cancel,deadline):
        with self.lock:
            if self.closed or key in self.entries:
                return
            size=source.stat().st_size
            if size>self.limit:
                return
            checksum=digest(source,cancel,deadline)
            while self.entries and (self.size+size>self.limit or len(self.entries)>=MAX_ENTRIES):
                self._remove(next(iter(self.entries)))
            path=self.root/(hashlib.sha256(repr(key).encode()).hexdigest()+source.suffix)
            try:
                shutil.copyfile(source,path)
                _check(cancel,deadline)
            except BaseException:
                path.unlink(missing_ok=True)
                raise
            self.entries[key]=(path,size,checksum,dict(meta))
            self.size+=size

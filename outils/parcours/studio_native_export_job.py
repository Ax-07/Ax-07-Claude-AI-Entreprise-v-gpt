"""Export local des seules fixtures du Studio natif, hors thread GUI."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import tempfile
import threading
import time

export = runpy.run_path(str(Path(__file__).with_name("studio_automation_export.py")))


class Cancelled(RuntimeError):
    pass


def progress_value(path, end):
    """Progression FFmpeg, en indices d'images ; jamais 100 avant validation."""
    try:
        # Fichier privé, borné par la durée du processus.
        lines=path.read_text(encoding="ascii",errors="replace").splitlines()
        frames=[int(line.split("=",1)[1]) for line in lines if line.startswith("frame=")
                and line.split("=",1)[1].strip().isdigit()]
        return min(89,max(5,5+84*max(frames,default=0)//end))
    except FileNotFoundError:
        return 5


def destination_path(value):
    path=Path(value)
    if not path.is_absolute() or path.suffix.lower()!=".mp4" or not path.parent.is_dir():
        raise ValueError("Choisir un fichier MP4 dans un dossier existant")
    if os.path.lexists(path):
        raise FileExistsError("Le fichier existe déjà : choisir un autre nom")
    return path


def publish_exclusive(source,destination,check,commit_lock,on_commit=lambda:None):
    """Préparer sur le volume cible, puis publier sans remplacement.

    Le verrou rend annulation et remise du fichier mutuellement exclusives.
    Windows : rename refuse une destination existante ; POSIX : lien exclusif.
    Un volume ne supportant pas cette opération échoue sans écrasement.
    """
    fd,name=tempfile.mkstemp(prefix=".studio-export-",suffix=".part",dir=destination.parent)
    staged=Path(name)
    try:
        with os.fdopen(fd,"wb") as target,source.open("rb") as src:
            while True:
                check()
                data=src.read(1024*1024)
                if not data:
                    break
                target.write(data)
            target.flush()
            os.fsync(target.fileno())
        with commit_lock:
            check()
            if os.name=="nt":
                os.rename(staged,destination)
            else:
                os.link(staged,destination)
            on_commit()
    finally:
        staged.unlink(missing_ok=True)


class ExportJob:
    def __init__(self,doc,revision,media,destination):
        self.doc=deepcopy(doc)
        self.revision=revision
        self.media=Path(media)
        self.destination=destination_path(destination)
        self.cancelled=threading.Event()
        self.lock=threading.Lock()
        self.state={"phase":"Préparation","progress":0}
        self.committed=False

    def update(self,phase,progress):
        with self.lock:
            self.state={"phase":phase,"progress":max(self.state["progress"],progress)}

    def status(self):
        with self.lock:
            return dict(self.state)

    def cancel(self):
        with self.lock:
            if not self.committed:
                self.cancelled.set()

    def mark_committed(self):
        # Appelé sous le verrou de publication.
        self.committed=True

    def check(self):
        if self.cancelled.is_set():
            raise Cancelled("Export annulé")

    def run_process(self,args,*,capture=False,timeout=120,on_poll=None):
        self.check()
        started=time.monotonic()
        # communicate avec timeout draine les deux pipes et évite les blocages.
        with subprocess.Popen(args,stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE if capture else subprocess.DEVNULL,
                              stderr=subprocess.PIPE) as process:
            try:
                while True:
                    self.check()
                    if time.monotonic()-started>timeout:
                        raise RuntimeError("Délai FFmpeg dépassé")
                    try:
                        out,err=process.communicate(timeout=.1)
                        break
                    except subprocess.TimeoutExpired:
                        if on_poll:
                            on_poll()
                self.check()
                if process.returncode:
                    raise RuntimeError("FFmpeg/FFprobe : "+err.decode("utf-8","replace")[-1500:])
                return out
            finally:
                if process.poll() is None:
                    try:
                        process.terminate()
                    except ProcessLookupError:
                        pass
                    try:
                        process.communicate(timeout=2)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.communicate()

    def run(self):
        self.check()
        with tempfile.TemporaryDirectory(prefix="studio-export-job-",ignore_cleanup_errors=True) as tmp:
            folder=Path(tmp)
            for name in export["native"]["FILES"].values():
                self.check()
                shutil.copyfile(self.media/name,folder/name)
            self.update("Compilation des automations",3)
            command,output,end=export["compile_fixture"](self.doc,folder,self.check,runner=self.run_process)
            progress=folder/"progress.txt"
            command[-1:-1]=["-progress",str(progress),"-nostats"]
            self.update("Encodage",5)
            self.run_process(command,on_poll=lambda:self.update("Encodage",progress_value(progress,end)))
            self.update("Vérification du MP4",90)
            info=export["verify_metadata"](output,end,runner=self.run_process)
            video=next(s for s in info["streams"] if s["codec_type"]=="video")
            if int(video.get("nb_frames",-1))!=end:
                raise RuntimeError("Nombre d'images exportées incorrect")
            self.run_process(export["ffmpeg"]("-xerror","-i",str(output),
                "-map","0:v:0","-map","0:a:0","-f","null","-"))
            self.update("Enregistrement du fichier vérifié",98)
            # Le worker est seul à remettre le fichier ; cancel ne peut plus
            # retirer une remise déjà effectuée. Aucune destination partielle.
            size=output.stat().st_size
            publish_exclusive(output,self.destination,self.check,self.lock,self.mark_committed)
        self.update("Export terminé",100)
        return {"revision":self.revision,"path":str(self.destination),"frames":end,"bytes":size}


def make_export_controller(bridge,media):
    from PySide6.QtCore import QObject,Property,Signal,Slot,QTimer,QUrl

    class ExportController(QObject):
        changed=Signal()

        def __init__(self):
            super().__init__()
            self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="studio-export")
            self.job=self.future=None
            self._busy=False
            self._phase="Prêt"
            self._progress=0
            self._revision=-1
            self._result=""
            self._error=""
            self.timer=QTimer(self)
            self.timer.setInterval(100)
            self.timer.timeout.connect(self.poll)

        @Property(bool,notify=changed)
        def busy(self): return self._busy
        @Property(str,notify=changed)
        def phase(self): return self._phase
        @Property(int,notify=changed)
        def progress(self): return self._progress
        @Property(int,notify=changed)
        def revision(self): return self._revision
        @Property(str,notify=changed)
        def resultPath(self): return self._result
        @Property(str,notify=changed)
        def error(self): return self._error

        @Slot(QUrl)
        def start(self,url):
            if self._busy:
                return
            self._result=self._error=""
            self._progress=0
            try:
                if not url.isLocalFile():
                    raise ValueError("Destination locale obligatoire")
                if bridge.av is None or not bridge.av.worker.generated:
                    raise ValueError("Attendre la génération des médias de démonstration")
                self.job=ExportJob(bridge.model.document,bridge.revision,media,url.toLocalFile())
                self._revision=self.job.revision
                self._busy=True
                self._phase="Préparation"
                self.future=self.pool.submit(self.job.run)
                self.timer.start()
            except (ValueError,OSError,RuntimeError) as exc:
                self._busy=False
                self._phase="Échec"
                self._error=str(exc)
            self.changed.emit()

        @Slot()
        def cancel(self):
            if self._busy and self.job:
                self.job.cancel()
                self._phase="Annulation demandée"
                self.changed.emit()

        def poll(self):
            if self.future is None:
                return
            if not self.future.done():
                state=self.job.status()
                if not self.job.cancelled.is_set():
                    self._phase,self._progress=state["phase"],state["progress"]
                self.changed.emit()
                return
            try:
                result=self.future.result()
                self._result=result["path"]
                self._phase="Export terminé"
                self._progress=100
            except Cancelled:
                self._phase="Export annulé"
                self._progress=0
            except Exception as exc:
                self._phase="Échec de l'export"
                self._error=str(exc)
            self.future=self.job=None
            self._busy=False
            self.timer.stop()
            self.changed.emit()

        def close(self):
            self.timer.stop()
            if self.job is not None:
                self.job.cancel()
            self.pool.shutdown(wait=True,cancel_futures=True)

    return ExportController()

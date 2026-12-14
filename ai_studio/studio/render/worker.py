"""Un export par appel : commande `render-next` ou rendu automatique du moteur (`auto.py`). Aucun agent, aucune exécution shell."""
import hashlib
import os
import time

from ..models import StudioError, require
from ..security import checked, sync_dir
from ..stream import verified_blob, CHUNK
from ..file_identity import descriptor_identity
from .ffmpeg import command, audio_present, validate_output, MAX_OUTPUT
from .process import managed_process, ProcessUnconfirmed
from .planner import require_render_rights
import shutil

MAX_DISK=8*1024*1024*1024
MAX_SECONDS=1800
WORK_NAME="inputs-work"
STOPPED="Rendu interrompu par l'arrêt du moteur : remettre l'export en file"


class CleanupUnconfirmed(StudioError):
    """Arrêt confirmé, mais nettoyage non confirmé : aucun état terminal."""


def cleanup_inputs(temp):
    # Seulement le dossier de travail exclusif de ce job. Une attente bornée
    # couvre la libération différée des handles Windows après l'arrêt confirmé.
    for attempt in range(21):
        try:
            checked(temp,"dir")
            try:
                temp.lstat()
            except FileNotFoundError:
                return
            shutil.rmtree(temp)
            # Ne jamais traiter un retour de rmtree comme une preuve suffisante.
            try:
                temp.lstat()
            except FileNotFoundError:
                return
            raise CleanupUnconfirmed("Dossier temporaire encore présent ; récupération requise")
        except OSError as exc:
            if getattr(exc,"winerror",None) in (5,32,33,145) and attempt<20:
                time.sleep(.2)
                continue
            raise CleanupUnconfirmed("Nettoyage du dossier temporaire non confirmé ; récupération requise") from exc
        except StudioError as exc:
            if isinstance(exc,CleanupUnconfirmed):
                raise
            raise CleanupUnconfirmed("Dossier temporaire non sûr ; récupération requise") from exc


def disk_usage(root):
    total=0
    for path in checked(root,"dir").iterdir():
        checked(path,"dir")
        for p in path.iterdir():
            # Les snapshots après interruption restent comptabilisés.
            if p.is_dir():
                checked(p,"dir")
                for f in p.iterdir():
                    total+=checked(f,"file").stat().st_size
            else:
                total+=checked(p,"file").stat().st_size
    return total


def copy_inputs(queue,job,temp):
    plan=job["plan"]
    unique={c["asset_id"]:c for c in plan["clips"] if c["asset_id"] is not None}
    from .audio import automated_entries
    from .automation_audio import plan_audio
    entries=automated_entries(plan)
    budget=plan_audio([c for _,c in entries],plan["duration_ticks"])[1] if entries else 0
    require(disk_usage(queue.root)+sum(c["size"] for c in unique.values())+MAX_OUTPUT+24*1024*1024+budget<=MAX_DISK,
            "Quota physique des exports atteint")
    paths={}
    for aid,c in unique.items():
        if queue.progress(job["id"],0):
            raise StudioError("Export annulé")
        with verified_blob(queue.store,aid) as (source,asset,identity):
            require(all(c[k]==asset[k] for k in ("sha256","suffix","size","kind")),"Source du plan modifiée")
            dest=temp/(aid+asset["suffix"])
            h=hashlib.sha256()
            remaining=asset["size"]
            with dest.open("xb") as target:
                while remaining:
                    if remaining%(8*1024*1024)<CHUNK and queue.progress(job["id"],0):
                        raise StudioError("Export annulé")
                    require(descriptor_identity(source.fileno())==identity,"Source modifiée")
                    block=source.read(min(CHUNK,remaining))
                    require(bool(block),"Source tronquée")
                    target.write(block);h.update(block);remaining-=len(block)
                target.flush()
                os.fsync(target.fileno())
            require(descriptor_identity(source.fileno())==identity and h.hexdigest()==asset["sha256"],"Source modifiée")
            paths[aid]=dest
    return paths


def run_process(queue,job,args,folder,should_stop=None):
    progress_path=folder/"progress.txt"
    errors_path=folder/"errors.txt"
    started=time.monotonic()
    value=0
    with progress_path.open("xb") as progress,errors_path.open("xb") as errors:
        with managed_process(args,progress,errors,cwd=folder.resolve()) as proc:
            while proc.poll() is None:
                if progress_path.stat().st_size>4*1024*1024 or errors_path.stat().st_size>4*1024*1024:
                    raise StudioError("Journal FFmpeg hors quota")
                with progress_path.open("rb") as reader:
                    reader.seek(max(0,progress_path.stat().st_size-8192))
                    lines=reader.read(16384).decode("ascii","ignore").splitlines()
                for line in lines:
                    if line.startswith("out_time_us="):
                        raw=line.split("=",1)[1]
                        if raw.isdigit():
                            # out_time_us * 240000 / 1e6 / duration_ticks * 100
                            value=max(value,int(int(raw)*24/job["plan"]["duration_ticks"]))
                if queue.progress(job["id"],value):
                    raise StudioError("Export annulé")
                if should_stop is not None and should_stop():
                    raise StudioError(STOPPED)
                if time.monotonic()-started>MAX_SECONDS:
                    raise StudioError("Délai de rendu dépassé")
                time.sleep(.2)
            require(proc.returncode==0,"FFmpeg : échec du rendu (journal local)")


def run_one(cfg,queue,should_stop=None):
    with queue.worker_gate():
        job=queue.claim()
        if job is None:
            return None
        jid=job["id"]
        try:
            from ..integration import source_scope
            ids={clip["asset_id"] for clip in job["plan"]["clips"] if clip["asset_id"] is not None}
            with source_scope(queue.store,ids),queue.store.transaction() as conn:
                require_render_rights(conn,job["plan"])
            folder=queue.root/jid
            folder.mkdir(mode=0o700)  # jamais réutiliser un dossier existant
            output=folder/"result.pending.mp4"
            temp=folder/WORK_NAME
            temp.mkdir(mode=0o700)  # création exclusive dans le nouveau dossier du job
            confirmed=True
            try:
                paths=copy_inputs(queue,job,temp)
                has_audio=[]
                audio_cache={}
                for c in job["plan"]["clips"]:
                    if queue.progress(jid,0):
                        raise StudioError("Export annulé")
                    aid=c["asset_id"]
                    if aid is None:
                        has_audio.append(False)
                        continue
                    if aid not in audio_cache:
                        audio_cache[aid]=audio_present(cfg,c,paths[aid])
                    has_audio.append(audio_cache[aid])
                if queue.progress(jid,0):
                    raise StudioError("Export annulé")
                from .captions import prepare
                prepare(cfg,job["plan"],temp)
                from .audio import automated_entries
                from .automation_audio import write_controls
                entries=automated_entries(job["plan"])
                if entries:
                    deadline=time.monotonic()+MAX_SECONDS
                    def check_controls():
                        if queue.progress(jid,0):
                            raise StudioError("Export annulé")
                        if should_stop is not None and should_stop():
                            raise StudioError(STOPPED)
                        require(time.monotonic()<deadline,"Délai de préparation audio dépassé")
                    gains=write_controls([c for _,c in entries],job["plan"]["duration_ticks"],temp,check=check_controls)
                    controls=dict(zip((n for n,_ in entries),gains))
                else:
                    controls={}
                visual=any(c.get("automation") and c["kind"] in ("video","image") for c in job["plan"]["clips"])
                options={}
                if controls:
                    options["controls"]=controls
                if visual:
                    options["graph_path"]=temp/"render.ffgraph"
                args=command(cfg,job["plan"],paths,has_audio,output,**options)
                run_process(queue,job,args,folder,should_stop)
                if queue.progress(jid,99):
                    raise StudioError("Export annulé")
                result=validate_output(cfg,job["plan"],output)
                with output.open("r+b") as f:
                    os.fsync(f.fileno())
                sync_dir(folder)
            except ProcessUnconfirmed:
                confirmed=False
                raise
            finally:
                if confirmed:
                    cleanup_inputs(temp)
            sync_dir(queue.root)
            result["filename"]=jid+"/result.mp4"
            def publish():
                # Publication exclusive, sous la transaction qui tranche la course avec Annuler.
                final=folder/"result.mp4"
                os.link(output,final)
                output.unlink()  # seulement le fichier temporaire créé pour cet export
                sync_dir(folder)
            # La publication est sérialisée avec les changements de droits locaux.
            with source_scope(queue.store,ids),queue.store.transaction(True) as conn:
                require_render_rights(conn,job["plan"])
                return queue.finish(jid,result=result,publish=publish)
        except (ProcessUnconfirmed,CleanupUnconfirmed) as exc:
            # Aucun statut terminal sans preuve d’arrêt ET de nettoyage.
            queue.block(jid,str(exc))
            raise
        except Exception as exc:
            # Aucun chemin ni commande brute dans le statut HTTP ; logs dans le dossier privé.
            message=str(exc) if isinstance(exc,StudioError) else "Erreur locale de rendu"
            return queue.finish(jid,error=message)

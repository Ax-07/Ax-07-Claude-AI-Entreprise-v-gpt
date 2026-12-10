"""08B.2 : brouillon de montage réel, sans mutation serveur ni rendu implicite."""
from copy import deepcopy
from fractions import Fraction
import uuid

from .models import TICKS, MAX_TIME, require, integer, ident, validate
from .project_local_transport import _snapshot
from .library_local_transport import _asset, KEYS

HISTORY=40
TRACK_KINDS={"video":{"video","image"},"image":{"image"},"overlay":{"video","image"},
             "audio":{"audio"},"music":{"audio"},"narration":{"audio"}}
PREFIX={"video":"V","audio":"A","image":"I"}


class Draft:
    def __init__(self,snapshot):
        _snapshot(snapshot,ident(snapshot["id"]))
        require(not snapshot["document"]["archived"],"Projet archivé : lecture seule")
        self.base=deepcopy(snapshot)
        self._doc=deepcopy(snapshot["document"])
        self._assets=deepcopy(snapshot["assets"])
        self._past=[]
        self._future=[]
        self.revision=0
        settings=self._doc["settings"]
        step=Fraction(TICKS*settings["fps_den"],settings["fps_num"])
        require(step.denominator==1,"Cadence non alignable")
        self.step=int(step)
        self.max_frames=MAX_TIME//self.step

    def candidate(self):
        return {"schema":1,"id":self.base["id"],"revision":self.base["revision"],
                "document":self.document,"assets":self.assets}

    def accept_saved(self,result):
        """Une sauvegarde ne réinitialise pas l'historique local des commandes."""
        _snapshot(result,self.base["id"])
        require(result["revision"]==self.base["revision"]+int(self.dirty)
                and result["document"]==self._doc and result["assets"]==self._assets,
                "Confirmation de sauvegarde divergente")
        self.base=deepcopy(result)

    def verify_current(self,result):
        _snapshot(result,self.base["id"])
        if result==self.base:
            return "unchanged"
        if self.dirty and result["revision"]==self.base["revision"]+1 and (
                result["document"],result["assets"])==(self._doc,self._assets):
            self.accept_saved(result)
            return "confirmed"
        return "conflict"

    @property
    def document(self):
        return deepcopy(self._doc)

    @property
    def assets(self):
        return deepcopy(self._assets)

    @property
    def dirty(self):
        return self._doc!=self.base["document"]

    @property
    def can_undo(self):
        return bool(self._past)

    @property
    def can_redo(self):
        return bool(self._future)

    def _commit(self,doc,assets):
        validate(doc,assets)
        require(set(doc["asset_ids"])==set(assets),"Références divergentes")
        if doc==self._doc and assets==self._assets:
            return False
        self._past.append((self._doc,self._assets))
        self._past=self._past[-HISTORY:]
        self._future.clear()
        self._doc,self._assets=doc,assets
        self.revision+=1
        return True

    def undo(self):
        if not self._past:
            return False
        self._future.append((self._doc,self._assets))
        self._doc,self._assets=self._past.pop()
        self.revision+=1
        return True

    def redo(self):
        if not self._future:
            return False
        self._past.append((self._doc,self._assets))
        self._doc,self._assets=self._future.pop()
        self.revision+=1
        return True

    def _track(self,doc,tid):
        t=next((t for t in doc["tracks"] if t["id"]==tid),None)
        require(t is not None,"Piste introuvable")
        require(not t["locked"],"Piste verrouillée")
        require(t["type"] in TRACK_KINDS,"Piste non éditable dans ce lot")
        return t

    def _clip(self,doc,cid):
        for t in doc["tracks"]:
            for c in t["clips"]:
                if c["id"]==cid:
                    self._track(doc,t["id"])
                    require(c["asset_id"] is not None,"Clip textuel non éditable")
                    return t,c
        require(False,"Clip introuvable")

    def add_track(self,kind):
        require(kind in PREFIX,"Type de piste non pris en charge")
        doc=self.document
        number=1
        names={t["name"] for t in doc["tracks"]}
        while PREFIX[kind]+str(number) in names:
            number+=1
        tid=uuid.uuid4().hex
        doc["tracks"].append({"id":tid,"type":kind,"name":PREFIX[kind]+str(number),
                             "locked":False,"muted":False,"hidden":False,"clips":[]})
        self._commit(doc,self.assets)
        return tid

    def _time(self,frames,minimum=0):
        return integer(frames,minimum,self.max_frames)*self.step

    def _place(self,track,clip,assets):
        aid=clip["asset_id"]
        a=assets[aid]
        require(a["kind"] in TRACK_KINDS[track["type"]],"Média incompatible avec la piste")
        start,end=clip["start"],clip["start"]+clip["duration"]
        require(not any(start<c["start"]+c["duration"] and c["start"]<end
                        for c in track["clips"]),"Chevauchement sur cette piste")
        track["clips"].append(clip)
        track["clips"].sort(key=lambda c:(c["start"],c["id"]))

    def default_frames(self,row):
        _asset(row)
        if row["kind"]=="image":
            return max(1,3*TICKS//self.step)
        return row["duration_ticks"]//self.step

    def add_media(self,row,tid,start_frames,duration_frames=None,source_frames=0):
        require(isinstance(row,dict) and set(row)==set(KEYS)|{"license_status","creative_reserved"},
                "Média du catalogue requis")
        _asset(row)
        require(row["creative_reserved"] is False,"Média Creative réservé")
        doc,assets=self.document,self.assets
        track=self._track(doc,tid)
        aid=row["id"]
        projection={k:row[k] for k in ("kind","filename","duration_ticks")}
        require(aid not in assets or assets[aid]==projection,"Métadonnées de média divergentes")
        if aid not in assets:
            assets[aid]=projection
            doc["asset_ids"].append(aid)
        if duration_frames is None:
            duration_frames=self.default_frames(row)-source_frames
        cid=uuid.uuid4().hex
        c={"id":cid,"asset_id":aid,"start":self._time(start_frames),
           "source_in":self._time(source_frames),"duration":self._time(duration_frames,1)}
        self._place(track,c,assets)
        self._commit(doc,assets)
        return cid

    def edit_clip(self,cid,tid,start_frames,source_frames,duration_frames):
        doc,assets=self.document,self.assets
        original,c=self._clip(doc,cid)
        dest=self._track(doc,tid)
        values={"start":self._time(start_frames),"source_in":self._time(source_frames),
                "duration":self._time(duration_frames,1)}
        require(not c.get("effects") or (values["source_in"],values["duration"])==
                (c["source_in"],c["duration"]),"Rognage des clips avec effets non qualifié")
        if dest is original and all(c[k]==v for k,v in values.items()):
            return False
        original["clips"].remove(c)
        c.update(values)
        self._place(dest,c,assets)
        return self._commit(doc,assets)

    def remove_clip(self,cid):
        doc=self.document
        track,c=self._clip(doc,cid)
        track["clips"].remove(c)
        # Garder le média référencé : supprimer un clip ne supprime pas sa source.
        return self._commit(doc,self.assets)

    def frame_values(self,c):
        require(all(c[k]%self.step==0 for k in ("start","source_in","duration")),
                "Clip existant hors grille : conserver sans modification")
        return tuple(c[k]//self.step for k in ("start","source_in","duration"))

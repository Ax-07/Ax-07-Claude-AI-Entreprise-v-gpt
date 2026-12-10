"""08B.2 : édition d'un brouillon local, aucune sauvegarde serveur."""
from concurrent.futures import ThreadPoolExecutor
from ai_studio.studio import library_local_transport as lib
from ai_studio.studio.project_draft import Draft, TRACK_KINDS
from ai_studio.studio.models import TICKS

MIME="application/x-command-hq-draft-asset"
LEFT=120
WIDTH=760
TOP=30
ROW=46


def show_draft(parent,session,snapshot):
    from PySide6.QtCore import Qt,QTimer,QMimeData
    from PySide6.QtGui import QBrush,QColor,QPen,QDrag
    from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QTreeWidget,
        QTreeWidgetItem,QHeaderView,QSplitter,QWidget,QComboBox,QSpinBox,QGraphicsView,QGraphicsScene,
        QMessageBox)

    class LibraryTree(QTreeWidget):
        def startDrag(self,actions):
            item=self.currentItem()
            if item is None:
                return
            aid=item.data(0,Qt.ItemDataRole.UserRole)
            if aid not in dialog.rows or dialog.rows[aid]["creative_reserved"]:
                return
            mime=QMimeData()
            mime.setData(MIME,aid.encode("ascii"))
            drag=QDrag(self)
            drag.setMimeData(mime)
            drag.exec(Qt.DropAction.CopyAction)

    class TimelineView(QGraphicsView):
        def valid_drop(self,event):
            return (event.source() is dialog.library and event.mimeData().hasFormat(MIME)
                    and dialog.future is None)

        def dragEnterEvent(self,event):
            if self.valid_drop(event):
                event.setDropAction(Qt.DropAction.CopyAction)
                event.accept()
            else:
                event.ignore()

        def dragMoveEvent(self,event):
            if self.valid_drop(event):
                event.setDropAction(Qt.DropAction.CopyAction)
                event.accept()
            else:
                event.ignore()

        def dropEvent(self,event):
            if not self.valid_drop(event):
                event.ignore()
                return
            try:
                aid=bytes(event.mimeData().data(MIME)).decode("ascii")
                point=self.mapToScene(event.position().toPoint())
                tracks=dialog.draft.document["tracks"]
                index=int((point.y()-TOP)//ROW)
                if not (LEFT<=point.x()<=LEFT+WIDTH and TOP<=point.y() and 0<=index<len(tracks)):
                    event.ignore()
                    dialog.status.setText("Dépose le média sur une piste compatible.")
                    return
                start=min(dialog.draft.max_frames-1,max(0,int((point.x()-LEFT)*dialog.horizon/WIDTH+.5)))
                if dialog.add_at(aid,tracks[index]["id"],start):
                    event.setDropAction(Qt.DropAction.CopyAction)
                    event.accept()
                else:
                    event.ignore()
            except (ValueError,KeyError):
                dialog.status.setText("Déplacement refusé.")
                event.ignore()

        def mousePressEvent(self,event):
            item=self.itemAt(event.position().toPoint())
            if item is not None and item.data(0):
                dialog.select_clip(item.data(0))
            super().mousePressEvent(event)

    class Editor(QDialog):
        def __init__(self):
            super().__init__(parent)
            self.draft=Draft(snapshot)
            self.setWindowTitle("Command HQ | Montage local — 08B.2")
            self.resize(1240,780)
            self.rows={}
            self.page=None
            self.future=None
            self.horizon=1
            self.clips={}
            self.current_clip=None
            self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="studio-draft-library")
            self.timer=QTimer(self)
            self.timer.setInterval(50)
            self.timer.timeout.connect(self.finish)
            outer=QVBoxLayout(self)
            self.heading=QLabel()
            self.heading.setTextFormat(Qt.TextFormat.PlainText)
            self.heading.setWordWrap(True)
            outer.addWidget(self.heading)
            note=QLabel("BROUILLON LOCAL — non sauvegardé. Glisse un média sur une piste ou utilise Ajouter. "
                        "Aucun rendu MLT du brouillon ni écriture du projet dans ce lot.")
            note.setWordWrap(True)
            outer.addWidget(note)
            split=QSplitter(Qt.Orientation.Horizontal)
            left=QWidget()
            lv=QVBoxLayout(left)
            lv.addWidget(QLabel("Médiathèque"))
            self.library=LibraryTree()
            self.library.setColumnCount(3)
            self.library.setHeaderLabels(["Fichier","Type","Durée"])
            self.library.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
            self.library.setRootIsDecorated(False)
            self.library.setDragEnabled(True)
            lv.addWidget(self.library,1)
            nav=QHBoxLayout()
            self.prev=QPushButton("Précédent")
            self.next=QPushButton("Suivant")
            self.refresh=QPushButton("Actualiser")
            for b in (self.prev,self.next,self.refresh):
                nav.addWidget(b)
            lv.addLayout(nav)
            split.addWidget(left)
            right=QWidget()
            rv=QVBoxLayout(right)
            row=QHBoxLayout()
            self.track_kind=QComboBox()
            for title,kind in (("Vidéo","video"),("Audio","audio"),("Image","image")):
                self.track_kind.addItem(title,kind)
            self.new_track=QPushButton("Créer une piste")
            self.undo=QPushButton("Annuler")
            self.redo=QPushButton("Rétablir")
            for b in (self.track_kind,self.new_track,self.undo,self.redo):
                row.addWidget(b)
            row.addStretch(1)
            rv.addLayout(row)
            self.scene=QGraphicsScene(self)
            self.view=TimelineView(self.scene)
            self.view.setAcceptDrops(True)
            self.view.viewport().setAcceptDrops(True)
            self.view.setAlignment(Qt.AlignmentFlag.AlignLeft|Qt.AlignmentFlag.AlignTop)
            self.view.setMinimumHeight(220)
            rv.addWidget(self.view,2)
            self.tree=QTreeWidget()
            self.tree.setColumnCount(5)
            self.tree.setHeaderLabels(["Piste / Clip","Type","Début (img)","Source (img)","Durée (img)"])
            self.tree.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
            rv.addWidget(self.tree,1)
            controls=QHBoxLayout()
            self.track=QComboBox()
            self.start_frame=QSpinBox()
            self.source_frame=QSpinBox()
            self.duration=QSpinBox()
            for spin,minimum in ((self.start_frame,0),(self.source_frame,0),(self.duration,1)):
                spin.setRange(minimum,self.draft.max_frames)
            self.duration.setValue(1)
            for label,widget in (("Piste",self.track),("Début",self.start_frame),
                                 ("Source",self.source_frame),("Durée",self.duration)):
                controls.addWidget(QLabel(label))
                controls.addWidget(widget)
            rv.addLayout(controls)
            actions=QHBoxLayout()
            self.add=QPushButton("Ajouter le média")
            self.apply=QPushButton("Modifier le clip")
            self.remove=QPushButton("Supprimer le clip")
            for b in (self.add,self.apply,self.remove):
                actions.addWidget(b)
            rv.addLayout(actions)
            split.addWidget(right)
            split.setSizes([350,890])
            outer.addWidget(split,1)
            bottom=QHBoxLayout()
            self.status=QLabel("Chargement de la médiathèque…")
            self.status.setTextFormat(Qt.TextFormat.PlainText)
            self.status.setWordWrap(True)
            bottom.addWidget(self.status,1)
            self.close_button=QPushButton("Fermer le brouillon")
            bottom.addWidget(self.close_button)
            outer.addLayout(bottom)
            self.prev.clicked.connect(lambda:self.load(max(0,self.page["offset"]-lib.PAGE)))
            self.next.clicked.connect(lambda:self.load(self.page["offset"]+lib.PAGE))
            self.refresh.clicked.connect(lambda:self.load(self.page["offset"] if self.page else 0))
            self.new_track.clicked.connect(self.create_track)
            self.undo.clicked.connect(lambda:self.history(False))
            self.redo.clicked.connect(lambda:self.history(True))
            self.library.itemSelectionChanged.connect(self.media_selected)
            self.tree.itemSelectionChanged.connect(self.clip_selected)
            self.track.currentIndexChanged.connect(self.controls)
            self.add.clicked.connect(self.add_selected)
            self.apply.clicked.connect(self.edit_selected)
            self.remove.clicked.connect(self.remove_selected)
            self.close_button.clicked.connect(self.reject)
            self.rebuild()

        def load(self,offset):
            if self.future is not None:
                return
            self.future=self.pool.submit(lib.page,session,offset)
            self.status.setText("Lecture de la médiathèque…")
            self.timer.start()
            self.controls()

        def finish(self):
            if self.future is None or not self.future.done():
                return
            self.timer.stop()
            future,self.future=self.future,None
            try:
                self.page=future.result()
                self.rows={a["id"]:a for a in self.page["assets"]}
                self.library.clear()
                for a in self.rows.values():
                    title=a["filename"]+(" [Creative réservé]" if a["creative_reserved"] else "")
                    item=QTreeWidgetItem([title,a["kind"],"Fixe" if a["kind"]=="image" else
                                          f"{a['duration_ticks']/TICKS:.3f} s"])
                    item.setData(0,Qt.ItemDataRole.UserRole,a["id"])
                    if a["creative_reserved"]:
                        item.setFlags(item.flags()&~Qt.ItemFlag.ItemIsDragEnabled)
                    self.library.addTopLevelItem(item)
                self.status.setText(f"{len(self.rows)} média(s) · page {self.page['offset']//lib.PAGE+1}.")
            except ValueError as exc:
                self.rows={}
                self.page=None
                self.library.clear()
                self.status.setText(str(exc))
            except Exception:
                self.rows={}
                self.page=None
                self.library.clear()
                self.status.setText("Médiathèque indisponible.")
            self.controls()

        def chosen_media(self):
            item=self.library.currentItem()
            return self.rows.get(item.data(0,Qt.ItemDataRole.UserRole)) if item is not None else None

        def controls(self,*_):
            idle=self.future is None
            self.prev.setEnabled(idle and bool(self.page and self.page["offset"]>0))
            self.next.setEnabled(idle and bool(self.page and self.page["more"]))
            self.refresh.setEnabled(idle)
            self.library.setEnabled(idle)
            self.close_button.setEnabled(idle)
            row=self.chosen_media()
            self.add.setEnabled(idle and self.track.currentData() is not None and row is not None
                                and not row["creative_reserved"])
            editable=self.current_clip in self.clips
            if editable:
                t,c=self.clips[self.current_clip]
                editable=not t["locked"] and c["asset_id"] is not None and t["type"] in TRACK_KINDS
            aligned=editable and all(c[k]%self.draft.step==0 for k in ("start","source_in","duration"))
            self.apply.setEnabled(bool(idle and aligned and self.track.currentData() is not None))
            self.remove.setEnabled(bool(idle and editable))
            self.undo.setEnabled(idle and self.draft.can_undo)
            self.redo.setEnabled(idle and self.draft.can_redo)
            self.new_track.setEnabled(idle)

        def media_selected(self):
            row=self.chosen_media()
            if row is not None:
                frames=self.draft.default_frames(row)
                self.source_frame.setValue(0)
                self.duration.setValue(max(1,min(self.draft.max_frames,frames)))
                for i in range(self.track.count()):
                    tid=self.track.itemData(i)
                    track=next(t for t in self.draft.document["tracks"] if t["id"]==tid)
                    if row["kind"] in TRACK_KINDS[track["type"]]:
                        self.track.setCurrentIndex(i)
                        break
            self.controls()

        def set_track(self,tid):
            index=self.track.findData(tid)
            if index>=0:
                self.track.setCurrentIndex(index)

        def select_clip(self,cid):
            for i in range(self.tree.topLevelItemCount()):
                t=self.tree.topLevelItem(i)
                for j in range(t.childCount()):
                    child=t.child(j)
                    if child.data(0,Qt.ItemDataRole.UserRole)==cid:
                        self.tree.setCurrentItem(child)
                        self.tree.scrollToItem(child)
                        return

        def clip_selected(self):
            item=self.tree.currentItem()
            cid=item.data(0,Qt.ItemDataRole.UserRole) if item is not None else None
            self.current_clip=cid if cid in self.clips else None
            if self.current_clip is not None:
                t,c=self.clips[cid]
                self.set_track(t["id"])
                try:
                    a,b,d=self.draft.frame_values(c)
                    self.start_frame.setValue(a)
                    self.source_frame.setValue(b)
                    self.duration.setValue(d)
                except ValueError as exc:
                    self.status.setText(str(exc))
            self.controls()

        def rebuild(self,select=None):
            doc,assets=self.draft.document,self.draft.assets
            self.heading.setText(f"{doc['name']} · base serveur r{snapshot['revision']} · "
                                 f"brouillon r{self.draft.revision} · "
                                 f"{doc['settings']['fps_num']}/{doc['settings']['fps_den']} i/s · "+
                                 ("MODIFIÉ, NON SAUVEGARDÉ" if self.draft.dirty else "inchangé"))
            old=self.track.currentData()
            self.track.blockSignals(True)
            self.track.clear()
            for t in doc["tracks"]:
                if not t["locked"] and t["type"] in TRACK_KINDS:
                    self.track.addItem(t["name"]+" ("+t["type"]+")",t["id"])
            self.set_track(old)
            self.track.blockSignals(False)
            self.current_clip=None
            self.clips={}
            self.tree.blockSignals(True)
            self.tree.clear()
            self.scene.clear()
            end=max((c["start"]+c["duration"] for t in doc["tracks"] for c in t["clips"]),default=0)
            self.horizon=min(self.draft.max_frames,max(1,(max(10*TICKS,end+3*TICKS)+self.draft.step-1)//self.draft.step))
            for i,t in enumerate(doc["tracks"]):
                name=t["name"]+(" [verrouillée]" if t["locked"] else "")
                parent=QTreeWidgetItem([name,t["type"],"","",""])
                self.tree.addTopLevelItem(parent)
                y=TOP+i*ROW
                label=self.scene.addSimpleText(name[:16])
                label.setBrush(QBrush(QColor("#cdd8e9")))
                label.setPos(3,y+7)
                self.scene.addRect(LEFT,y,WIDTH,36,QPen(QColor("#46566e")),QBrush(QColor("#182230")))
                for c in sorted(t["clips"],key=lambda c:c["start"]):
                    cid=c["id"]
                    self.clips[cid]=(t,c)
                    a=assets.get(c["asset_id"])
                    title=a["filename"] if a else c["text"]
                    def fmt(k):
                        return str(c[k]//self.draft.step) if c[k]%self.draft.step==0 else "hors grille"
                    child=QTreeWidgetItem([title,a["kind"] if a else "texte",fmt("start"),fmt("source_in"),fmt("duration")])
                    child.setData(0,Qt.ItemDataRole.UserRole,cid)
                    parent.addChild(child)
                    x=LEFT+WIDTH*c["start"]/(self.horizon*self.draft.step)
                    w=max(1,WIDTH*c["duration"]/(self.horizon*self.draft.step))
                    color="#377963" if a and a["kind"]=="audio" else "#426d9c" if a and a["kind"]=="video" else "#795d9b"
                    rect=self.scene.addRect(x,y+3,w,30,QPen(QColor("#93b0cb")),QBrush(QColor(color)))
                    rect.setData(0,cid)
                    rect.setToolTip(title.replace("&","&amp;").replace("<","&lt;").replace(">","&gt;"))
                parent.setExpanded(True)
            axis=self.scene.addSimpleText(f"0 s — {self.horizon*self.draft.step/TICKS:.3f} s")
            axis.setBrush(QBrush(QColor("#cdd8e9")))
            axis.setPos(LEFT,0)
            self.scene.setSceneRect(0,0,LEFT+WIDTH+10,max(80,TOP+ROW*len(doc["tracks"])))
            self.tree.blockSignals(False)
            if select is not None:
                self.select_clip(select)
            self.controls()

        def create_track(self):
            try:
                tid=self.draft.add_track(self.track_kind.currentData())
                self.rebuild()
                self.set_track(tid)
                self.status.setText("Piste créée dans le brouillon.")
            except ValueError as exc:
                self.status.setText(str(exc))

        def add_at(self,aid,tid,start,duration=None,source=0):
            try:
                cid=self.draft.add_media(self.rows[aid],tid,start,duration,source)
                self.rebuild(cid)
                self.status.setText("Clip ajouté au brouillon.")
                return True
            except ValueError as exc:
                self.status.setText(str(exc))
                return False

        def add_selected(self):
            row=self.chosen_media()
            if row is not None and self.track.currentData() is not None:
                self.add_at(row["id"],self.track.currentData(),self.start_frame.value(),
                            self.duration.value(),self.source_frame.value())

        def edit_selected(self):
            if self.current_clip is None:
                return
            try:
                cid=self.current_clip
                self.draft.edit_clip(cid,self.track.currentData(),self.start_frame.value(),
                                     self.source_frame.value(),self.duration.value())
                self.rebuild(cid)
                self.status.setText("Clip ajusté dans le brouillon.")
            except ValueError as exc:
                self.status.setText(str(exc))

        def remove_selected(self):
            if self.current_clip is None:
                return
            try:
                self.draft.remove_clip(self.current_clip)
                self.rebuild()
                self.status.setText("Clip retiré. Le média reste dans la médiathèque.")
            except ValueError as exc:
                self.status.setText(str(exc))

        def history(self,redo):
            if (self.draft.redo if redo else self.draft.undo)():
                self.rebuild()
                self.status.setText("Brouillon rétabli." if redo else "Modification annulée.")

        def reject(self):
            if self.future is not None:
                return
            if self.draft.dirty and QMessageBox.question(self,"Brouillon non sauvegardé",
                    "Les modifications locales seront perdues. Fermer sans sauvegarder ?",
                    QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No)!=QMessageBox.StandardButton.Yes:
                return
            self.timer.stop()
            self.pool.shutdown(wait=True,cancel_futures=True)
            super().reject()

        def closeEvent(self,event):
            event.ignore()
            self.reject()

    dialog=Editor()
    dialog.load(0)
    dialog.exec()

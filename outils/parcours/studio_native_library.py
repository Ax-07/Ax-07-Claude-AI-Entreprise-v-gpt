"""08B.1 : dialogue Qt pour la médiathèque commune et l'import explicite."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from ai_studio.studio import library_local_transport as lib
from ai_studio.studio.models import TICKS

STATUS={"unknown":"Inconnue","owned":"Déclarée détenue","licensed":"Sous licence",
        "public_domain":"Domaine public déclaré","restricted":"Restreinte"}
KIND={"audio":"Audio","video":"Vidéo","image":"Image"}


def show_library(parent,session):
    from PySide6.QtCore import Qt,QTimer
    from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
                                   QTreeWidget,QTreeWidgetItem,QHeaderView,QFileDialog,QMessageBox)

    class Library(QDialog):
        def __init__(self):
            super().__init__(parent)
            self.setWindowTitle("Command HQ | Médiathèque — 08B.1")
            self.resize(1040,560)
            self.page=None
            self.future=None
            self.action=None
            self.imported=None
            self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="studio-library")
            self.timer=QTimer(self)
            self.timer.setInterval(50)
            self.timer.timeout.connect(self.finish)
            layout=QVBoxLayout(self)
            title=QLabel("Médiathèque partagée")
            title.setStyleSheet("font-size:22px;font-weight:600;")
            layout.addWidget(title)
            note=QLabel("Importer ajoute un média au catalogue commun, pas à la timeline. Une licence inconnue ne donne aucun droit de publication.")
            note.setWordWrap(True)
            layout.addWidget(note)
            self.tree=QTreeWidget()
            self.tree.setColumnCount(7)
            self.tree.setHeaderLabels(["Fichier","Type","Durée","Taille","Dimensions","Codec","Licence / restriction"])
            self.tree.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
            self.tree.setRootIsDecorated(False)
            layout.addWidget(self.tree,1)
            nav=QHBoxLayout()
            self.prev=QPushButton("Précédent")
            self.next=QPushButton("Suivant")
            self.refresh=QPushButton("Actualiser")
            self.add=QPushButton("Importer un fichier")
            self.close_button=QPushButton("Fermer")
            for b in (self.prev,self.next,self.refresh,self.add):
                nav.addWidget(b)
            nav.addStretch(1)
            nav.addWidget(self.close_button)
            layout.addLayout(nav)
            self.status=QLabel("Chargement…")
            self.status.setTextFormat(Qt.TextFormat.PlainText)
            self.status.setWordWrap(True)
            layout.addWidget(self.status)
            self.prev.clicked.connect(lambda:self.load(max(0,self.page["offset"]-lib.PAGE)))
            self.next.clicked.connect(lambda:self.load(self.page["offset"]+lib.PAGE))
            self.refresh.clicked.connect(lambda:self.load(self.page["offset"] if self.page else 0))
            self.add.clicked.connect(self.choose)
            self.close_button.clicked.connect(self.reject)
            self.load(0)

        def controls(self):
            idle=self.future is None
            self.prev.setEnabled(idle and bool(self.page and self.page["offset"]>0))
            self.next.setEnabled(idle and bool(self.page and self.page["more"]))
            self.refresh.setEnabled(idle)
            self.add.setEnabled(idle)
            self.close_button.setEnabled(idle)
            self.tree.setEnabled(idle)

        def start(self,action,fn,*args,**kwargs):
            if self.future is not None:
                return
            self.action=action
            self.future=self.pool.submit(fn,*args,**kwargs)
            self.timer.start()
            self.controls()

        def load(self,offset):
            self.status.setText("Lecture du catalogue…")
            self.start("page",lib.page,session,offset)

        def choose(self):
            path,_=QFileDialog.getOpenFileName(self,"Choisir un média local","",
                "Médias compatibles (*.mp4 *.mov *.webm *.mkv *.wav *.mp3 *.flac *.png *.jpg *.jpeg)")
            if not path:
                return
            box=QMessageBox(self)
            box.setWindowTitle("Confirmer l'import")
            box.setTextFormat(Qt.TextFormat.PlainText)
            box.setText("Importer "+Path(path).name+" dans la médiathèque commune ?")
            box.setInformativeText("Le fichier original reste intact. Aucun clip ne sera ajouté au montage. Limite : 256 Mio.")
            box.setStandardButtons(QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No)
            box.setDefaultButton(QMessageBox.StandardButton.No)
            if box.exec()!=QMessageBox.StandardButton.Yes:
                return
            self.status.setText("Préparation et import du média…")
            self.start("upload",lib.upload,session,path,confirmed=True)

        def finish(self):
            if self.future is None or not self.future.done():
                return
            self.timer.stop()
            future,action=self.future,self.action
            self.future=self.action=None
            try:
                result=future.result()
                if action=="upload":
                    self.status.setText("Import confirmé ou média déjà présent : "+result["filename"]+
                                        " · actualisation du catalogue…")
                    self.imported=result
                    self.start("after_upload",lib.page,session,locate=result["id"])
                else:
                    self.page=result
                    self.tree.clear()
                    for a in result["assets"]:
                        dimensions=f"{a['width']} × {a['height']}" if a["width"] is not None else "—"
                        rights=STATUS[a["license_status"]]+(" · Creative réservé" if a["creative_reserved"] else "")
                        item=QTreeWidgetItem([a["filename"],KIND[a["kind"]],
                            f"{a['duration_ticks']/TICKS:.3f} s" if a["kind"]!="image" else "Fixe",
                            f"{a['size']/1048576:.2f} Mio",dimensions,a["codec"],rights])
                        item.setData(0,Qt.ItemDataRole.UserRole,a["id"])
                        self.tree.addTopLevelItem(item)
                        if action=="after_upload" and a["id"]==self.imported["id"]:
                            self.tree.setCurrentItem(item)
                            self.tree.scrollToItem(item)
                    prefix=("Import confirmé ou déjà présent : "+self.imported["filename"]+" · ") if action=="after_upload" else ""
                    self.status.setText(prefix+f"{len(result['assets'])} média(s) · page {result['offset']//lib.PAGE+1}.")
            except ValueError as exc:
                self.status.setText(("Import confirmé, actualisation échouée : " if action=="after_upload" else "")+str(exc))
            except Exception:
                self.status.setText("Import confirmé, actualisation échouée." if action=="after_upload" else
                                    "Résultat non confirmé. Actualise le catalogue avant de réessayer.")
            finally:
                self.controls()

        def reject(self):
            if self.future is not None:
                self.status.setText("Opération en cours ; fermeture disponible après la réponse.")
                return
            self.timer.stop()
            self.pool.shutdown(wait=True,cancel_futures=True)
            super().reject()

        def closeEvent(self,event):
            if self.future is not None:
                event.ignore()
                return
            self.reject()
            event.accept()

    Library().exec()

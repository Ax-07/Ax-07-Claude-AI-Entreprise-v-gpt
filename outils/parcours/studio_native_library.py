"""08B.1 : dialogue Qt pour la médiathèque commune et l'import explicite."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from ai_studio.studio import library_local_transport as lib, rights_local_transport as rights
from ai_studio.studio.repository import license_document
from ai_studio.studio.models import TICKS

STATUS={"unknown":"Inconnue","owned":"Déclarée détenue","licensed":"Sous licence",
        "public_domain":"Domaine public déclaré","restricted":"Restreinte"}
KIND={"audio":"Audio","video":"Vidéo","image":"Image"}


def show_library(parent,session):
    from PySide6.QtCore import Qt,QTimer
    from PySide6.QtWidgets import (QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,
                                   QTreeWidget,QTreeWidgetItem,QHeaderView,QFileDialog,QMessageBox,QComboBox,QLineEdit,QFormLayout)

    class Library(QDialog):
        def __init__(self):
            super().__init__(parent)
            self.setWindowTitle("Command HQ | Médiathèque — 08D")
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
            self.rights=QPushButton("Licence / droits")
            self.close_button=QPushButton("Fermer")
            for b in (self.prev,self.next,self.refresh,self.add,self.rights):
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
            self.rights.clicked.connect(self.open_rights)
            self.tree.itemSelectionChanged.connect(self.controls)
            self.close_button.clicked.connect(self.reject)
            self.load(0)

        def controls(self):
            idle=self.future is None
            self.prev.setEnabled(idle and bool(self.page and self.page["offset"]>0))
            self.next.setEnabled(idle and bool(self.page and self.page["more"]))
            self.refresh.setEnabled(idle)
            self.add.setEnabled(idle)
            self.rights.setEnabled(idle and self.tree.currentItem() is not None)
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

        def open_rights(self):
            item=self.tree.currentItem()
            if self.future is None and item is not None:
                self.status.setText("Lecture de la déclaration actuelle…")
                self.start("rights",rights.detail,session,item.data(0,Qt.ItemDataRole.UserRole))

        def edit_rights(self,base):
            dialog=QDialog(self)
            dialog.setWindowTitle("Déclaration de licence")
            dialog.resize(640,350)
            layout=QVBoxLayout(dialog)
            title=QLabel(base["filename"])
            title.setTextFormat(Qt.TextFormat.PlainText)
            title.setWordWrap(True)
            layout.addWidget(title)
            locked=base["creative_reserved"] or base["revoked"]
            note=QLabel("Provenance réservée ou révoquée : consultation uniquement." if locked else
                        "Déclaration du propriétaire, pas une preuve juridique. Vérifie que tu disposes réellement "
                        "des droits correspondant à l'usage prévu. La référence est du texte, aucun fichier n'est joint.")
            note.setWordWrap(True)
            layout.addWidget(note)
            version=base["version"]
            layout.addWidget(QLabel("Historique de provenance : version "+str(version) if version is not None
                                    else "Licence locale non versionnée"))
            form=QFormLayout()
            status=QComboBox()
            for code,label in STATUS.items():
                status.addItem(label,code)
            status.setCurrentIndex(status.findData(base["license"]["status"]))
            form.addRow("Statut",status)
            fields={}
            for key,caption,limit in (("holder","Titulaire / ayant droit",200),
                                       ("reference","Référence / justificatif",500),("notes","Notes",1000)):
                field=QLineEdit()
                field.setMaxLength(limit)
                field.setText(base["license"][key])
                field.setReadOnly(locked)
                form.addRow(caption,field)
                fields[key]=field
            status.setEnabled(not locked)
            layout.addLayout(form)
            row=QHBoxLayout()
            close=QPushButton("Fermer")
            save=QPushButton("Enregistrer la déclaration")
            save.setEnabled(not locked)
            row.addStretch(1)
            row.addWidget(save)
            row.addWidget(close)
            layout.addLayout(row)
            result={}
            def confirm():
                try:
                    value=license_document({"status":status.currentData(),**{k:v.text() for k,v in fields.items()}})
                    if value==base["license"]:
                        dialog.reject()
                        return
                    if QMessageBox.question(dialog,"Confirmer la déclaration",
                            "Enregistrer cette déclaration dans la médiathèque commune ? "
                            "Elle sera visible dans React et ne vaut pas autorisation de publier.",
                            QMessageBox.StandardButton.Yes|QMessageBox.StandardButton.No,
                            QMessageBox.StandardButton.No)==QMessageBox.StandardButton.Yes:
                        result.update(value)
                        dialog.accept()
                except ValueError as exc:
                    QMessageBox.warning(dialog,"Déclaration invalide",str(exc))
            save.clicked.connect(confirm)
            close.clicked.connect(dialog.reject)
            if dialog.exec()==QDialog.DialogCode.Accepted and result:
                self.status.setText("Enregistrement de la déclaration…")
                self.start("rights_update",rights.update,session,base,result,confirmed=True)
            else:
                self.status.setText("Consultation terminée, aucune modification.")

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
                if action=="rights":
                    self.edit_rights(result)
                elif action=="rights_update":
                    self.imported=result
                    self.status.setText("Déclaration enregistrée · actualisation…")
                    self.start("after_rights",lib.page,session,locate=result["id"])
                elif action=="upload":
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
                        if action in ("after_upload","after_rights") and a["id"]==self.imported["id"]:
                            self.tree.setCurrentItem(item)
                            self.tree.scrollToItem(item)
                    prefix=("Import confirmé ou déjà présent : "+self.imported["filename"]+" · ") if action=="after_upload" else ""
                    if action=="after_rights":
                        prefix="Déclaration enregistrée : "+self.imported["filename"]+" · "
                    self.status.setText(prefix+f"{len(result['assets'])} média(s) · page {result['offset']//lib.PAGE+1}.")
            except ValueError as exc:
                prefix={"after_upload":"Import confirmé, actualisation échouée : ",
                        "after_rights":"Déclaration enregistrée, actualisation échouée : "}.get(action,"")
                self.status.setText(prefix+str(exc))
            except Exception:
                self.status.setText({"after_upload":"Import confirmé, actualisation échouée.",
                                     "after_rights":"Déclaration enregistrée, actualisation échouée.",
                                     "rights_update":"Déclaration non confirmée. Relis la licence."}.get(action,
                                    "Résultat non confirmé. Actualise le catalogue avant de réessayer."))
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

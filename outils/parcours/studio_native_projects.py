"""08A.2.3 : navigateur Qt, qualification des proxies et aperçu MLT muet."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
import runpy
from threading import Event

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from ai_studio.studio import project_local_transport as transport
from ai_studio.studio import project_media_transport as media_transport
from ai_studio.studio import project_proxies, project_mlt
from ai_studio.studio.models import TICKS
from ai_studio.studio.native_projects import PAGE


def create_workspace():
    """Construire le véritable espace Studio dans un QApplication existant."""
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QColor, QBrush, QPen, QImage, QPixmap
    from PySide6.QtWidgets import (QApplication,QWidget,QVBoxLayout,QHBoxLayout,QLabel,QLineEdit,
        QPushButton,QTreeWidget,QTreeWidgetItem,QSplitter,QGraphicsScene,QGraphicsView,QHeaderView,QComboBox,QDialog)

    class Window(QWidget):
        def __init__(self):
            super().__init__()
            self.setWindowTitle("Command HQ | Studio natif — Lot 08E")
            self.resize(1160,760)
            self.session=None
            self.page=None
            self.snapshot=None
            self.future=None
            self.action=None
            self.cancel_media=None
            self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix="studio-project-read")
            self.timer=QTimer(self)
            self.timer.setInterval(50)
            self.timer.timeout.connect(self.finish)
            layout=QVBoxLayout(self)
            title=QLabel("Projets de montage · Studio natif")
            title.setStyleSheet("font-size:23px;font-weight:600;")
            layout.addWidget(title)
            self.notice=QLabel("Session partagée avec React pour le lancement intégré. En connexion manuelle, génère un lien avec python -m ai_studio lien : son utilisation remplace la session précédente.")
            self.notice.setWordWrap(True)
            layout.addWidget(self.notice)
            login=QHBoxLayout()
            self.link=QLineEdit()
            self.link.setEchoMode(QLineEdit.EchoMode.Password)
            self.link.setMaxLength(256)
            self.link.setPlaceholderText("Lien local à usage unique")
            self.login=QPushButton("Connecter")
            self.forget=QPushButton("Oublier la session")
            login.addWidget(self.link,1)
            login.addWidget(self.login)
            login.addWidget(self.forget)
            layout.addLayout(login)
            self.status=QLabel("Non connecté.")
            self.status.setTextFormat(Qt.TextFormat.PlainText)
            self.status.setWordWrap(True)
            layout.addWidget(self.status)
            split=QSplitter(Qt.Orientation.Horizontal)
            left=QWidget()
            lv=QVBoxLayout(left)
            lv.addWidget(QLabel("Catalogue des projets"))
            self.catalog=QTreeWidget()
            self.catalog.setColumnCount(2)
            self.catalog.setHeaderLabels(["Projet","Révision"])
            self.catalog.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
            lv.addWidget(self.catalog,1)
            nav=QHBoxLayout()
            self.prev=QPushButton("Précédent")
            self.next=QPushButton("Suivant")
            self.refresh=QPushButton("Actualiser")
            for b in (self.prev,self.next,self.refresh):
                nav.addWidget(b)
            lv.addLayout(nav)
            self.open=QPushButton("Ouvrir la révision actuelle")
            lv.addWidget(self.open)
            self.library_button=QPushButton("Médiathèque")
            lv.addWidget(self.library_button)
            self.draft_button=QPushButton("Éditer le montage")
            lv.addWidget(self.draft_button)
            split.addWidget(left)
            right=QWidget()
            rv=QVBoxLayout(right)
            self.detail=QLabel("Sélectionne un projet du catalogue.")
            self.detail.setTextFormat(Qt.TextFormat.PlainText)
            self.detail.setWordWrap(True)
            rv.addWidget(self.detail)
            media_controls=QHBoxLayout()
            self.verify_media=QPushButton("Vérifier les médias")
            self.proxy_button=QPushButton("Tester les proxies")
            self.preview_button=QPushButton("Aperçu MLT (muet)")
            self.player_button=QPushButton("Moniteur interactif")
            self.rights_button=QPushButton("Bilan des droits")
            self.cancel_button=QPushButton("Annuler")
            media_controls.addWidget(self.verify_media)
            media_controls.addWidget(self.proxy_button)
            media_controls.addWidget(self.preview_button)
            media_controls.addWidget(self.player_button)
            media_controls.addWidget(self.rights_button)
            media_controls.addWidget(self.cancel_button)
            media_controls.addStretch(1)
            rv.addLayout(media_controls)
            self.media_report=QLabel("Aucune copie préparée.")
            self.media_report.setTextFormat(Qt.TextFormat.PlainText)
            self.media_report.setWordWrap(True)
            rv.addWidget(self.media_report)
            self.scene=QGraphicsScene(self)
            self.timeline=QGraphicsView(self.scene)
            self.timeline.setMinimumHeight(190)
            rv.addWidget(self.timeline,1)
            self.tracks=QTreeWidget()
            self.tracks.setColumnCount(5)
            self.tracks.setHeaderLabels(["Piste / Clip","Type / état","Début (ticks)","Durée (ticks)","Source (ticks)"])
            self.tracks.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
            rv.addWidget(self.tracks,2)
            split.addWidget(right)
            split.setSizes([350,800])
            layout.addWidget(split,1)
            footer=QLabel("Édition et sauvegarde explicite · moniteur MLT sur révision enregistrée · aucun export ni IA")
            footer.setWordWrap(True)
            layout.addWidget(footer)
            self.login.clicked.connect(self.connect_server)
            self.link.returnPressed.connect(self.connect_server)
            self.link.textChanged.connect(self.controls)
            self.forget.clicked.connect(self.disconnect)
            self.prev.clicked.connect(lambda: self.load_page(max(0,self.page["offset"]-PAGE)))
            self.next.clicked.connect(lambda: self.load_page(self.page["offset"]+PAGE))
            self.refresh.clicked.connect(lambda: self.load_page(self.page["offset"] if self.page else 0))
            self.open.clicked.connect(self.open_project)
            self.library_button.clicked.connect(self.open_library)
            self.draft_button.clicked.connect(self.open_draft)
            self.verify_media.clicked.connect(self.check_media)
            self.proxy_button.clicked.connect(self.check_proxies)
            self.preview_button.clicked.connect(self.check_preview)
            self.player_button.clicked.connect(self.open_player)
            self.rights_button.clicked.connect(self.check_rights)
            self.cancel_button.clicked.connect(self.cancel_check)
            self.catalog.itemSelectionChanged.connect(self.controls)
            self.catalog.itemDoubleClicked.connect(lambda *_: self.open_project())
            self.controls()

        def controls(self):
            busy=self.future is not None
            connected=self.session is not None
            self.link.setEnabled(not busy and not connected)
            self.login.setEnabled(not busy and not connected and bool(self.link.text().strip()))
            self.forget.setEnabled(not busy and connected)
            self.catalog.setEnabled(not busy and connected)
            self.library_button.setEnabled(not busy and connected)
            self.draft_button.setEnabled(not busy and connected and self.snapshot is not None
                                         and not self.snapshot["document"]["archived"])
            self.prev.setEnabled(not busy and connected and bool(self.page and self.page["offset"]>0))
            self.next.setEnabled(not busy and connected and bool(self.page and self.page["more"]))
            self.refresh.setEnabled(not busy and connected)
            self.open.setEnabled(not busy and connected and bool(self.catalog.selectedItems()))
            self.verify_media.setEnabled(not busy and connected and self.snapshot is not None)
            self.proxy_button.setEnabled(not busy and connected and self.snapshot is not None)
            self.preview_button.setEnabled(not busy and connected and self.snapshot is not None)
            self.player_button.setEnabled(not busy and connected and self.snapshot is not None)
            self.rights_button.setEnabled(not busy and connected and self.snapshot is not None)
            self.cancel_button.setEnabled(busy and self.action in ("media","proxy","preview") and self.cancel_media is not None
                                          and not self.cancel_media.is_set())

        def start(self,action,fn,*args):
            if self.future is not None:
                return
            self.action=action
            self.future=self.pool.submit(fn,*args)
            self.status.setText("Lecture du serveur local…")
            self.timer.start()
            self.controls()

        def connect_server(self):
            if self.future is not None or self.session is not None or not self.link.text().strip():
                return
            link=self.link.text()
            self.link.clear()
            self.start("connect",transport.connect,link)

        def clear_snapshot(self):
            self.snapshot=None
            self.media_report.setText("Aucune copie préparée.")
            self.tracks.clear()
            self.scene.clear()
            self.detail.setText("Sélectionne un projet du catalogue.")

        def disconnect(self):
            if self.future is not None:
                return
            self.session=None
            self.page=None
            self.catalog.clear()
            self.clear_snapshot()
            self.status.setText("Session oubliée dans le Studio.")
            self.controls()

        def load_page(self,offset):
            if self.session is not None and self.future is None:
                self.catalog.clear()
                self.clear_snapshot()
                self.start("page",self.session.projects,offset)

        def open_draft(self):
            if self.future is not None or self.session is None or self.snapshot is None:
                return
            try:
                show=runpy.run_path(str(Path(__file__).with_name("studio_native_draft.py")))["show_draft"]
                saved=show(self,self.session,self.snapshot)
                self.show_snapshot(saved)
                for i in range(self.catalog.topLevelItemCount()):
                    item=self.catalog.topLevelItem(i)
                    if item.data(0,Qt.ItemDataRole.UserRole)==saved["id"]:
                        item.setText(1,str(saved["revision"]))
                self.status.setText("Éditeur fermé · dernière révision confirmée. Actualise pour vérifier le serveur.")
            except ValueError as exc:
                self.status.setText("Brouillon refusé : "+str(exc))

        def open_library(self):
            if self.future is not None or self.session is None:
                return
            show=runpy.run_path(str(Path(__file__).with_name("studio_native_library.py")))["show_library"]
            show(self,self.session)

        def open_project(self):
            rows=self.catalog.selectedItems()
            if self.session is None or self.future is not None or not rows:
                return
            pid=rows[0].data(0,Qt.ItemDataRole.UserRole)
            self.clear_snapshot()
            self.start("project",self.session.project,pid)

        def check_rights(self):
            if self.future is not None or self.session is None or self.snapshot is None:
                return
            from ai_studio.studio import rights_local_transport
            self.start("rights",rights_local_transport.report,self.session,self.snapshot)

        def show_rights(self,result):
            dialog=QDialog(self)
            dialog.setWindowTitle("Bilan déclaratif avant diffusion")
            dialog.resize(760,470)
            layout=QVBoxLayout(dialog)
            items=result["assets"]
            count=sum(a["declared"] for a in items)
            note=QLabel(f"Révision {result['revision']} · {count}/{len(items)} médias placés avec statut déclaré suffisant. "
                        "Pistes masquées/muettes incluses. Ce bilan n'est ni une preuve de droits, ni une validation "
                        "d'export ou de publication. Les contrôles du Centre de décisions restent obligatoires.")
            note.setWordWrap(True)
            layout.addWidget(note)
            tree=QTreeWidget()
            tree.setColumnCount(3)
            tree.setHeaderLabels(["Média","Statut","Bilan"])
            tree.header().setSectionResizeMode(0,QHeaderView.ResizeMode.Stretch)
            for a in items:
                conclusion=("Creative réservé" if a["creative_reserved"] else "Source révoquée" if a["revoked"] else
                            "Déclaration présente" if a["declared"] else "À régulariser")
                labels={"unknown":"Inconnue","owned":"Droits détenus déclarés","licensed":"Sous licence",
                        "public_domain":"Domaine public déclaré","restricted":"Restreinte"}
                tree.addTopLevelItem(QTreeWidgetItem([a["filename"],labels[a["status"]],conclusion]))
            layout.addWidget(tree)
            close=QPushButton("Fermer")
            close.clicked.connect(dialog.accept)
            layout.addWidget(close)
            dialog.exec()

        def check_media(self):
            if self.future is not None or self.session is None or self.snapshot is None:
                return
            self.cancel_media=Event()
            self.media_report.setText("Vérification des fichiers référencés, sans décodage…")
            self.start("media",media_transport.verify_media,self.session,self.snapshot,self.cancel_media)

        def check_proxies(self):
            if self.future is not None or self.session is None or self.snapshot is None:
                return
            self.cancel_media=Event()
            self.media_report.setText("Qualification FFmpeg : copies, conversion et contrôle des proxies…")
            self.start("proxy",project_proxies.verify_proxies,self.session,self.snapshot,self.cancel_media)

        def check_preview(self):
            if self.future is not None or self.session is None or self.snapshot is None:
                return
            self.cancel_media=Event()
            self.media_report.setText("Préparation des proxies et décodage MLT des images…")
            self.start("preview",project_mlt.preview,self.session,self.snapshot,self.cancel_media)

        def open_player(self):
            if self.future is not None or self.session is None or self.snapshot is None:
                return
            from ai_studio.studio import project_player
            session,snapshot=self.session,self.snapshot
            try:
                layout=project_mlt.plan(snapshot)
                if layout is None:
                    self.media_report.setText("Projet vide : aucune image à lire.")
                    return
                show=runpy.run_path(str(Path(__file__).with_name("studio_real_player.py")))["show_player"]
                self.media_report.setText(show(self,lambda cancel:project_player.project_sources(session,snapshot,cancel),
                    f"Révision {snapshot['revision']}"))
                self.status.setText("Moniteur fermé · aucune modification du projet.")
            except ValueError as exc:
                self.media_report.setText("Moniteur refusé : "+str(exc))
            except Exception:
                self.media_report.setText("Moniteur interrompu ; résultat non confirmé.")

        def show_preview(self,result):
            dialog=QDialog(self)
            dialog.setWindowTitle("Moniteur MLT · aperçu muet par images")
            dialog.resize(780,520)
            layout=QVBoxLayout(dialog)
            note=QLabel(f"Révision {result['revision']} · {result['width']} × {result['height']} · "
                        f"{result['fps_num']}/{result['fps_den']} i/s · {result['total']} images du montage. "
                        "Aperçu échantillonné : pas de lecture continue, pas de son.")
            note.setWordWrap(True)
            layout.addWidget(note)
            frame_selector=QComboBox()
            picture=QLabel()
            picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
            picture.setMinimumSize(320,180)
            layout.addWidget(picture,1)
            layout.addWidget(frame_selector)
            for pos,_ in result["frames"]:
                seconds=pos*result["fps_den"]/result["fps_num"]
                frame_selector.addItem(f"Image {pos} · {seconds:.3f} s")
            def display(index):
                if not 0<=index<len(result["frames"]):
                    return
                raw=result["frames"][index][1]
                width,height=result["width"],result["height"]
                image=QImage(raw,width,height,width*3,QImage.Format.Format_RGB888).copy()
                picture.setPixmap(QPixmap.fromImage(image).scaled(680,380,
                    Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))
            frame_selector.currentIndexChanged.connect(display)
            close=QPushButton("Fermer")
            close.clicked.connect(dialog.accept)
            layout.addWidget(close)
            display(0)
            dialog.exec()

        def cancel_check(self):
            if self.action in ("media","proxy","preview") and self.cancel_media is not None:
                self.cancel_media.set()
                self.media_report.setText("Annulation demandée ; libération des ressources en cours.")
                self.controls()

        def finish(self):
            if self.future is None or not self.future.done():
                return
            self.timer.stop()
            future,action=self.future,self.action
            self.future=None
            self.action=None
            try:
                result=future.result()
                if action=="media":
                    if self.cancel_media is not None and self.cancel_media.is_set():
                        self.media_report.setText("Vérification annulée. Aucune copie conservée.")
                    elif result["count"]==0:
                        self.media_report.setText("Projet sans média placé : aucun fichier à vérifier.")
                    else:
                        self.media_report.setText(f"{result['count']} média(s) vérifié(s) · {result['bytes']/1048576:.2f} Mio · révision {result['revision']}. Copies temporaires supprimées.")
                    self.status.setText("Lecture seule · aucune modification du projet.")
                elif action=="proxy":
                    if self.cancel_media is not None and self.cancel_media.is_set():
                        self.media_report.setText("Qualification annulée. Aucune copie conservée.")
                    elif not result["count"]:
                        self.media_report.setText("Projet sans média placé : aucun proxy à générer.")
                    else:
                        counts={kind:sum(m["kind"]==kind for m in result["media"]) for kind in ("video","audio","image")}
                        self.media_report.setText(f"{result['count']} proxy(s) vérifié(s) : {counts['video']} vidéo, "
                            f"{counts['audio']} audio, {counts['image']} image · {result['bytes']/1048576:.2f} Mio · "
                            f"révision {result['revision']}. Fichiers temporaires supprimés.")
                    self.status.setText("Qualification locale · aucune modification du projet.")
                elif action=="preview":
                    if self.cancel_media is not None and self.cancel_media.is_set():
                        self.media_report.setText("Aperçu annulé.")
                    elif not result["frames"]:
                        self.media_report.setText("Projet vide : aucune image à afficher.")
                    else:
                        self.media_report.setText(f"{len(result['frames'])} image(s) MLT décodée(s) · révision {result['revision']}.")
                        self.show_preview(result)
                    self.status.setText("Aperçu muet · aucune modification du projet.")
                elif action=="rights":
                    self.show_rights(result)
                    self.status.setText("Bilan déclaratif consulté · aucune publication ni export.")
                elif action=="handoff":
                    self.session,page,snapshot=result
                    self.show_page(page)
                    self.show_snapshot(snapshot)
                    self.status.setText("Projet ouvert depuis React · session partagée · révision "+str(snapshot["revision"]))
                elif action=="connect":
                    self.session,result=result
                    self.show_page(result)
                elif action=="page":
                    self.show_page(result)
                else:
                    self.show_snapshot(result)
            except ValueError as exc:
                if action in ("media","proxy","preview","rights"):
                    self.media_report.setText("Vérification refusée : "+str(exc))
                    self.status.setText("Recharge le projet ou reconnecte la session si nécessaire.")
                else:
                    self.disconnect()
                    self.status.setText("Lecture refusée : "+str(exc))
            except Exception:
                if action in ("media","proxy","preview","rights"):
                    self.media_report.setText("Vérification interrompue ; résultat non confirmé.")
                    self.status.setText("Recharge le projet ou reconnecte la session si nécessaire.")
                else:
                    self.disconnect()
                    self.status.setText("Lecture impossible. Reconnecte le Studio.")
            finally:
                self.cancel_media=None
                self.controls()

        def show_page(self,page):
            self.page=page
            self.catalog.clear()
            for row in page["projects"]:
                item=QTreeWidgetItem([row["name"]+(" [archivé]" if row["archived"] else ""),str(row["revision"])])
                item.setData(0,Qt.ItemDataRole.UserRole,row["id"])
                self.catalog.addTopLevelItem(item)
            self.status.setText(f"Session vérifiée · {len(page['projects'])} projet(s) · page {page['offset']//PAGE+1}.")

        def show_snapshot(self,snapshot):
            self.snapshot=snapshot
            doc=snapshot["document"]
            settings=doc["settings"]
            rows=transport.timeline_rows(snapshot)
            end=max((c["start"]+c["duration"] for t in rows for c in t["clips"]),default=0)
            self.detail.setText(f"{doc['name']} · révision {snapshot['revision']} · format v{doc['schema_version']}"+
                                (" · archivé" if doc["archived"] else "")+
                                f"\n{settings['width']} × {settings['height']} · {settings['fps_num']}/{settings['fps_den']} i/s · {end/TICKS:.3f} s · {len(rows)} piste(s)")
            self.tracks.clear()
            self.scene.clear()
            width=640
            horizon=max(end,TICKS)
            for i,track in enumerate(rows):
                state=", ".join(k for k,v in (("verrouillée",track["locked"]),("muette",track["muted"]),("masquée",track["hidden"])) if v)
                parent=QTreeWidgetItem([track["name"],track["type"]+(" · "+state if state else ""),"","",""])
                self.tracks.addTopLevelItem(parent)
                y=30+i*46
                label=self.scene.addSimpleText(track["name"][:18])
                label.setBrush(QBrush(QColor("#cdd8e9")))
                label.setPos(4,y+7)
                self.scene.addRect(150,y,width,35,QPen(QColor("#46566e")),QBrush(QColor("#182230")))
                for clip in track["clips"]:
                    child=QTreeWidgetItem([clip["name"],"",str(clip["start"]),str(clip["duration"]),str(clip["source_in"])])
                    parent.addChild(child)
                    x=150+width*clip["start"]/horizon
                    w=max(1,width*clip["duration"]/horizon)
                    color="#426d9c" if track["type"] not in ("audio","music","narration") else "#377963"
                    rect=self.scene.addRect(x,y+3,w,29,QPen(QColor("#93b0cb")),QBrush(QColor(color)))
                    rect.setToolTip(clip["name"].replace("&","&amp;").replace("<","&lt;").replace(">","&gt;")+
                                    f"\nDébut : {clip['start']} · durée : {clip['duration']} ticks")
                parent.setExpanded(True)
            axis=self.scene.addSimpleText(f"0 s — {horizon/TICKS:.3f} s (aperçu structurel)")
            axis.setBrush(QBrush(QColor("#cdd8e9")))
            axis.setPos(150,0)
            self.scene.setSceneRect(0,0,810,max(80,40+46*len(rows)))
            self.status.setText("Révision chargée en lecture seule. Aucun média n'a été lu.")

        def closeEvent(self,event):
            if self.future is not None:
                if self.action in ("media","proxy","preview"):
                    self.cancel_check()
                self.status.setText("Opération en cours ; fermeture disponible après libération des ressources.")
                event.ignore()
                return
            self.timer.stop()
            self.pool.shutdown(wait=True,cancel_futures=True)
            self.session=None
            event.accept()

    return Window()


def apply_style(app):
    app.setStyle("Fusion")
    app.setStyleSheet("""
        QWidget {background:#151b25;color:#e5eaf2;font-size:13px;}
        QLineEdit,QTreeWidget,QGraphicsView {background:#202938;border:1px solid #46566e;}
        QHeaderView::section {background:#273448;color:#e5eaf2;padding:6px;border:0;}
        QPushButton {background:#29384c;border:1px solid #50627e;padding:7px 12px;border-radius:4px;}
        QPushButton:disabled {color:#738196;background:#1a222f;}
        QTreeWidget::item:selected {background:#365c89;}
    """)


def main(handoff=None):
    from PySide6.QtWidgets import QApplication
    app=QApplication([sys.argv[0]])
    apply_style(app)
    window=create_workspace()
    window.show()
    if handoff is not None:
        window.start("handoff",transport.connect_handoff,handoff)
        handoff=None
    return app.exec()


if __name__=="__main__":
    if sys.argv[1:]==["--launch-stdin"]:
        raw=sys.stdin.buffer.read(1025)
        sys.stdin.close()
        sys.exit(main(raw))
    if len(sys.argv)!=1:
        sys.exit(2)
    sys.exit(main())

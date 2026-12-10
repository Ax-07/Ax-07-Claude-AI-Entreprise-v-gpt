"""Moniteur interactif MLT muet, ou recette synthétique sans serveur."""
import argparse
import json
from pathlib import Path
import runpy
import sys
from threading import Thread
import time

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]))
from ai_studio.studio import project_player as player
from ai_studio.studio import project_mlt as pm


def serve(folder,root):
    layout=json.loads((folder/"plan.json").read_text(encoding="utf-8"))
    runpy.run_path(str(HERE/"studio_native_poc.py"))["isolate_audio_plugins"](folder)
    import mlt7
    black=folder/"background-black.mp4" if pm.longest_gap(layout) else None
    graph=pm.Graph(mlt7,layout,root,black)
    player.serve_frames(graph,folder)


def show_player(parent,sources,title="Projet réel"):
    from PySide6.QtCore import Qt,QTimer
    from PySide6.QtGui import QImage,QPixmap
    from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QSlider

    class Dialog(QDialog):
        def __init__(self):
            super().__init__(parent)
            self.setWindowTitle("Command HQ | Moniteur MLT interactif — 08A.2.4.1")
            self.resize(850,600)
            self.box=player.Mailbox()
            self.layout_data=None
            self.epoch=0
            self.last_serial=-1
            self.target=0
            self.shown=None
            self.playing=False
            self.origin=0
            self.origin_ns=0
            self.skipped=0
            self.delivered=0
            self.closing=False
            self.report="Aucun résultat."
            self.image=None
            layout=QVBoxLayout(self)
            self.note=QLabel(title+" · aperçu vidéo muet · lecture seule")
            self.note.setTextFormat(Qt.TextFormat.PlainText)
            self.note.setWordWrap(True)
            layout.addWidget(self.note)
            self.picture=QLabel("Préparation des médias…")
            self.picture.setStyleSheet("background:#090c12;color:#e5eaf2;")
            self.picture.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.picture.setMinimumSize(320,180)
            layout.addWidget(self.picture,1)
            self.slider=QSlider(Qt.Orientation.Horizontal)
            self.slider.setRange(0,0)
            layout.addWidget(self.slider)
            row=QHBoxLayout()
            self.prev=QPushButton("Image −1")
            self.play=QPushButton("Lecture")
            self.next=QPushButton("Image +1")
            self.close_button=QPushButton("Fermer / annuler")
            for button in (self.prev,self.play,self.next):
                row.addWidget(button)
            row.addStretch(1)
            row.addWidget(self.close_button)
            layout.addLayout(row)
            self.position=QLabel("Position : —")
            self.status=QLabel("Préparation des proxies et du moteur MLT…")
            self.status.setTextFormat(Qt.TextFormat.PlainText)
            self.status.setWordWrap(True)
            layout.addWidget(self.position)
            layout.addWidget(self.status)
            self.slider.valueChanged.connect(self.seek)
            self.prev.clicked.connect(lambda:self.seek(max(0,self.target-1)))
            self.next.clicked.connect(lambda:self.seek(min(self.layout_data["total"]-1,self.target+1)))
            self.play.clicked.connect(self.toggle)
            self.close_button.clicked.connect(self.reject)
            self.timer=QTimer(self)
            self.timer.setTimerType(Qt.TimerType.PreciseTimer)
            self.timer.setInterval(10)
            self.timer.timeout.connect(self.tick)
            self.thread=Thread(target=player.worker,args=(self.box,sources),name="studio-real-player")
            self.controls(False)
            self.thread.start()
            self.timer.start()

        def controls(self,ready):
            for button in (self.prev,self.next,self.play,self.slider):
                button.setEnabled(ready and not self.closing)
            self.play.setText("Pause" if self.playing else "Lecture")
            self.close_button.setEnabled(not self.closing)

        def set_target(self,pos):
            self.target=pos
            old=self.slider.blockSignals(True)
            self.slider.setValue(pos)
            self.slider.blockSignals(old)

        def seek(self,pos):
            if self.layout_data is None or self.closing:
                return
            self.playing=False
            self.set_target(pos)
            epoch=self.box.request(pos,seek=True)
            if epoch is not None:
                self.epoch=epoch
                self.shown=None
                self.image=None
                self.picture.clear()
                self.picture.setText("Décodage de l'image demandée…")
            self.controls(epoch is not None)

        def toggle(self):
            if self.layout_data is None or self.closing:
                return
            if self.playing:
                self.seek(self.target)
                return
            if self.target==self.layout_data["total"]-1:
                self.seek(0)
            self.origin=self.target
            self.origin_ns=time.monotonic_ns()
            self.playing=True
            self.controls(True)

        def display(self,raw):
            w,h=self.layout_data["width"],self.layout_data["height"]
            self.image=QImage(raw,w,h,w*3,QImage.Format.Format_RGB888).copy()
            self.paint_frame()

        def paint_frame(self):
            if self.image is not None:
                self.picture.setPixmap(QPixmap.fromImage(self.image).scaled(self.picture.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.SmoothTransformation))

        def resizeEvent(self,event):
            super().resizeEvent(event)
            self.paint_frame()

        def tick(self):
            state,message,layout,result=self.box.view()
            if self.closing:
                if not self.thread.is_alive():
                    self.timer.stop()
                    self.thread.join()
                    if state=="error":
                        self.report=message
                    super().reject()
                return
            if state in ("closed","error"):
                self.playing=False
                self.image=None
                self.picture.clear()
                self.picture.setText("Moniteur arrêté")
                self.report=message or "Lecture terminée."
                self.status.setText(self.report)
                self.controls(False)
                return
            if state!="ready":
                return
            if self.layout_data is None:
                self.layout_data=layout
                self.slider.setRange(0,layout["total"]-1)
                self.status.setText(f"{layout['width']} × {layout['height']} · "
                                    f"{layout['fps_num']}/{layout['fps_den']} i/s · lecture muette")
                self.seek(0)
            if self.playing:
                target=player.clock_position(layout,self.origin,time.monotonic_ns()-self.origin_ns)
                if target!=self.target:
                    self.set_target(target)
                    self.box.request(target)
            if result is not None:
                epoch,serial,pos,raw=result
                if epoch==self.epoch and serial!=self.last_serial:
                    self.last_serial=serial
                    if self.playing and self.shown is not None:
                        self.skipped+=max(0,pos-self.shown-1)
                    self.shown=pos
                    self.delivered+=1
                    self.display(raw)
                    if self.playing and pos==layout["total"]-1:
                        self.playing=False
                        self.controls(True)
            actual="—" if self.shown is None else str(self.shown)
            seconds=self.target*layout["fps_den"]/layout["fps_num"]
            self.position.setText(f"Demandée : {self.target}/{layout['total']-1} · {seconds:.3f} s · "
                                  f"Affichée : {actual}")
            self.report=f"{self.delivered} image(s) affichée(s) · {self.skipped} saut(s) observé(s) en lecture"
            self.status.setText(self.report+" · sans audio")

        def reject(self):
            if self.closing:
                return
            self.closing=True
            self.playing=False
            self.box.stop.set()
            self.controls(False)
            self.status.setText("Arrêt du moteur et nettoyage des copies temporaires…")

        def closeEvent(self,event):
            self.reject()
            event.ignore()

    dialog=Dialog()
    dialog.exec()
    return dialog.report


def native_check():
    box=player.Mailbox()
    thread=Thread(target=player.worker,args=(box,player.demo_sources))
    thread.start()
    def await_value(test,timeout=90):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            state,message,layout,result=box.view()
            if state in ("error","closed"):
                raise RuntimeError(message or "Moteur arrêté")
            if test(state,layout,result):
                return layout,result
            time.sleep(.01)
        raise RuntimeError("Délai recette lecteur")
    try:
        layout,_=await_value(lambda state,_,result:state=="ready")
        checks=0
        # Aller-retour et sauts rapides : couleurs aux positions exactes.
        for pos,color in ((0,"black"),(5,"red"),(54,"red"),(55,"black"),(75,"blue"),
                          (124,"blue"),(149,"black"),(6,"red"),(78,"blue"),(4,"black")):
            epoch=box.request(pos,seek=True)
            _,result=await_value(lambda state,_,r:r is not None and r[0]==epoch and r[2]==pos,15)
            raw=result[3]
            i=(90*320+160)*3
            r,g,b=raw[i:i+3]
            valid=max(r,g,b)<=12 if color=="black" else (
                r>=180 and max(g,b)<=45 if color=="red" else b>=180 and max(r,g)<=45)
            if not valid:
                raise RuntimeError(f"Image {pos} : RGB {(r,g,b)}, attendu {color}")
            checks+=1
        for pos in range(50):
            box.request(pos,seek=True)
        epoch=box.request(80,seek=True)
        await_value(lambda state,_,r:r is not None and r[0]==epoch and r[2]==80,15)
        checks+=1
    finally:
        box.stop.set()
        thread.join(timeout=45)
        if thread.is_alive():
            raise RuntimeError("Arrêt du lecteur non confirmé")
    if box.view()[0]!="closed":
        raise RuntimeError(box.view()[1])
    print(json.dumps({"status":"ok","frames":layout["total"],"checks":checks,"scope":"MLT interactive RGB, no audio"}))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--serve",nargs=2,type=Path)
    modes.add_argument("--demo",action="store_true")
    modes.add_argument("--check",action="store_true")
    args=parser.parse_args()
    if args.serve:
        serve(*args.serve)
    elif args.check:
        native_check()
    else:
        from PySide6.QtWidgets import QApplication
        app=QApplication([sys.argv[0]])
        app.setStyle("Fusion")
        show_player(None,player.demo_sources,"Démonstration synthétique · 6 secondes")


if __name__=="__main__":
    main()

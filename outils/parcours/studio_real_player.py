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
from ai_studio.studio import project_mlt as pm, project_audio as audio


def serve(folder,root,memory_name=None):
    layout=json.loads((folder/"plan.json").read_text(encoding="utf-8"))
    runpy.run_path(str(HERE/"studio_native_poc.py"))["isolate_audio_plugins"](folder)
    import mlt7
    black=folder/"background-black.mp4" if pm.longest_gap(layout) else None
    if layout.get("dynamic"):
        from ai_studio.studio.project_dynamic import DynamicGraph
        graph=DynamicGraph(mlt7,layout,root,black)
    else:
        graph=pm.Graph(mlt7,layout,root,black)
    if memory_name is None:
        player.serve_frames(graph,folder)
    else:
        from ai_studio.studio import player_memory
        with player_memory.Channel.attach(memory_name,layout) as channel:
            player_memory.serve(graph,channel)


def show_player(parent,sources,title="Projet réel"):
    from PySide6.QtCore import Qt,QTimer,QBuffer,QByteArray,QIODevice
    from PySide6.QtMultimedia import QAudioFormat,QAudioSink,QMediaDevices,QtAudio
    from PySide6.QtGui import QImage,QPixmap
    from PySide6.QtWidgets import QDialog,QVBoxLayout,QHBoxLayout,QLabel,QPushButton,QSlider

    class Dialog(QDialog):
        def __init__(self):
            super().__init__(parent)
            self.setWindowTitle("Command HQ | Moniteur MLT interactif — 08A.2.4.2")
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
            self.sink=None
            self.buffer=None
            self.audio_required=False
            self.audio_error=""
            self.pending_play=False
            self.max_lag=0
            self.skipped=0
            self.delivered=0
            self.closing=False
            self.report="Aucun résultat."
            self.image=None
            layout=QVBoxLayout(self)
            self.note=QLabel(title+" · aperçu audiovisuel expérimental · lecture seule")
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
            self.status=QLabel("Préparation des proxies, du mixage PCM et du moteur MLT…")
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
            self.play.setEnabled(ready and not self.closing and not self.audio_error and
                                 (self.playing or self.shown==self.target))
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
            self.stop_audio()
            self.playing=False
            self.pending_play=False
            self.set_target(pos)
            epoch=self.box.request(pos,seek=True)
            if epoch is not None:
                self.epoch=epoch
                self.shown=None
                self.image=None
                self.picture.clear()
                self.picture.setText("Décodage de l'image demandée…")
            self.controls(epoch is not None)

        def setup_audio(self):
            pcm=self.box.audio_data()
            self.audio_required=bool(self.layout_data.get("audio"))
            if not self.audio_required:
                return
            if pcm is None or len(pcm)!=audio.total_samples(self.layout_data)*4:
                self.audio_error="Mixage PCM indisponible."
                return
            fmt=QAudioFormat()
            fmt.setSampleRate(audio.RATE)
            fmt.setChannelCount(2)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            device=QMediaDevices.defaultAudioOutput()
            if device.isNull() or not device.isFormatSupported(fmt):
                self.audio_error="Sortie audio 48 kHz stéréo indisponible ; lecture bloquée."
                return
            self.buffer=QBuffer(self)
            self.buffer.setData(QByteArray(pcm))
            if not self.buffer.open(QIODevice.OpenModeFlag.ReadOnly):
                self.audio_error="Tampon audio indisponible."
                return
            self.sink=QAudioSink(device,fmt,self)
            self.sink.setVolume(.18)
            self.sink.setBufferSize(audio.RATE*4//10)

        def stop_audio(self):
            if self.sink is not None:
                self.sink.reset()

        def begin_play(self):
            if self.audio_error or self.shown!=self.target:
                return
            self.origin=self.target
            self.origin_ns=time.monotonic_ns()
            if self.audio_required:
                self.stop_audio()
                if self.sink is None or not self.buffer.seek(audio.frame_sample(self.layout_data,self.origin)*4):
                    self.audio_error="Position PCM indisponible."
                    self.controls(True)
                    return
                self.sink.start(self.buffer)
            self.playing=True
            self.pending_play=False
            self.controls(True)

        def toggle(self):
            if self.layout_data is None or self.closing or self.audio_error:
                return
            if self.playing:
                self.seek(self.target)
                return
            if self.target==self.layout_data["total"]-1:
                self.seek(0)
                self.pending_play=True
                return
            self.begin_play()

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
                self.stop_audio()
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
                self.setup_audio()
                self.seek(0)
            audio_ended=False
            if self.playing:
                if self.audio_required:
                    state_audio=self.sink.state()
                    if self.sink.error()!=QtAudio.Error.NoError or state_audio==QtAudio.State.StoppedState:
                        self.stop_audio()
                        self.playing=False
                        self.audio_error="Sortie audio interrompue ; lecture arrêtée."
                        self.controls(True)
                        target=self.target
                    elif state_audio==QtAudio.State.IdleState and self.buffer.atEnd():
                        target=layout["total"]-1
                        audio_ended=True
                    else:
                        target=audio.audio_position(layout,self.origin,self.sink.processedUSecs())
                else:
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
                    if self.pending_play and pos==self.target:
                        self.begin_play()
                    if self.playing:
                        self.max_lag=max(self.max_lag,max(0,self.target-pos))
                    self.controls(True)
            if self.playing and self.shown==layout["total"]-1 and (not self.audio_required or audio_ended):
                self.stop_audio()
                self.playing=False
                self.controls(True)
            actual="—" if self.shown is None else str(self.shown)
            seconds=self.target*layout["fps_den"]/layout["fps_num"]
            self.position.setText(f"Demandée : {self.target}/{layout['total']-1} · {seconds:.3f} s · "
                                  f"Affichée : {actual}")
            self.report=f"{self.delivered} image(s) affichée(s) · {self.skipped} saut(s) · retard max observé {self.max_lag} image(s)"
            mode="horloge audio" if self.audio_required else "sans piste sonore · horloge monotone"
            self.status.setText(self.audio_error or self.report+" · "+mode)

        def reject(self):
            if self.closing:
                return
            self.closing=True
            self.playing=False
            self.stop_audio()
            if self.buffer is not None:
                self.buffer.close()
                self.buffer.setData(QByteArray())
            self.box.stop.set()
            self.controls(False)
            self.status.setText("Arrêt du moteur et nettoyage des copies temporaires…")

        def closeEvent(self,event):
            self.reject()
            event.ignore()

    dialog=Dialog()
    dialog.exec()
    return dialog.report


def native_check(memory=False):
    box=player.Mailbox(memory=memory)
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
        pcm=box.audio_data()
        if pcm is None or len(pcm)!=6*48000*4:
            raise RuntimeError("Durée PCM divergente")
        from array import array
        def tone(start,end,freq):
            import math
            values=array("h",pcm[start*4:end*4:1])
            if sys.byteorder!="little":
                values.byteswap()
            return abs(sum(v*complex(math.cos(2*math.pi*freq*i/48000),
                           math.sin(2*math.pi*freq*i/48000)) for i,v in enumerate(values[::2])))/max(1,len(values)//2)
        for start,end,expected in ((0,4800,()),(24000,28800,(440,)),(120000,124800,()),
                                   (153600,158400,(880,)),(177600,182400,(440,880)),(264000,268800,())):
            for freq in (440,880):
                amp=tone(start,end,freq)
                if (freq in expected and amp<500) or (freq not in expected and amp>20):
                    raise RuntimeError(f"Mixage divergent : {start}, {freq} Hz, amplitude {amp:.1f}")
                checks+=1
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
        timings=[]
        if memory:
            for pos in range(layout["total"]):
                started=time.monotonic_ns()
                epoch=box.request(pos,seek=True)
                # Attente de notification plutôt que polling 10 ms pour le benchmark.
                with box.changed:
                    deadline=time.monotonic()+15
                    while box.result is None or box.result[0]!=epoch:
                        if box.state!="ready" or time.monotonic()>=deadline:
                            raise RuntimeError("Décodage mémoire interrompu")
                        box.changed.wait(timeout=.05)
                    timing=box.timing
                    if timing is None:
                        raise RuntimeError("Mesures IPC manquantes")
                    timings.append((*timing,(time.monotonic_ns()-started)//1000))
    finally:
        box.stop.set()
        thread.join(timeout=45)
        if thread.is_alive():
            raise RuntimeError("Arrêt du lecteur non confirmé")
    if box.view()[0]!="closed":
        raise RuntimeError(box.view()[1])
    report={"status":"ok","frames":layout["total"],"checks":checks,"scope":"MLT interactive RGB + PCM mix, no audio device"}
    if memory:
        from statistics import median
        report["transport"]="windows-shared-memory"
        report["samples"]=len(timings)
        for col,name in enumerate(("decode","ipc","roundtrip")):
            values=sorted(t[col]/1000 for t in timings)
            report[name+"_median_ms"]=round(median(values),3)
            report[name+"_p95_ms"]=round(values[(95*len(values)+99)//100-1],3)
    print(json.dumps(report))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--serve",nargs=2,type=Path)
    modes.add_argument("--serve-memory",nargs=3)
    modes.add_argument("--check-memory",action="store_true")
    modes.add_argument("--demo",action="store_true")
    modes.add_argument("--check",action="store_true")
    args=parser.parse_args()
    if args.serve:
        serve(*args.serve)
    elif args.serve_memory:
        folder,root,name=args.serve_memory
        serve(Path(folder),Path(root),name)
    elif args.check or args.check_memory:
        native_check(memory=args.check_memory)
    else:
        from PySide6.QtWidgets import QApplication
        app=QApplication([sys.argv[0]])
        app.setStyle("Fusion")
        show_player(None,player.demo_sources,"Démonstration synthétique · 6 secondes")


if __name__=="__main__":
    main()

"""Recette Chromium du Studio avec le vrai serveur du socle, composition éphémère."""
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import wave
from playwright.sync_api import sync_playwright
from ai_studio.config import load_config
from ai_studio.db import DB
from ai_studio.auth import COOKIE,get_key
from ai_studio.server import make_server
from ai_studio.studio import media
from ai_studio.studio.repository import Store,EMPTY_LICENSE
from smoke_studio_arrangement import check_arrangement


def main():
    out=Path(sys.argv[1]).resolve();out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="studio-socle-browser-") as tmp:
        cfg=load_config(Path(tmp))
        db=DB(cfg.db_path)
        try:
            store=Store(cfg)
            buf=io.BytesIO()
            with wave.open(buf,"wb") as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(8000)
                w.writeframes(b"\0\0"*16000)
            raw=buf.getvalue()
            a=media.import_stream(cfg,store,io.BytesIO(raw),"template-silence.wav",len(raw))
            store.set_license(a["id"],{**EMPTY_LICENSE,"status":"owned"},EMPTY_LICENSE)
            srv=make_server(cfg,0)
            thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
            base="http://127.0.0.1:"+str(srv.server_address[1])
            try:
                with sync_playwright() as pw:
                    browser=pw.chromium.launch()
                    context=browser.new_context(viewport={"width":1440,"height":1000})
                    page=context.new_page()
                    assert page.request.get(base+"/api/studio-edit/projects").status==401
                    assert page.request.get(base+"/studio/montage.html").status==401
                    context.add_cookies([{"name":COOKIE,"value":get_key(cfg),"url":base}])
                    assert page.request.get(base+"/api/status").status==200
                    assert page.request.post(base+"/api/studio-edit/projects",data={"name":"Refus","preset":"16:9"}).status==403
                    assert page.request.post(base+"/api/studio-edit/projects",headers={"X-AI-Studio":"1","Origin":"https://example.invalid"},data={"name":"Refus","preset":"16:9"}).status==403
                    check_arrangement(page,cfg,out,base)
                    browser.close()
                result=subprocess.run([sys.executable,"-m","ai_studio.studio","--data-dir",str(cfg.data_dir),"list"],
                                      capture_output=True,text=True,timeout=30)
                assert result.returncode==0,result.stderr
                assert "Montage arrangement H1 fictif" in result.stdout
                print("Recette Chromium socle/Studio + CLI : OK",flush=True)
            finally:
                srv.shutdown();srv.server_close();thread.join(10)
        finally:
            db.conn.close()


if __name__=="__main__":
    main()

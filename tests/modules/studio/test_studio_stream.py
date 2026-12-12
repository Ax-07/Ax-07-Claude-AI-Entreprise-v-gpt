"""HTTP réel : authentification, plages, refus de corruption et chemins."""
import http.client
import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from ai_studio.studio import media
from ai_studio.studio.repository import Store
from ai_studio.studio.stream import SLOTS
from ai_studio.studio.file_identity import descriptor_identity, verify_path, OPEN_FLAGS
from ai_studio.studio.models import StudioError
from test_server import ServerBase


class StreamTest(ServerBase):
    def setUp(self):
        super().setUp()
        self.store = Store(self.cfg)
        self.data = bytes(range(256))*1025
        with patch.object(media,"probe",return_value=("audio",240000,None,None,"pcm_s16le")):
            self.asset = media.import_stream(self.cfg,self.store,io.BytesIO(self.data),"demo.wav",len(self.data))
        self.path = "/api/studio-edit/assets/"+self.asset["id"]+"/stream"

    def get(self,headers=None,session=True,path=None):
        h = {"Cookie":self.owner_cookie()} if session else {}
        h.update(headers or {})
        with_connection = http.client.HTTPConnection("127.0.0.1",self.port,timeout=10)
        try:
            with_connection.request("GET",path or self.path,headers=h)
            response = with_connection.getresponse()
            return response.status,dict(response.getheaders()),response.read()
        finally:
            with_connection.close()

    def test_full_and_ranges(self):
        status,h,data = self.get()
        self.assertEqual(status,200,repr(data[:200]))
        self.assertEqual(data,self.data)
        self.assertEqual(h["Content-Type"],"audio/wav")
        self.assertEqual(h["Accept-Ranges"],"bytes")
        self.assertEqual(h["Cross-Origin-Resource-Policy"],"same-origin")
        for value,a,b in (("bytes=2-10",2,10),("bytes=131070-131090",131070,131090),
                           ("bytes=20-",20,len(self.data)-1),("bytes=-12",len(self.data)-12,len(self.data)-1),
                           ("bytes=0-999999",0,len(self.data)-1)):
            with self.subTest(value=value):
                code,headers,raw = self.get({"Range":value})
                self.assertEqual(code,206)
                self.assertEqual(raw,self.data[a:b+1])
                self.assertEqual(headers["Content-Length"],str(b-a+1))
                self.assertEqual(headers["Content-Range"],f"bytes {a}-{b}/{len(self.data)}")
        self.assertEqual(self.get({"Range":"bytes=0-2","If-Range":h["ETag"]})[0],206)
        self.assertEqual(self.get({"Range":"bytes=0-2","If-Range":'"old"'})[2],self.data)

    def test_thumbnail_auth_and_audio_refusal(self):
        path = self.path.replace("/stream", "/thumbnail")
        self.assertEqual(self.get(path=path, session=False)[0], 401)
        self.assertEqual(self.get(path=path, headers={"Sec-Fetch-Site":"cross-site"})[0], 403)
        self.assertEqual(self.get(path=path)[0], 400)
        self.assertEqual(self.get(path="/api/studio-edit/assets/"+"0"*32+"/thumbnail")[0], 404)

    def test_thumbnail_image_cache_and_integrity(self):
        from ai_studio.studio import thumbnail
        data = b"synthetic-image"
        with patch.object(media,"probe",return_value=("image",0,16,16,"png")):
            asset = media.import_stream(self.cfg,self.store,io.BytesIO(data),"thumb.png",len(data))
        path = "/api/studio-edit/assets/"+asset["id"]+"/thumbnail"
        jpeg = bytes.fromhex("ffd8ffd9")
        def fake_run(args, **kwargs):
            Path(args[-1]).write_bytes(jpeg)
        with patch.object(thumbnail,"tool",return_value="ffmpeg"), patch.object(thumbnail.subprocess,"run",side_effect=fake_run) as run:
            code,headers,raw = self.get(path=path)
            self.assertEqual((code,raw),(200,jpeg))
            self.assertEqual(headers["Content-Type"],"image/jpeg")
            self.assertEqual(self.get(path=path)[2],jpeg)
            self.assertEqual(run.call_count,1)
            (self.store.blobs/(asset["sha256"]+".png")).write_bytes(b"x"*len(data))
            self.assertEqual(self.get(path=path)[0],400)

    @unittest.skipUnless(os.environ.get("STUDIO_TEST_REAL_THUMBNAIL") == "1", "Recette FFmpeg opt-in")
    def test_real_video_thumbnails(self):
        import subprocess
        import shutil
        from ai_studio.studio import thumbnail
        binary = shutil.which("ffmpeg")
        self.assertIsNotNone(binary)
        with tempfile.TemporaryDirectory() as directory:
            for size in ("320x180", "180x320"):
                source = Path(directory)/("clip-"+size+".mp4")
                subprocess.run([binary,"-v","error","-f","lavfi","-i",
                                "testsrc2=s="+size+":r=30:d=1","-c:v","libx264",
                                "-threads","1",str(source)],check=True,timeout=15)
                with source.open("rb") as f:
                    asset = media.import_stream(self.cfg,self.store,f,source.name,source.stat().st_size)
                with patch.object(thumbnail,"tool",return_value=binary):
                    code,headers,raw=self.get(path="/api/studio-edit/assets/"+asset["id"]+"/thumbnail")
                self.assertEqual(code,200,repr(raw[:200]))
                self.assertEqual(headers["Content-Type"],"image/jpeg")
                self.assertTrue(raw.startswith(bytes.fromhex("ffd8")))
                jpeg=source.with_suffix(".jpg")
                jpeg.write_bytes(raw)
                probe=subprocess.check_output([shutil.which("ffprobe"),"-v","error","-show_entries",
                                              "stream=width,height","-of","csv=p=0",str(jpeg)],timeout=10)
                self.assertEqual(probe.strip(),b"240,136")

    def test_invalid_ranges(self):
        for value in ("bytes=999999-","bytes=5-2","bytes=-0","bytes=0-1,4-5","items=0-1","bytes=-","bytes="+("1"*21)+"-"):
            with self.subTest(value=value):
                code,h,raw = self.get({"Range":value})
                self.assertEqual((code,raw),(416,b""))
                self.assertEqual(h["Content-Range"],f"bytes */{len(self.data)}")

    def test_auth_and_paths(self):
        self.assertEqual(self.get(session=False)[0],401)
        self.assertEqual(self.get({"Origin":"https://other.invalid"})[0],403)
        self.assertEqual(self.get({"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.get(path="/api/studio-edit/assets/"+"0"*32+"/stream")[0],404)
        self.assertEqual(self.get(path="/api/studio-edit/assets/%2e%2e/stream")[0],400)

    def test_corruption_and_missing(self):
        blob = self.store.blobs/(self.asset["sha256"]+".wav")
        blob.write_bytes(b"x"*len(self.data))
        self.assertEqual(self.get({"Range":"bytes=0-2"})[0],400)
        blob.unlink()
        self.assertEqual(self.get()[0],404)

    def test_concurrency_limit(self):
        acquired = 0
        try:
            while SLOTS.acquire(blocking=False):
                acquired += 1
            self.assertEqual(self.get()[0],503)
        finally:
            for _ in range(acquired):
                SLOTS.release()
        self.assertEqual(self.get({"Range":"bytes=0-1"})[0],206)


    def test_blob_identity_distinguishes_same_size_same_content(self):
        blob = self.store.blobs/(self.asset["sha256"]+".wav")
        other = self.store.blobs/"other.wav"
        other.write_bytes(self.data)
        # Compare même contenu, même taille et mêmes dates de modification.
        st = blob.stat()
        os.utime(other,ns=(st.st_atime_ns,st.st_mtime_ns))
        first = os.open(blob,OPEN_FLAGS)
        try:
            identity = descriptor_identity(first)
            verify_path(blob,identity)
            with self.assertRaises(StudioError):
                verify_path(other,identity)
        finally:
            os.close(first)
        self.assertEqual(self.get({"Range":"bytes=0-1"})[0],206)

    def test_symlink_blob_is_rejected(self):
        blob = self.store.blobs/(self.asset["sha256"]+".wav")
        other = self.store.blobs/"original-test.wav"
        blob.rename(other)
        try:
            blob.symlink_to(other)
        except OSError:
            self.skipTest("Création de lien symbolique non autorisée sur cette machine")
        self.assertEqual(self.get()[0],400)

    def test_hardlink_blob_is_rejected(self):
        blob = self.store.blobs/(self.asset["sha256"]+".wav")
        other = self.store.blobs/"hardlink-test.wav"
        try:
            os.link(blob,other)
        except OSError:
            self.skipTest("Création de lien physique non autorisée sur cette machine")
        self.assertEqual(self.get()[0],400)


class DescriptorIdentityTest(unittest.TestCase):
    def test_descriptor_identity_stable_across_open_and_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/"blob.bin"
            p.write_bytes(b"synthetic")
            with p.open("rb") as a, p.open("rb") as b:
                identity = descriptor_identity(a.fileno())
                self.assertEqual(identity,descriptor_identity(b.fileno()))
                self.assertEqual(identity[2],9)
                self.assertEqual(a.read(),b"synthetic")
                self.assertEqual(identity,descriptor_identity(a.fileno()))
                verify_path(p,identity)

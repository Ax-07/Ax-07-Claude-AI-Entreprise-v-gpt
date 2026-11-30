"""HTTP réel : authentification, plages, refus de corruption et chemins."""
import http.client
import io
from unittest.mock import patch
from ai_studio.auth import COOKIE, get_key
from ai_studio.studio import media
from ai_studio.studio.repository import Store
from ai_studio.studio.stream import byte_range, SLOTS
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
        h = {"Cookie":f"{COOKIE}={get_key(self.cfg)}"} if session else {}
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
        self.assertEqual((status,data),(200,self.data))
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

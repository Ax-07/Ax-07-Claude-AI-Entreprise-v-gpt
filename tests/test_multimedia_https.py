"""No real DNS, socket, TLS or HTTP in any test of this module."""
from contextlib import ExitStack
import http.client
import json
import os
import socket
import ssl
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from ai_studio.multimedia.contracts import Conflict, InvalidRequest, PaidDisabled, Request
from ai_studio.multimedia.runway import RunwayAdapter
from ai_studio.multimedia import runway_https as h

IP="93.184.216.34"
URL="https://dnznrvs05pmza.cloudfront.net/output.mp4?signature=fixture"
KEY="test-only-not-a-real-secret"
ID="17f20503-6c24-4c16-946b-35dbbce2af2f"


class HttpsTests(unittest.TestCase):
    def setUp(self):
        stack=ExitStack()
        self.addCleanup(stack.close)
        self.gate=stack.enter_context(patch.object(h,"_live_gate",return_value=None))
        self.dns=stack.enter_context(patch.object(h.net,"resolve",return_value=[IP]))
        self.raw=MagicMock()
        self.tls=MagicMock()
        self.raw.getpeername.return_value=(IP,443)
        self.tls.getpeername.return_value=(IP,443)
        self.sock=stack.enter_context(patch.object(h.socket,"socket",return_value=self.raw))
        self.context=MagicMock()
        self.context.check_hostname=True
        self.context.verify_mode=ssl.CERT_REQUIRED
        self.context.wrap_socket.return_value=self.tls
        self.ssl=stack.enter_context(patch.object(h.ssl,"create_default_context",return_value=self.context))
        self.conn=MagicMock()
        self.http=stack.enter_context(patch.object(h.http.client,"HTTPConnection",return_value=self.conn))
        self.response=MagicMock()
        self.conn.getresponse.return_value=self.response
        self.secret=stack.enter_context(patch.dict(os.environ,{h.SECRET_ENV:KEY},clear=True))
        self.request=Request("runway","gen4.5","text_to_video","Fixture",2,"16:9")
        self.reply(b'{"id":"'+ID.encode()+b'"}')

    def reply(self,data,mime="application/json",status=200,headers=None,chunks=None):
        self.response.status=status
        self.response.getheaders.return_value=headers if headers is not None else [
            ("Content-Type",mime),("Content-Length",str(len(data)))]
        self.response.read1.side_effect=list(chunks) if chunks is not None else [data]

    def test_public_gate_before_secret_dns_and_socket(self):
        t=h.DormantHttpsTransport()
        self.gate.side_effect=PaidDisabled("runway_live_disabled")
        with patch.object(h,"_read_secret",side_effect=AssertionError("secret read")):
            for fn in (lambda:t.request("POST","/v1/text_to_video",self.request),lambda:t.download(URL),
                       lambda:h._api_request("POST","/v1/text_to_video",self.request),lambda:h._download(URL),
                       lambda:h._exchange(h.API_HOST,"GET","/v1/organization",{},None,timeout=1,max_bytes=1,mime="application/json")):
                with self.assertRaises(PaidDisabled):
                    fn()
        with self.assertRaises(PaidDisabled):
            RunwayAdapter(t)
        self.dns.assert_not_called()
        self.sock.assert_not_called()

    def test_pin_numeric_address_and_verify_hostname(self):
        r=h._api_request("POST","/v1/text_to_video",self.request)
        self.assertEqual(r.payload,{"id":ID})
        self.dns.assert_called_once_with(h.API_HOST,443)
        self.sock.assert_called_once_with(socket.AF_INET,socket.SOCK_STREAM)
        self.raw.connect.assert_called_once_with((IP,443))
        self.context.wrap_socket.assert_called_once_with(self.raw,server_hostname=h.API_HOST,
                                                         do_handshake_on_connect=False)
        self.assertEqual(self.context.minimum_version,ssl.TLSVersion.TLSv1_2)
        self.tls.do_handshake.assert_called_once()
        self.assertEqual(self.conn.auto_open,0)
        call=self.conn.request.call_args
        self.assertEqual(call.args,("POST","/v1/text_to_video"))
        self.assertEqual(call.kwargs["headers"]["Authorization"],"Bearer "+KEY)
        self.assertEqual(call.kwargs["headers"]["X-Runway-Version"],"2024-11-06")
        self.assertEqual(json.loads(call.kwargs["body"])["model"],"gen4.5")
        self.raw.close.assert_called()
        self.tls.close.assert_called()
        self.response.close.assert_called()

    def test_ipv6_numeric_pin(self):
        ip="2606:4700:4700::1111"
        self.dns.return_value=[ip]
        self.raw.getpeername.return_value=(ip,443,0,0)
        self.tls.getpeername.return_value=(ip,443,0,0)
        h._api_request("GET","/v1/organization")
        self.sock.assert_called_once_with(socket.AF_INET6,socket.SOCK_STREAM)
        self.raw.connect.assert_called_once_with((ip,443,0,0))

    def test_mixed_dns_rejected_before_connection(self):
        self.dns.return_value=[IP,"127.0.0.1"]
        with self.assertRaisesRegex(Conflict,"unsafe_dns"):
            h._api_request("GET","/v1/organization")
        self.sock.assert_not_called()

    def test_tcp_peer_mismatch(self):
        self.raw.getpeername.return_value=("8.8.8.8",443)
        with self.assertRaisesRegex(Conflict,"peer_mismatch"):
            h._api_request("GET","/v1/organization")
        self.context.wrap_socket.assert_not_called()
        self.raw.close.assert_called()

    def test_tls_peer_mismatch(self):
        self.tls.getpeername.return_value=("8.8.8.8",443)
        with self.assertRaisesRegex(Conflict,"peer_mismatch"):
            h._api_request("GET","/v1/organization")
        self.conn.request.assert_not_called()

    def test_tls_verification_cannot_be_disabled(self):
        self.context.check_hostname=False
        self.context.verify_mode=ssl.CERT_NONE
        with self.assertRaisesRegex(Conflict,"tls_verification_required"):
            h._api_request("GET","/v1/organization")
        self.context.wrap_socket.assert_not_called()

    def test_tls_failure_no_retry_no_secret_leak(self):
        self.tls.do_handshake.side_effect=ssl.SSLCertVerificationError(KEY)
        with self.assertRaisesRegex(Conflict,"^https_exchange_failed$"):
            h._api_request("POST","/v1/text_to_video",self.request)
        self.assertEqual(self.sock.call_count,1)
        self.conn.request.assert_not_called()
        self.raw.close.assert_called()

    def test_post_timeout_not_retried(self):
        self.conn.getresponse.side_effect=TimeoutError(KEY)
        with self.assertRaisesRegex(Conflict,"^https_exchange_failed$"):
            h._api_request("POST","/v1/text_to_video",self.request)
        self.conn.request.assert_called_once()
        self.dns.assert_called_once()

    def test_redirect_refused_and_no_error_body(self):
        self.reply(b"secret",status=302,headers=[("Location","https://evil.invalid")])
        with self.assertRaisesRegex(Conflict,"unexpected_http_status"):
            h._api_request("GET","/v1/organization")
        self.response.read1.assert_not_called()
        self.conn.request.assert_called_once()

    def test_api_error_body_not_exposed(self):
        self.reply(KEY.encode(),status=429)
        self.assertIsNone(h._api_request("GET","/v1/organization").payload)
        self.response.read1.assert_not_called()

    def test_download_no_secret_and_bounded_chunks(self):
        self.reply(b"abcdef","video/mp4",chunks=[b"abc",b"def"])
        with patch.object(h,"_read_secret",side_effect=AssertionError("secret read")):
            r=h._download(URL)
        self.assertEqual(r.chunks,(b"abc",b"def"))
        self.assertEqual(r.content_length,6)
        call=self.conn.request.call_args
        self.assertEqual(call.args,("GET","/output.mp4?signature=fixture"))
        self.assertNotIn("Authorization",call.kwargs["headers"])
        self.assertNotIn("Cookie",call.kwargs["headers"])

    def test_download_rejects_truncation(self):
        self.reply(b"abcdef","video/mp4",chunks=[b"abc",b""])
        with self.assertRaisesRegex(Conflict,"truncated_response"):
            h._download(URL)

    def test_ambiguous_headers_and_size(self):
        for headers in ([("Content-Type","video/mp4"),("Content-Length","1"),("Content-Length","2")],
                        [("Content-Type","video/mp4"),("Content-Length","1"),("Transfer-Encoding","chunked")],
                        [("Content-Type","video/mp4"),("Content-Length",str(h.MAX_FILE+1))],
                        [("Content-Type","video/mp4"),("Content-Length","1"),("Content-Encoding","gzip")]):
            with self.subTest(headers=headers):
                self.reply(b"x",headers=headers)
                with self.assertRaises(Conflict):
                    h._download(URL)
        self.response.read1.assert_not_called()

    def test_route_and_secret_validation_before_dns(self):
        for method,path in (("GET","/v1/tasks/../organization"),("DELETE","/v1/organization"),
                            ("PATCH","/v1/organization"),("GET","https://evil.invalid")):
            with self.assertRaises(InvalidRequest):
                h._api_request(method,path)
        with patch.dict(os.environ,{h.SECRET_ENV:"bad\r\nheader"},clear=True):
            with self.assertRaisesRegex(Conflict,"runway_secret_unavailable"):
                h._api_request("GET","/v1/organization")
        self.dns.assert_not_called()

    def test_invalid_json_and_duplicate_keys(self):
        for data in (b'{"id":1,"id":2}',b'{"progress":NaN}',b'[]',b'\xff'):
            self.reply(data)
            with self.assertRaisesRegex(Conflict,"invalid_api_json"):
                h._api_request("GET","/v1/organization")

    def test_dns_deadline_and_bounded_worker(self):
        entered=threading.Event()
        release=threading.Event()
        finished=threading.Event()
        def blocked(*args):
            entered.set()
            try:
                release.wait(5)
                return [IP]
            finally:
                finished.set()
        self.dns.side_effect=blocked
        try:
            with self.assertRaisesRegex(Conflict,"dns_timeout"):
                h._resolve(h.API_HOST,time.monotonic()+.1)
            self.assertTrue(entered.is_set())
            with self.assertRaisesRegex(Conflict,"dns_busy"):
                h._resolve(h.API_HOST,time.monotonic()+1)
        finally:
            release.set()
            self.assertTrue(finished.wait(2))
            self.assertTrue(h._DNS_SLOT.acquire(timeout=2))
            h._DNS_SLOT.release()
        self.sock.assert_not_called()

    def test_expired_deadline_refused(self):
        with self.assertRaisesRegex(Conflict,"https_deadline"):
            h._remaining(time.monotonic()-1)


if __name__=="__main__":
    unittest.main()

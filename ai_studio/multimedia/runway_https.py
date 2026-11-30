"""Dormant HTTPS implementation, deliberately NOT accepted by RunwayAdapter.

Phase C3 tests mock DNS, socket, TLS and HTTP; no live activation switch.
Wire entry points also fail closed. Arbitrary Python code execution is not a security boundary.
"""
import http.client
import ipaddress
import json
import os
import queue
import re
import socket
import ssl
import threading
import time
from urllib.parse import urlsplit

from ai_studio import net
from .contracts import Conflict, InvalidRequest, PaidDisabled
from .media import MAX_FILE
from .runway import API_VERSION, DownloadReply, Reply, _id, build_request
from .runway_download import public_ip, validate_url

API_HOST = "api.dev.runwayml.com"
SECRET_ENV = "RUNWAYML_API_SECRET"
MAX_JSON = 256 * 1024
API_TIMEOUT = 20
DOWNLOAD_TIMEOUT = 30
_DNS_SLOT = threading.BoundedSemaphore(1)
_SECRET_PATTERN = re.compile(r"[A-Za-z0-9._~+/-]{1,2048}={0,2}\Z")


def _live_gate():
    # No environment flag, API key, caller bool, or local approval can unlock this.
    raise PaidDisabled("runway_live_disabled")


def _read_secret():
    value = os.environ.get(SECRET_ENV)
    if type(value) is not str or not _SECRET_PATTERN.fullmatch(value):
        raise Conflict("runway_secret_unavailable")
    return value


def _remaining(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise Conflict("https_deadline")
    return remaining


def _resolve(host, deadline):
    """Reuse the socle resolver; bound caller wait and outstanding DNS threads."""
    if not _DNS_SLOT.acquire(blocking=False):
        raise Conflict("dns_busy")
    out = queue.Queue(maxsize=1)

    def work():
        try:
            addresses = net.resolve(host,443)
            out.put_nowait(addresses)
        except Exception:
            out.put_nowait(None)
        finally:
            _DNS_SLOT.release()

    try:
        threading.Thread(target=work,daemon=True,name="runway-dns").start()
    except Exception:
        _DNS_SLOT.release()
        raise Conflict("dns_unavailable") from None
    try:
        addresses = out.get(timeout=_remaining(deadline))
    except queue.Empty:
        raise Conflict("dns_timeout") from None
    if (type(addresses) is not list or not 1<=len(addresses)<=16
            or not all(public_ip(ip) and net.ip_allowed(ip) for ip in addresses)):
        raise Conflict("unsafe_dns")
    return tuple(str(ipaddress.ip_address(ip)) for ip in addresses)


def _peer(sock, expected):
    value = sock.getpeername()[0]
    if not public_ip(value) or ipaddress.ip_address(value)!=ipaddress.ip_address(expected):
        raise Conflict("peer_mismatch")
    return str(ipaddress.ip_address(value))


def _header(response,name):
    values = [v for k,v in response.getheaders() if k.lower()==name]
    if len(values)>1:
        raise Conflict("ambiguous_response_header")
    return values[0] if values else None


def _read_body(response,tls,deadline,max_bytes,mime):
    if (_header(response,"transfer-encoding") is not None
            or _header(response,"content-range") is not None
            or _header(response,"content-encoding") not in (None,"identity")):
        raise Conflict("unsupported_response_encoding")
    content_type = _header(response,"content-type")
    length = _header(response,"content-length")
    if (type(content_type) is not str or content_type.split(";",1)[0].strip().lower()!=mime
            or type(length) is not str or not re.fullmatch(r"[0-9]{1,10}",length)):
        raise Conflict("invalid_response_headers")
    length = int(length)
    if not 0<length<=max_bytes:
        raise Conflict("response_size_limit")
    chunks=[]
    count=0
    while count<length:
        tls.settimeout(_remaining(deadline))
        chunk=response.read1(min(65536,length-count))
        if type(chunk) is not bytes or not chunk or len(chunk)>min(65536,length-count):
            raise Conflict("truncated_response")
        count+=len(chunk)
        chunks.append(chunk)
        if len(chunks)>4096:
            raise Conflict("response_fragment_limit")
    _remaining(deadline)
    return length,tuple(chunks)


def _exchange(host,method,target,headers,body,*,timeout,max_bytes,mime):
    """One direct TCP/TLS exchange, no proxy, redirect, alternate IP or retry."""
    _live_gate()
    deadline=time.monotonic()+timeout
    raw=tls=conn=response=timer=None
    current=[]
    try:
        addresses=_resolve(host,deadline)
        ip=addresses[0]
        address=ipaddress.ip_address(ip)
        family=socket.AF_INET6 if address.version==6 else socket.AF_INET
        raw=socket.socket(family,socket.SOCK_STREAM)
        current.append(raw)

        def expire():
            for sock in tuple(current):
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

        # Overall deadline, including slow headers/body, in addition to socket timeouts.
        timer=threading.Timer(_remaining(deadline),expire)
        timer.daemon=True
        timer.start()
        raw.settimeout(_remaining(deadline))
        raw.connect((ip,443,0,0) if address.version==6 else (ip,443))
        _peer(raw,ip)
        context=ssl.create_default_context(purpose=ssl.Purpose.SERVER_AUTH)
        context.minimum_version=ssl.TLSVersion.TLSv1_2
        if not context.check_hostname or context.verify_mode!=ssl.CERT_REQUIRED:
            raise Conflict("tls_verification_required")
        tls=context.wrap_socket(raw,server_hostname=host,do_handshake_on_connect=False)
        current.append(tls)
        tls.settimeout(_remaining(deadline))
        tls.do_handshake()
        peer=_peer(tls,ip)
        conn=http.client.HTTPConnection(host,443,timeout=_remaining(deadline))
        conn.auto_open=0
        conn.sock=tls
        tls.settimeout(_remaining(deadline))
        conn.request(method,target,body=body,headers=headers)
        tls.settimeout(_remaining(deadline))
        response=conn.getresponse()
        _remaining(deadline)
        status=response.status
        if type(status) is not int or not 100<=status<=599 or 300<=status<400:
            raise Conflict("unexpected_http_status")
        if status!=200:
            # Never return a raw error body or follow a Location header.
            return status,addresses,peer,0,()
        length,chunks=_read_body(response,tls,deadline,max_bytes,mime)
        return status,addresses,peer,length,chunks
    except (Conflict,InvalidRequest):
        raise
    except Exception:
        # No URL, secret, headers, raw exception, or provider text in public errors.
        raise Conflict("https_exchange_failed") from None
    finally:
        if timer is not None:
            timer.cancel()
        for resource in (response,conn,tls,raw):
            if resource is not None:
                try:
                    resource.close()
                except Exception:
                    pass


def _unique_pairs(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError("duplicate_json_key")
        result[key]=value
    return result


def _api_request(method,path,request=None):
    """Private wire implementation; same hard gate before any secret read."""
    _live_gate()
    if method=="POST":
        expected,payload=build_request(request)
        if path!=expected:
            raise InvalidRequest("invalid_api_route")
        body=json.dumps(payload,ensure_ascii=True,separators=(",",":")).encode("ascii")
        if len(body)>MAX_JSON:
            raise InvalidRequest("invalid_request_size")
    elif method in ("GET","DELETE") and type(path) is str and request is None:
        if method=="GET" and path=="/v1/organization":
            pass
        elif path.startswith("/v1/tasks/"):
            _id(path[len("/v1/tasks/"):])
        else:
            raise InvalidRequest("invalid_api_route")
        body=None
    else:
        raise InvalidRequest("invalid_api_route")
    headers={"Host":API_HOST,"X-Runway-Version":API_VERSION,
             "Authorization":"Bearer "+_read_secret(),"Content-Type":"application/json",
             "Accept":"application/json","Accept-Encoding":"identity","Connection":"close"}
    status,_,_,_,chunks=_exchange(API_HOST,method,path,headers,body,
                                   timeout=API_TIMEOUT,max_bytes=MAX_JSON,mime="application/json")
    if status!=200:
        return Reply(status)
    try:
        payload=json.loads(b"".join(chunks).decode("utf-8"),object_pairs_hook=_unique_pairs,
                           parse_constant=lambda _: (_ for _ in ()).throw(ValueError()))
        if type(payload) is not dict:
            raise ValueError("invalid_json")
    except (ValueError,UnicodeError,RecursionError):
        raise Conflict("invalid_api_json") from None
    return Reply(status,payload)


def _download(url):
    _live_gate()
    host=validate_url(url)
    p=urlsplit(url)
    target=p.path+("?" + p.query if p.query else "")
    headers={"Host":host,"Accept":"video/mp4","Accept-Encoding":"identity","Connection":"close"}
    status,addresses,peer,size,chunks=_exchange(host,"GET",target,headers,None,
                     timeout=DOWNLOAD_TIMEOUT,max_bytes=MAX_FILE,mime="video/mp4")
    if status!=200:
        raise Conflict("download_unavailable")
    return DownloadReply(status,addresses,peer,"video/mp4",size,chunks)


class DormantHttpsTransport:
    """Prepared wire transport, permanently locked until a separate reviewed change."""

    def request(self,method,path,request=None):
        _live_gate()
        return _api_request(method,path,request)

    def download(self,url):
        _live_gate()
        return _download(url)

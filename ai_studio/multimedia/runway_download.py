"""Strict offline download-policy prototype; no network or remote URLs exposed."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import subprocess
from urllib.parse import urlsplit
import uuid

from .contracts import Conflict, InvalidRequest
from .locking import operation_lock
from .media import _tool, _quota, MAX_FILE, TOKEN
from .runway import FixtureTransport, RATIOS

# Exact documented example host, NOT a production CDN allowlist.
ALLOWED_HOSTS = frozenset(("dnznrvs05pmza.cloudfront.net",))


def validate_url(url):
    if type(url) is not str or len(url)>4096 or not url.isascii() or any(ord(c)<=32 or ord(c)==127 for c in url):
        raise InvalidRequest("unsafe_output_url")
    if "\\" in url or "#" in url:
        raise InvalidRequest("unsafe_output_url")
    try:
        p = urlsplit(url)
        if (p.scheme!="https" or p.hostname not in ALLOWED_HOSTS or p.username is not None
                or p.password is not None or p.port not in (None,443)
                or p.netloc not in (p.hostname,p.hostname+":443") or not p.path.startswith("/")
                or not p.path.lower().endswith(".mp4")):
            raise InvalidRequest("unsafe_output_url")
    except ValueError:
        raise InvalidRequest("unsafe_output_url") from None
    return p.hostname


def public_ip(value):
    try:
        if type(value) is not str or "%" in value:
            return False
        a = ipaddress.ip_address(value)
        return (a.is_global and not a.is_multicast and not a.is_reserved and not a.is_loopback
                and not a.is_link_local and not a.is_unspecified
                and not (isinstance(a,ipaddress.IPv6Address) and
                         (a.ipv4_mapped is not None or a.sixtofour is not None or a.teredo is not None)))
    except ValueError:
        return False


def _validate_response(r):
    # Simulated resolver and connected peer. A future real transport MUST pin DNS
    # before connecting and verify TLS hostname + peer; this code opens no sockets.
    if (r.status != 200 or type(r.addresses) is not tuple or not 1<=len(r.addresses)<=16
            or not all(public_ip(a) for a in r.addresses) or r.peer not in r.addresses
            or not public_ip(r.peer)):
        raise InvalidRequest("unsafe_download_response")
    if (r.content_type != "video/mp4" or type(r.content_length) is not int
            or not 0<r.content_length<=MAX_FILE or type(r.chunks) is not tuple
            or not 1<=len(r.chunks)<=4096):
        raise InvalidRequest("invalid_media_response")


def _probe(path, request):
    p = subprocess.run([_tool("ffprobe"),"-v","error","-protocol_whitelist","file",
                        "-f","mov","-enable_drefs","0","-use_absolute_path","0",
                        "-show_entries","stream=codec_name,codec_type,width,height:format=duration",
                        "-of","json",str(path)],stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,
                       stderr=subprocess.DEVNULL,timeout=15,check=True)
    data = json.loads(p.stdout)
    streams = data["streams"]
    w,h = map(int,RATIOS[request.ratio].split(":"))
    duration = round(float(data["format"]["duration"])*1000)
    if (len(streams)!=1 or streams[0].get("codec_type")!="video"
            or streams[0].get("codec_name")!="h264"
            or (streams[0].get("width"),streams[0].get("height"))!=(w,h)
            or abs(duration-request.duration*1000)>150):
        raise InvalidRequest("invalid_media")
    return w,h,duration


def download_fixture(transport,url,request,storage_root,*,token=None):
    if type(transport) is not FixtureTransport:
        raise Conflict("live_download_disabled")
    validate_url(url)
    # storage_root is a caller-configured private local path, never from an HTTP request.
    root = Path(storage_root).absolute()
    if root.is_symlink():
        raise InvalidRequest("unsafe_storage")
    root.mkdir(parents=True,mode=0o700,exist_ok=True)
    with operation_lock(root.with_name(root.name+".runway.lock")):
        try:
            r = transport.download(url)
            _validate_response(r)
            _quota(root)
            token = uuid.uuid4().hex if token is None else token
            if type(token) is not str or not TOKEN.fullmatch(token):
                raise InvalidRequest("invalid_media_token")
            folder = root/token
            folder.mkdir(mode=0o700)
            partial = folder/"transfer.part"
            size = 0
            sha = hashlib.sha256()
            with partial.open("xb") as f:
                for chunk in r.chunks:
                    if type(chunk) is not bytes or not chunk or len(chunk)>65536:
                        raise InvalidRequest("invalid_media_chunk")
                    size += len(chunk)
                    if size>r.content_length or size>MAX_FILE:
                        raise InvalidRequest("download_size_mismatch")
                    f.write(chunk)
                    sha.update(chunk)
                f.flush()
                os.fsync(f.fileno())
            if size != r.content_length:
                raise InvalidRequest("download_size_mismatch")
            w,h,duration = _probe(partial,request)
            partial.rename(folder/"result.mp4")
            return {"token":token,"sha256":sha.hexdigest(),"size_bytes":size,
                    "width":w,"height":h,"duration_ms":duration,"simulated":True}
        except (InvalidRequest,Conflict):
            raise
        except Exception:
            # No URL, signed query, provider body or local path in error.
            raise Conflict("download_failed") from None

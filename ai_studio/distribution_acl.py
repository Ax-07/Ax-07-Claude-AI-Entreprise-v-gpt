"""Windows data-root security: native APIs, no shell or ACL rewriting of existing data."""
import ctypes as c
from ctypes import wintypes as w

adv = c.WinDLL("advapi32", use_last_error=True)
kernel = c.WinDLL("kernel32", use_last_error=True)
P = c.c_void_p
D = w.DWORD
B = w.BOOL


def api(dll, name, args, restype=B):
    f = getattr(dll, name)
    f.argtypes = args
    f.restype = restype
    return f


close = api(kernel, "CloseHandle", [w.HANDLE])
free = api(kernel, "LocalFree", [P], P)
process = api(kernel, "GetCurrentProcess", [], w.HANDLE)
open_token = api(adv, "OpenProcessToken", [w.HANDLE, D, c.POINTER(w.HANDLE)])
token_info = api(adv, "GetTokenInformation", [w.HANDLE, D, P, D, c.POINTER(D)])
sid_string = api(adv, "ConvertSidToStringSidW", [P, c.POINTER(P)])
sddl = api(adv, "ConvertStringSecurityDescriptorToSecurityDescriptorW",
           [w.LPCWSTR, D, c.POINTER(P), c.POINTER(D)])
get_security = api(adv, "GetNamedSecurityInfoW",
                   [w.LPWSTR, D, D, c.POINTER(P), c.POINTER(P),
                    c.POINTER(P), c.POINTER(P), c.POINTER(P)], D)
get_acl_info = api(adv, "GetAclInformation", [P, P, D, D])
get_ace = api(adv, "GetAce", [P, D, c.POINTER(P)])
get_control = api(adv, "GetSecurityDescriptorControl", [P, c.POINTER(w.WORD), c.POINTER(D)])
valid_sid = api(adv, "IsValidSid", [P])


class SecurityAttributes(c.Structure):
    _fields_ = [("length", D), ("descriptor", P), ("inherit", B)]


class AclSize(c.Structure):
    _fields_ = [("count", D), ("used", D), ("free", D)]


create_dir = api(kernel, "CreateDirectoryW", [w.LPCWSTR, c.POINTER(SecurityAttributes)])


def checked(ok):
    if not ok:
        raise c.WinError(c.get_last_error())


def sid_text(sid):
    checked(valid_sid(sid))
    out = P()
    checked(sid_string(sid, c.byref(out)))
    try:
        return c.wstring_at(out)
    finally:
        free(out)


def current_sid():
    token = w.HANDLE()
    checked(open_token(process(), 8, c.byref(token)))
    try:
        size = D()
        token_info(token, 1, None, 0, c.byref(size))
        if not size.value:
            raise c.WinError(c.get_last_error())
        buf = c.create_string_buffer(size.value)
        checked(token_info(token, 1, buf, size, c.byref(size)))
        return sid_text(c.cast(buf, c.POINTER(P))[0])
    finally:
        close(token)


def create_private_root(path):
    sid = current_sid()
    sd = P()
    # Protected inheritable DACL, user + system + administrators only.
    checked(sddl("D:P(A;OICI;FA;;;" + sid + ")(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)",
                 1, c.byref(sd), None))
    try:
        attrs = SecurityAttributes(c.sizeof(SecurityAttributes), sd, False)
        checked(create_dir(str(path), c.byref(attrs)))
    finally:
        free(sd)


def verify_private(path, sid, root=False):
    owner, dacl, sd = P(), P(), P()
    # SE_FILE_OBJECT=1, OWNER_SECURITY_INFORMATION|DACL_SECURITY_INFORMATION=5.
    result = get_security(str(path), 1, 5, c.byref(owner), None,
                          c.byref(dacl), None, c.byref(sd))
    if result:
        raise c.WinError(result)
    try:
        allowed = {sid, "S-1-5-18", "S-1-5-32-544"}
        if not owner or sid_text(owner) not in allowed or not dacl:
            raise ValueError("Untrusted owner or null DACL")
        control, rev = w.WORD(), D()
        checked(get_control(sd, c.byref(control), c.byref(rev)))
        if root and not control.value & 0x1000:
            raise ValueError("Root DACL is not protected")
        size = AclSize()
        checked(get_acl_info(dacl, c.byref(size), c.sizeof(size), 2))
        if size.count == 0:
            raise ValueError("Empty DACL")
        user_grant = False
        for i in range(size.count):
            ace = P()
            checked(get_ace(dacl, i, c.byref(ace)))
            header = c.string_at(ace, 8)
            # Only ordinary ALLOW ACEs; reject object/callback/deny/unknown types.
            if header[0] != 0 or int.from_bytes(header[2:4], "little") < 16:
                raise ValueError("Unsupported ACL entry")
            trustee = sid_text(ace.value + 8)
            if trustee not in allowed:
                raise ValueError("Non-private ACL")
            if trustee == sid and not header[1] & 8:
                user_grant = True
        if not user_grant:
            raise ValueError("Missing current user ACL")
    finally:
        free(sd)

"""Read and write generic Windows Credential Manager entries (no extra packages)."""
import ctypes
from ctypes import wintypes

CRED_TYPE_GENERIC = 1
CRED_PERSIST_LOCAL_MACHINE = 2
MAX_BLOB = 5 * 512          # Windows limit for a credential's secret


class CREDENTIAL(ctypes.Structure):
    _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD),
                ("TargetName", wintypes.LPWSTR), ("Comment", wintypes.LPWSTR),
                ("LastWritten", wintypes.FILETIME), ("CredentialBlobSize", wintypes.DWORD),
                ("CredentialBlob", ctypes.POINTER(ctypes.c_ubyte)), ("Persist", wintypes.DWORD),
                ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]


def _advapi():
    a = ctypes.WinDLL("advapi32", use_last_error=True)
    a.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                            ctypes.POINTER(ctypes.POINTER(CREDENTIAL))]
    a.CredReadW.restype = wintypes.BOOL
    a.CredWriteW.argtypes = [ctypes.POINTER(CREDENTIAL), wintypes.DWORD]
    a.CredWriteW.restype = wintypes.BOOL
    a.CredFree.argtypes = [ctypes.c_void_p]
    return a


def read(target):
    """Return {"user", "comment", "secret": bytes} or None if there is no such credential."""
    a = _advapi()
    p = ctypes.POINTER(CREDENTIAL)()
    if not a.CredReadW(target, CRED_TYPE_GENERIC, 0, ctypes.byref(p)):
        return None
    try:
        c = p.contents
        return {"user": c.UserName or "", "comment": c.Comment or "",
                "secret": bytes(c.CredentialBlob[:c.CredentialBlobSize])}
    finally:
        a.CredFree(p)


def write(target, user, secret: bytes, comment=""):
    if len(secret) > MAX_BLOB:
        raise ValueError(f"secret is {len(secret)} bytes; Windows allows {MAX_BLOB}")
    buf = (ctypes.c_ubyte * len(secret)).from_buffer_copy(secret)
    c = CREDENTIAL(Type=CRED_TYPE_GENERIC, TargetName=target, Comment=comment or None,
                   CredentialBlobSize=len(secret), CredentialBlob=ctypes.cast(buf, ctypes.POINTER(ctypes.c_ubyte)),
                   Persist=CRED_PERSIST_LOCAL_MACHINE, UserName=user)
    if not _advapi().CredWriteW(ctypes.byref(c), 0):
        raise OSError(ctypes.get_last_error(), "CredWriteW failed")

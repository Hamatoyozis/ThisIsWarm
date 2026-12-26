"""Who made a program file: its signature, checked by Windows, and the names inside it.

Two questions are answered separately. The signature is proof: Windows compares the file with what
the publisher signed. The company and the title are only text inside the file, which anyone can
write. Nothing is sent anywhere: no revocation list is fetched, so a certificate that was cancelled
is not noticed.
"""
from __future__ import annotations

import ctypes
import os
import re
import struct
from collections.abc import Iterator
from contextlib import contextmanager
from ctypes import wintypes as w

_trust = ctypes.WinDLL("wintrust", use_last_error=True)
_crypt = ctypes.WinDLL("crypt32", use_last_error=True)
_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_ver = ctypes.WinDLL("version", use_last_error=True)


_Handle = ctypes.c_void_p


_Handle = ctypes.c_void_p


class _Guid(ctypes.Structure):
    _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]


class _File(ctypes.Structure):  # WINTRUST_FILE_INFO
    _fields_ = [
        ("size", w.DWORD),
        ("path", w.LPCWSTR),
        ("handle", w.HANDLE),
        ("subject", ctypes.c_void_p),
    ]


class _Catalog(ctypes.Structure):  # WINTRUST_CATALOG_INFO
    _fields_ = [
        ("size", w.DWORD),
        ("version", w.DWORD),
        ("catalog", w.LPCWSTR),
        ("tag", w.LPCWSTR),
        ("member", w.LPCWSTR),
        ("handle", w.HANDLE),
        ("hash", ctypes.c_void_p),
        ("hash_size", w.DWORD),
        ("context", ctypes.c_void_p),
        ("admin", ctypes.c_void_p),
    ]


class _Question(ctypes.Structure):  # WINTRUST_DATA
    _fields_ = [
        ("size", w.DWORD),
        ("policy", ctypes.c_void_p),
        ("sip", ctypes.c_void_p),
        ("ui", w.DWORD),
        ("revocation", w.DWORD),
        ("choice", w.DWORD),
        ("info", ctypes.c_void_p),
        ("action", w.DWORD),
        ("state", w.HANDLE),
        ("url", w.LPCWSTR),
        ("flags", w.DWORD),
        ("context", w.DWORD),
        ("settings", ctypes.c_void_p),
    ]


class _CatalogInfo(ctypes.Structure):  # CATALOG_INFO
    _fields_ = [("size", w.DWORD), ("path", w.WCHAR * 260)]


class _Certificate(ctypes.Structure):  # the start of CRYPT_PROVIDER_CERT
    _fields_ = [("size", w.DWORD), ("context", ctypes.c_void_p)]


def _declare(function, result, *arguments) -> None:
    function.restype = result
    function.argtypes = arguments


_declare(_trust.WinVerifyTrust, w.LONG, w.HWND, w.LPVOID, w.LPVOID)
_declare(_trust.WTHelperProvDataFromStateData, _Handle, w.HANDLE)
_declare(_trust.WTHelperGetProvSignerFromChain, _Handle, _Handle, w.DWORD, w.BOOL, w.DWORD)
_declare(_trust.WTHelperGetProvCertFromChain, ctypes.POINTER(_Certificate), _Handle, w.DWORD)
_declare(
    _trust.CryptCATAdminAcquireContext2, w.BOOL, w.LPVOID, w.LPVOID, w.LPCWSTR, w.LPVOID, w.DWORD
)
_declare(_trust.CryptCATAdminReleaseContext, w.BOOL, _Handle, w.DWORD)
_declare(
    _trust.CryptCATAdminCalcHashFromFileHandle2,
    w.BOOL,
    *(_Handle, w.HANDLE, ctypes.POINTER(w.DWORD), w.LPVOID, w.DWORD),
)
_declare(
    _trust.CryptCATAdminEnumCatalogFromHash,
    _Handle,
    *(_Handle, w.LPVOID, w.DWORD, w.DWORD, w.LPVOID),
)
_declare(_trust.CryptCATCatalogInfoFromContext, w.BOOL, _Handle, w.LPVOID, w.DWORD)
_declare(_trust.CryptCATAdminReleaseCatalogContext, w.BOOL, _Handle, _Handle, w.DWORD)
_declare(
    _crypt.CertGetNameStringW,
    w.DWORD,
    *(_Handle, w.DWORD, w.DWORD, w.LPVOID, w.LPWSTR, w.DWORD),
)
_declare(
    _k32.CreateFileW,
    w.HANDLE,
    *(w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE),
)
_declare(_k32.CloseHandle, w.BOOL, w.HANDLE)
_declare(_ver.GetFileVersionInfoSizeW, w.DWORD, w.LPCWSTR, w.LPVOID)
_declare(_ver.GetFileVersionInfoW, w.BOOL, w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID)
_declare(_ver.VerQueryValueW, w.BOOL, w.LPVOID, w.LPCWSTR, ctypes.POINTER(w.LPVOID), w.PUINT)

_INVALID = w.HANDLE(-1).value
_GENERIC_READ = 0x80000000
_SHARE_ALL = 7  # other programs may read, write and delete the file meanwhile
_OPEN_EXISTING = 3

#: WINTRUST_ACTION_GENERIC_VERIFY_V2: the check that Windows itself makes before it runs a file
_USUAL_CHECK = _Guid(
    *(0x00AAC56B, 0xCD44, 0x11D0),
    (ctypes.c_ubyte * 8).from_buffer_copy(bytes.fromhex("8cc200c04fc295ee")),
)
_NO_WINDOWS = 2
_IN_THE_FILE, _IN_A_CATALOG = 1, 2
_VERIFY, _CLOSE = 1, 2
#: only what is on this PC, and no check for cancelled certificates: nothing goes to the network
_NO_NETWORK = 0x1000 | 0x10
_SIMPLE_NAME = 4  # the name of a certificate as a person reads it
_NO_SIGNATURE = 0x800B0100
#: answers that mean "there is no signature inside this file"
_NONE = {_NO_SIGNATURE, 0x800B0003, 0x800B0001}

LONGEST_NAME = 120  # characters of a title, a company or a product


# -- the signature ---------------------------------------------------------------


def _signer(state: int) -> str | None:
    """The name on the certificate that signed, from what Windows found while it checked."""
    chain = _trust.WTHelperProvDataFromStateData(state)
    first = _trust.WTHelperGetProvSignerFromChain(chain, 0, False, 0) if chain else None
    certificate = _trust.WTHelperGetProvCertFromChain(first, 0) if first else None
    if not certificate or not certificate.contents.context:
        return None
    name = ctypes.create_unicode_buffer(256)
    length = _crypt.CertGetNameStringW(
        certificate.contents.context, _SIMPLE_NAME, 0, None, name, len(name)
    )
    return name.value if length > 1 else None  # the length counts the end sign


def _ask(choice: int, info: ctypes.Structure) -> tuple[int, str | None]:
    """Windows' verdict on one signature, and the name on the certificate that signed it."""
    question = _Question(ctypes.sizeof(_Question))
    question.ui = _NO_WINDOWS
    question.flags = _NO_NETWORK
    question.choice = choice
    question.info = ctypes.addressof(info)
    question.action = _VERIFY
    code = _trust.WinVerifyTrust(None, ctypes.byref(_USUAL_CHECK), ctypes.byref(question))
    signer = _signer(question.state) if question.state else None
    question.action = _CLOSE
    _trust.WinVerifyTrust(None, ctypes.byref(_USUAL_CHECK), ctypes.byref(question))
    return code & 0xFFFFFFFF, signer


@contextmanager
def _opened(path: str) -> Iterator[int | None]:
    """The handle of the file, or None when this user may not read it."""
    handle = _k32.CreateFileW(path, _GENERIC_READ, _SHARE_ALL, None, _OPEN_EXISTING, 0, None)
    if handle == _INVALID:
        yield None
        return
    try:
        yield handle
    finally:
        _k32.CloseHandle(handle)


@contextmanager
def _catalogs(algorithm: str) -> Iterator[ctypes.c_void_p | None]:
    """The signed catalogs of this Windows, for one way to calculate a file's hash."""
    admin = ctypes.c_void_p()
    if not _trust.CryptCATAdminAcquireContext2(ctypes.byref(admin), None, algorithm, None, 0):
        yield None
        return
    try:
        yield admin
    finally:
        _trust.CryptCATAdminReleaseContext(admin, 0)


def _ask_catalog(admin: ctypes.c_void_p, path: str, handle: int) -> tuple[int, str | None] | None:
    digest = (ctypes.c_ubyte * 64)()
    size = w.DWORD(len(digest))
    _k32.SetFilePointer(w.HANDLE(handle), 0, None, 0)
    if not _trust.CryptCATAdminCalcHashFromFileHandle2(
        admin, handle, ctypes.byref(size), digest, 0
    ):
        return None
    found = _trust.CryptCATAdminEnumCatalogFromHash(admin, digest, size.value, 0, None)
    if not found:
        return None
    try:
        info = _CatalogInfo(ctypes.sizeof(_CatalogInfo))
        if not _trust.CryptCATCatalogInfoFromContext(found, ctypes.byref(info), 0):
            return None
        catalog = _Catalog(ctypes.sizeof(_Catalog))
        catalog.catalog = info.path
        catalog.tag = bytes(digest[: size.value]).hex().upper()
        catalog.member = path
        catalog.handle = handle
        catalog.hash = ctypes.addressof(digest)
        catalog.hash_size = size.value
        catalog.admin = admin
        return _ask(_IN_A_CATALOG, catalog)
    finally:
        _trust.CryptCATAdminReleaseCatalogContext(admin, found, 0)


def _from_catalog(path: str) -> tuple[int, str | None] | None:
    """Most of Windows' own files carry no signature. They are listed in a signed catalog."""
    with _opened(path) as handle:
        if handle is None:
            return None
        for algorithm in ("SHA256", "SHA1"):
            with _catalogs(algorithm) as admin:
                answer = _ask_catalog(admin, path, handle) if admin else None
            if answer:
                return answer
    return None


def signature(path: str) -> tuple[str, str | None]:
    """('valid' | 'none' | 'invalid' | 'unreadable', signer).

    'invalid': there is a signature and Windows does not accept it.
    """
    with _opened(path) as handle:
        if handle is None:
            return "unreadable", None
    code, signer = _ask(_IN_THE_FILE, _File(ctypes.sizeof(_File), path))
    if code in _NONE:
        code, signer = _from_catalog(path) or (_NO_SIGNATURE, None)
    if code == 0:
        return "valid", signer
    return "none" if code in _NONE else "invalid", signer


# -- the names inside the file ---------------------------------------------------


def _value(info: ctypes.Array, key: str) -> tuple[int | None, int]:
    """(address, length) of one value among the names in a file."""
    address = ctypes.c_void_p()
    length = w.UINT()
    found = _ver.VerQueryValueW(info, key, ctypes.byref(address), ctypes.byref(length))
    return (address.value, length.value) if found else (None, 0)


def _languages(info: ctypes.Array) -> list[str]:
    """The languages that the names are in, as the file writes them: "040904b0"."""
    address, length = _value(info, r"\VarFileInfo\Translation")
    if not address:
        return []
    numbers = struct.iter_unpack("<HH", ctypes.string_at(address, length // 4 * 4))
    return [f"{language:04x}{letters:04x}" for language, letters in numbers]


def names(path: str) -> dict[str, str]:
    """title, company and product as the file itself states them."""
    size = _ver.GetFileVersionInfoSizeW(path, None)
    info = ctypes.create_string_buffer(size)
    if not size or not _ver.GetFileVersionInfoW(path, 0, size, info):
        return {}
    # Some files do not say their language. Most of these are in American English.
    languages = [*_languages(info), "040904b0", "040904e4"]
    out = {}
    for ours, theirs in (
        ("title", "FileDescription"),
        ("company", "CompanyName"),
        ("product", "ProductName"),
    ):
        for language in languages:
            address, length = _value(info, rf"\StringFileInfo\{language}\{theirs}")
            text = ctypes.wstring_at(address).strip() if address and length else ""
            if text:
                out[ours] = text[:LONGEST_NAME]
                break
    return out


# -- all of it -------------------------------------------------------------------


def package_signer(path: str) -> str | None:
    """Who signed the app package that a file belongs to.

    Windows checks it when it installs the app, and only Windows may write in the folder
    WindowsApps.
    """
    folder = re.match(r"(?i)([a-z]:\\program files\\windowsapps\\[^\\]+)\\", path)
    if not folder or not os.path.isfile(folder[1] + "\\AppxSignature.p7x"):
        return None
    try:
        with open(folder[1] + "\\AppxManifest.xml", encoding="utf-8-sig") as file:
            manifest = file.read()
    except (OSError, UnicodeDecodeError):
        return None
    who = re.search(r'<Identity\b[^>]*\bPublisher="(?:[^"]*,\s*)?CN=([^",]+)', manifest)
    return who[1].strip() if who else None


def describe(path: str) -> dict:
    """Everything about one file. exists=False when it is gone."""
    try:
        stat = os.stat(path)
    except OSError:
        return {"exists": False}
    status, signer = signature(path)
    from_package = {}
    if status == "none" and "\\windowsapps\\" in path.lower():
        signer = package_signer(path)
        status = "valid" if signer else "none"
        from_package = {"by_package": bool(signer)}
    return {
        "exists": True,
        "size": stat.st_size,
        "mtime": int(stat.st_mtime),
        "signature": status,
        "signer": signer,
        **from_package,
        **names(path),
    }


def is_microsoft(signer: str | None) -> bool:
    """Signed by Microsoft as its own.

    The hardware certificate only says that Microsoft tested another company's driver.
    """
    if not signer:
        return False
    return signer.startswith("Microsoft") and "Hardware Compatibility" not in signer

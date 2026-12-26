"""Read-only access to the Windows event log (wevtapi), without starting another program."""
from __future__ import annotations

import ctypes
import xml.etree.ElementTree as ET
from ctypes import wintypes as w
from datetime import datetime, timezone

LOGS = {
    "system": "System",
    "application": "Application",
    "defender": "Microsoft-Windows-Windows Defender/Operational",
}
#: from winevt.h and winerror.h
_CHANNEL_PATH, _REVERSE_DIRECTION = 0x1, 0x200
_RENDER_EVENT_XML = 1
_FORMAT_MESSAGE_EVENT = 1
_ERROR_SUCCESS, _ERROR_NO_MORE_ITEMS = 0, 259

_BATCH = 64  # events that are fetched together
_WAIT_MS = 5000
_XML_BYTES = 65536  # an event that is longer is left out
_MESSAGE_CHARACTERS = 4096
_SCHEMA = "{http://schemas.microsoft.com/win/2004/08/events/event}"

_api = ctypes.WinDLL("wevtapi", use_last_error=True)
_DWORD_P = ctypes.POINTER(w.DWORD)
_api.EvtQuery.restype = w.HANDLE
_api.EvtQuery.argtypes = [w.HANDLE, w.LPCWSTR, w.LPCWSTR, w.DWORD]
_api.EvtNext.argtypes = [w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE), w.DWORD, w.DWORD, _DWORD_P]
_api.EvtRender.argtypes = [
    *(w.HANDLE, w.HANDLE, w.DWORD, w.DWORD),
    *(ctypes.c_void_p, _DWORD_P, _DWORD_P),
]
_api.EvtOpenPublisherMetadata.restype = w.HANDLE
_api.EvtOpenPublisherMetadata.argtypes = [w.HANDLE, w.LPCWSTR, w.LPCWSTR, w.DWORD, w.DWORD]
_api.EvtFormatMessage.argtypes = [
    *(w.HANDLE, w.HANDLE, w.DWORD, w.DWORD, ctypes.c_void_p),
    *(w.DWORD, w.DWORD, ctypes.c_void_p, _DWORD_P),
]
_api.EvtClose.argtypes = [w.HANDLE]


def utc(ms: int) -> str:
    """A time as a query needs it."""
    moment = datetime.fromtimestamp(ms // 1000, timezone.utc)
    return f"{moment:%Y-%m-%dT%H:%M:%S}.{ms % 1000:03d}Z"


def between(start: int, end: int) -> str:
    """The condition of a query for a period, without the end itself."""
    return f"TimeCreated[@SystemTime>='{utc(start)}' and @SystemTime<'{utc(end)}']"


def _parse(xml: str) -> dict:
    event = ET.fromstring(xml)
    system = event.find(f"{_SCHEMA}System")
    created = system.find(f"{_SCHEMA}TimeCreated").get("SystemTime").rstrip("Z")
    # Windows writes seven digits after the point, and Python reads six
    moment = datetime.fromisoformat(created[:26]).replace(tzinfo=timezone.utc)
    level = system.find(f"{_SCHEMA}Level")
    body = event.find(f"{_SCHEMA}EventData")
    return {
        "ts": int(moment.timestamp() * 1000),
        "provider": system.find(f"{_SCHEMA}Provider").get("Name"),
        "id": int(system.find(f"{_SCHEMA}EventID").text),
        "level": int(level.text) if level is not None else 0,
        "record": int(system.find(f"{_SCHEMA}EventRecordID").text),
        "data": {
            part.get("Name") or str(i): part.text or ""
            for i, part in enumerate(body if body is not None else ())
        },
    }


class _Messages:
    """The text of an event, which its provider keeps in a file of its own."""

    def __init__(self) -> None:
        self._providers: dict[str, int | None] = {}

    def of(self, event: int, provider: str) -> str | None:
        if provider not in self._providers:
            self._providers[provider] = _api.EvtOpenPublisherMetadata(None, provider, None, 0, 0)
        about = self._providers[provider]
        if not about:
            return None
        text = ctypes.create_unicode_buffer(_MESSAGE_CHARACTERS)
        used = w.DWORD()
        written = _api.EvtFormatMessage(
            *(about, event, 0, 0, None),
            *(_FORMAT_MESSAGE_EVENT, _MESSAGE_CHARACTERS, text, ctypes.byref(used)),
        )
        return " ".join(text.value.split()) or None if written else None

    def close(self) -> None:
        for about in filter(None, self._providers.values()):
            _api.EvtClose(about)


def _fetch(found: int, count: int) -> list[int]:
    """The next events of a query, or nothing when there are no more. Each has to be closed."""
    batch = (w.HANDLE * count)()
    got = w.DWORD()
    if _api.EvtNext(found, count, batch, _WAIT_MS, 0, ctypes.byref(got)):
        return batch[: got.value]
    error = ctypes.get_last_error()
    if error in (_ERROR_NO_MORE_ITEMS, _ERROR_SUCCESS):
        return []
    raise ctypes.WinError(error)


def _read(event: int, xml: ctypes.Array) -> dict | None:
    """An event as its provider wrote it, or None when it is too long or not valid XML.

    xml: a place for the text, which is used again for every event.
    """
    used, properties = w.DWORD(), w.DWORD()
    sizes = ctypes.byref(used), ctypes.byref(properties)
    if not _api.EvtRender(None, event, _RENDER_EVENT_XML, _XML_BYTES, xml, *sizes):
        return None
    try:
        return _parse(xml.value)
    except (ET.ParseError, AttributeError, ValueError, TypeError):
        return None


def query(
    log: str,
    xpath: str = "*",
    limit: int = 100_000,
    newest_first: bool = False,
    messages: bool = False,
) -> list[dict]:
    """Events of one log. One that cannot be read is left out, and does not count.

    Raises OSError when Windows refuses (the Security log needs an administrator).
    """
    flags = _CHANNEL_PATH | (_REVERSE_DIRECTION if newest_first else 0)
    found = _api.EvtQuery(None, log, xpath, flags)
    if not found:
        raise ctypes.WinError(ctypes.get_last_error())
    out: list[dict] = []
    texts = _Messages()
    xml = ctypes.create_unicode_buffer(_XML_BYTES // 2)
    try:
        while len(out) < limit and (batch := _fetch(found, min(_BATCH, limit - len(out)))):
            for event in batch:
                about = _read(event, xml)
                if about and messages:
                    about["message"] = texts.of(event, about["provider"])
                if about:
                    out.append(about)
                _api.EvtClose(event)
    finally:
        texts.close()
        _api.EvtClose(found)
    return out

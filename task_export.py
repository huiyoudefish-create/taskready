"""Windows-only, single-use export of an already retained v1 or v2 declaration."""
import contextlib
import ctypes as ct
from ctypes import wintypes as wt
import json
import os
from pathlib import Path
import re
from typing import NamedTuple


class Incomplete(Exception):
    """Exclusive creation succeeded but completion cannot be established."""


class Preview(NamedTuple):
    path: Path
    parents: tuple
    data: bytes


def require(condition):
    if not condition:
        raise ValueError("unsafe declaration export")


kernel = ct.WinDLL("kernel32", use_last_error=True)


def api(name, result, *params):
    func = getattr(kernel, name)
    func.argtypes, func.restype = params, result
    return func


H, D, P = wt.HANDLE, wt.DWORD, wt.LPVOID
_create = api("CreateFileW", H, wt.LPCWSTR, D, D, P, D, D, H)
_close = api("CloseHandle", wt.BOOL, H)
_final = api("GetFinalPathNameByHandleW", D, H, wt.LPWSTR, D, D)
_info = api("GetFileInformationByHandleEx", wt.BOOL, H, D, P, D)
_type = api("GetFileType", D, H)
_flush = api("FlushFileBuffers", wt.BOOL, H)
_write = api("WriteFile", wt.BOOL, H, P, D, ct.POINTER(D), P)
_read = api("ReadFile", wt.BOOL, H, P, D, ct.POINTER(D), P)
_seek = api("SetFilePointerEx", wt.BOOL, H, ct.c_longlong, P, D)
_volume = api("GetVolumeInformationW", wt.BOOL, wt.LPCWSTR, wt.LPWSTR, D, P, P, P, wt.LPWSTR, D)

OPEN_REPARSE = 0x00200000
BACKUP_SEMANTICS = 0x02000000
CREATE_NEW = 1
OPEN_EXISTING = 3
INVALID = ct.c_void_p(-1).value


class Standard(ct.Structure):
    _fields_ = [("allocation", ct.c_longlong), ("size", ct.c_longlong), ("links", D),
                ("deleting", ct.c_ubyte), ("directory", ct.c_ubyte)]


def close(handle):
    require(_close(handle))


def details(handle, kind, record):
    require(_info(handle, kind, ct.byref(record), ct.sizeof(record)))
    return record


def identity(handle, path, directory, size=0):
    require(_type(handle) == 1)  # FILE_TYPE_DISK
    attributes = details(handle, 9, (D * 2)())  # FileAttributeTagInfo
    require(not attributes[0] & 0x400)
    standard = details(handle, 1, Standard())
    require(not standard.deleting and bool(standard.directory) == directory)
    if not directory:
        require(standard.links == 1 and standard.size == size)
    buf = ct.create_unicode_buffer(1024)
    require(0 < _final(handle, buf, len(buf), 0) < len(buf))
    require(os.path.normcase(buf.value) == os.path.normcase("\\\\?\\" + str(path)))
    # Reject substituted roots, redirectors and mount aliases.
    require(0 < _final(handle, buf, len(buf), 2) < len(buf))
    match = re.fullmatch(r"\\Device\\HarddiskVolume[0-9]+(\\.*)", buf.value)
    require(match and os.path.normcase(match[1]) == os.path.normcase(str(path)[2:]))
    info = details(handle, 18, (ct.c_ulonglong * 3)())  # FileIdInfo
    require(info[0] and info[1] and not info[2])
    return info[0], info[1]


def target(folder, filename, rules):
    require(os.name == "nt" and type(folder) is str and type(filename) is str)
    require(0 < len(folder) + len(filename) + 1 <= 512)
    folder = folder.replace("\\", "/")
    require(re.fullmatch(r"[A-Za-z]:/.*", folder))
    if len(folder) > 3:
        for part in folder[3:].split("/"):
            rules.component(part)
    rules.component(filename)
    require("/" not in filename and "\\" not in filename and filename == filename.strip())
    require(Path(filename).suffix.lower() == ".json")
    for part in [*folder[3:].split("/"), filename]:
        require(part.partition(".")[0].rstrip().upper() not in {"CONIN$", "CONOUT$", "CLOCK$"})
    base = rules.local(folder)
    fs = ct.create_unicode_buffer(32)
    require(_volume(base.anchor, None, 0, None, None, None, fs, len(fs)) and fs.value == "NTFS")
    return base / filename


def verify_parents(locks):
    for path, handle, expected in locks:
        require(identity(handle, path, True) == expected)
        info = path.lstat()
        require((info.st_dev, info.st_ino) == expected)


@contextlib.contextmanager
def locked(path, rules):
    with contextlib.ExitStack() as stack:
        locks = []
        for parent in reversed(path.parents):
            # FILE_READ_ATTRIBUTES, share read/write, never share DELETE.
            handle = _create(str(parent), 0x80, 3, None, OPEN_EXISTING,
                             BACKUP_SEMANTICS | OPEN_REPARSE, None)
            if handle in (None, INVALID):
                raise OSError("directory unavailable")
            stack.callback(close, handle)
            key = identity(handle, parent, True)
            info = rules.inspect(parent, True)
            require(key == (info.st_dev, info.st_ino))
            locks.append((parent, handle, key))
        try:
            path.lstat()
        except FileNotFoundError:
            pass
        else:
            raise FileExistsError("target already exists")
        yield locks


def canonical(declaration, engine):
    doc = engine.declared.document(declaration, engine.schema)
    raw = engine.declared.encode(doc)
    require(len(raw) <= 8192 and engine.schema.parse(raw) == declaration)
    return raw


def canonical_v2(card, schema):
    """Encode only the v2 grammar, preserving check order and absent endpoints."""
    require(type(card) is schema.Card and type(card.name) is str and len(card.name) <= 32)
    require(type(card.checks) is tuple and 1 <= len(card.checks) <= schema.MAX_CHECKS)
    checks = []
    for item in card.checks:
        require(type(item) is schema.Check and type(item.id) is str)
        params = {}
        if item.id == schema.ENTRY:
            require(type(item.target) is str and item.target in schema.FILES and item.bounds is None)
            params["entryId"] = item.target
        else:
            if item.id == schema.PACKAGE:
                require(type(item.target) is str and item.target in schema.ENTRIES)
                params["packageId"] = item.target
            else:
                require(item.id == schema.PYTHON and item.target is None)
            require(type(item.bounds) is schema.Bounds)
            for key, end in zip(("minimum", "before"), item.bounds, strict=True):
                if end is not None:
                    require(type(end) is tuple and len(end) == 3)
                    require(all(type(n) is int and 0 <= n <= 9999 for n in end))
                    params[key] = ".".join(map(str, end))
        checks.append({"id": item.id, "params": params})
    doc = {"schemaVersion": 2, "name": card.name, "checks": checks}
    raw = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf8")
    require(0 < len(raw) <= 8192 and schema.parse(raw) == card)
    return raw


def prepare(folder, filename, declaration, engine, *, v2=None):
    raw = canonical(declaration, engine) if v2 is None else canonical_v2(declaration, v2)
    path = target(folder, filename, engine.rules)
    with locked(path, engine.rules) as locks:
        return Preview(path, tuple(item[2] for item in locks), raw)


def write_once(handle, raw):
    count = D()
    require(_write(handle, raw, len(raw), ct.byref(count), None) and count.value == len(raw))
    require(_flush(handle) and _seek(handle, 0, None, 0))
    buf = ct.create_string_buffer(len(raw) + 1)
    require(_read(handle, buf, len(buf), ct.byref(count), None))
    require(count.value == len(raw) and buf.raw[:count.value] == raw)


def save(snapshot, declaration, engine, *, v2=None):
    require(type(snapshot) is Preview)
    raw = canonical(declaration, engine) if v2 is None else canonical_v2(declaration, v2)
    require(raw == snapshot.data)
    path = target(str(snapshot.path.parent), snapshot.path.name, engine.rules)
    require(str(path) == str(snapshot.path))
    created = False
    try:
        with locked(path, engine.rules) as locks:
            require(snapshot.parents == tuple(item[2] for item in locks))
            verify_parents(locks)
            # GENERIC_READ | GENERIC_WRITE, no sharing, CREATE_NEW only.
            handle = _create(str(path), 0xC0000000, 0, None, CREATE_NEW, OPEN_REPARSE, None)
            if handle in (None, INVALID):
                raise OSError("exclusive creation failed")
            created = True
            try:
                key = identity(handle, path, False)
                verify_parents(locks)
                write_once(handle, raw)
                require(identity(handle, path, False, len(raw)) == key)
            finally:
                close(handle)
            verify_parents(locks)
            final = engine.rules.inspect(path)
            require((final.st_dev, final.st_ino, final.st_size) == (*key, len(raw)))
    except Exception as error:
        if created:
            # Never reopen for writing, retry, rename, truncate or delete by path.
            raise Incomplete from error
        raise

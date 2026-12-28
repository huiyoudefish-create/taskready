"""Local v1 declaration data only. No profile conversion, discovery or probes."""
import ctypes
from ctypes import wintypes
import json
import msvcrt
import os
import re
import stat
from typing import NamedTuple

LIMIT = 8192
TOKEN = re.compile(
    r'"(?:[^"\\\x00-\x1f]|\\["\\/bfnrt]|\\u[0-9A-Fa-f]{4})*"'
    r'|[{}\[\],:]|[0-9]{1,2}|[ \t\r\n]+'
)
WORDS = frozenset("python web api flask pytest test tests desktop app android appium "
                  "client windows tk pyinstaller build demo qa dev".split())
VERSION = "python.version"
ENTRY = "entry.present"
PACKAGE = "distribution.metadata"
FIELDS = {VERSION: "minimum", ENTRY: "entryId", PACKAGE: "packageId"}
# v1 deliberately admits only reviewed combinations, even for display.
ENTRIES = {"flask": ("app",), "pytest": ("app",), "pyinstaller": ("main", "desktop"),
           "appium-client": ()}
EXTRA_PACKAGES = ("fastapi", "requests", "selenium", "openai", "sqlalchemy", "pandas")
ENTRIES.update(dict.fromkeys(EXTRA_PACKAGES, ("app", "main", "desktop")))


class Declaration(NamedTuple):
    name: str
    checks: tuple[tuple[str, str | tuple[int, int]], ...]


def require(ok):
    if not ok:
        raise ValueError("invalid declaration")


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def lex(text):
    pos = count = depth = 0
    while pos < len(text):
        match = TOKEN.match(text, pos)
        require(match)
        pos = match.end()
        token = match[0]
        if token.isspace():
            continue
        count += 1
        if token in ("{", "["):
            depth += 1
        elif token in ("}", "]"):
            depth -= 1
        require(0 <= depth <= 5 and count <= 256)


def parse(raw):
    require(type(raw) is bytes and 0 < len(raw) <= LIMIT)
    text = raw.decode("utf-8")
    lex(text)  # No BOM, literals, floats, exponents, signed or non-finite numbers.
    obj = json.loads(text, object_pairs_hook=unique)
    require(type(obj) is dict and obj.keys() == {"schemaVersion", "name", "checks"})
    require(type(obj["schemaVersion"]) is int and obj["schemaVersion"] == 1)
    name = obj["name"]
    require(type(name) is str and re.fullmatch(r"[A-Za-z0-9一-鿿 ]{1,32}", name))
    require(name == name.strip() and "  " not in name)
    require(all(word.lower() in WORDS for word in re.findall("[A-Za-z]+", name)))
    checks = obj["checks"]
    require(type(checks) is list and 1 <= len(checks) <= 8)
    values = {}
    for item in checks:
        require(type(item) is dict and item.keys() == {"id", "params"})
        key, params = item["id"], item["params"]
        require(type(key) is str and key in FIELDS and key not in values)
        require(type(params) is dict and params.keys() == {FIELDS[key]})
        value = params[FIELDS[key]]
        if key == VERSION:
            require(type(value) is list and all(type(v) is int for v in value))
            value = tuple(value)
            require(value in ((3, 11), (3, 12), (3, 13), (3, 14)))
        elif key == ENTRY:
            require(type(value) is str and value in ("app", "main", "desktop"))
        else:
            require(type(value) is str and value in ENTRIES)
        values[key] = value
    if PACKAGE in values:
        require(VERSION in values)
        require(ENTRY not in values or values[ENTRY] in ENTRIES[values[PACKAGE]])
    return Declaration(name, tuple(values.items()))


def open_read(path):
    # GENERIC_READ, FILE_SHARE_READ only, OPEN_EXISTING, OPEN_REPARSE_POINT.
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                       wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    create.restype = wintypes.HANDLE
    handle = create(str(path), 0x80000000, 1, None, 3, 0x00200000, None)
    if handle == ctypes.c_void_p(-1).value:
        raise OSError("cannot open declaration")
    try:
        fd = msvcrt.open_osfhandle(handle, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
    except BaseException:
        kernel.CloseHandle(wintypes.HANDLE(handle))
        raise
    return os.fdopen(fd, "rb", buffering=0)


def read_bytes(filename, rules):
    require(os.name == "nt" and type(filename) is str and len(filename) <= 512)
    normal = filename.replace("\\", "/")
    require(re.fullmatch(r"[A-Za-z]:/.+", normal) and normal.lower().endswith(".json"))
    for part in normal[3:].split("/"):
        rules.component(part)
    path = rules.local(normal)
    require(path.suffix.lower() == ".json")
    before = rules.inspect(path)
    require(before.st_ino and 0 < before.st_size <= LIMIT)

    def same(info):
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1)
        require(os.path.samestat(before, info) and info.st_size == before.st_size
                and info.st_mtime_ns == before.st_mtime_ns)

    with open_read(path) as stream:
        same(os.fstat(stream.fileno()))
        same(rules.inspect(path))
        raw = stream.read(LIMIT + 1)
        require(len(raw) == before.st_size)
        same(os.fstat(stream.fileno()))
        same(rules.inspect(path))
    return raw


def read(filename, rules):
    return parse(read_bytes(filename, rules))

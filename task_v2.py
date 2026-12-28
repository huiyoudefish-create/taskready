"""Pure v2 declaration validation. No file reader, environment selection or execution."""
import json
import re
from typing import NamedTuple

LIMIT = 8192
MAX_TOKENS = 384
MAX_CHECKS = 8
MAX_PACKAGES = 6
MAX_BOUNDS = 14
PYTHON = "python.version"
ENTRY = "entry.present"
PACKAGE = "distribution.metadata"

# Keep this closed grammar independent of executable v1. Parity is tested.
WORDS = frozenset("python web api flask pytest test tests desktop app android appium "
                  "client windows tk pyinstaller build demo qa dev".split())
FILES = ("app", "main", "desktop")
ENTRIES = {"flask": ("app",), "pytest": ("app",), "pyinstaller": ("main", "desktop"),
           "appium-client": (), "fastapi": FILES, "requests": FILES, "selenium": FILES,
           "openai": FILES, "sqlalchemy": FILES, "pandas": FILES}
TOKEN = re.compile(
    r'"(?:[^"\\\x00-\x1f]|\\["\\/bfnrt]|\\u[0-9A-Fa-f]{4})*"'
    r'|[{}\[\],:]|2|[ \t\r\n]+'
)
NUMBER = r"(?:0|[1-9][0-9]{0,3})"
STABLE = re.compile(rf"{NUMBER}\.{NUMBER}\.{NUMBER}")
Version = tuple[int, int, int]


class Bounds(NamedTuple):
    minimum: Version | None
    before: Version | None


class Check(NamedTuple):
    id: str
    target: str | None
    bounds: Bounds | None


class Card(NamedTuple):
    name: str
    checks: tuple[Check, ...]


def _require(ok):
    if not ok:
        raise ValueError


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs))
    return result


def _lex(text):
    pos = depth = count = 0
    while pos < len(text):
        match = TOKEN.match(text, pos)
        _require(match)
        pos = match.end()
        token = match[0]
        if token.isspace():
            continue
        count += 1
        if token in ("{", "["):
            depth += 1
        elif token in ("}", "]"):
            depth -= 1
        _require(0 <= depth <= 5 and count <= MAX_TOKENS)
    _require(depth == 0)


def _version(value):
    _require(type(value) is str and STABLE.fullmatch(value))
    return tuple(map(int, value.split(".")))


def _bounds(params, python):
    keys = params.keys() - (set() if python else {"packageId"})
    _require(keys and keys <= {"minimum", "before"})
    low = _version(params["minimum"]) if "minimum" in keys else None
    high = _version(params["before"]) if "before" in keys else None
    if python:
        _require(low is not None and (3, 11, 0) <= low < (3, 15, 0))
        _require(high is None or high <= (3, 15, 0))
    _require(high is None or (low or (0, 0, 0)) < high)
    return Bounds(low, high)


def _parse(raw):
    _require(type(raw) is bytes and 0 < len(raw) <= LIMIT)
    text = raw.decode("utf-8")
    _lex(text)
    obj = json.loads(text, object_pairs_hook=_unique)
    _require(type(obj) is dict and obj.keys() == {"schemaVersion", "name", "checks"})
    _require(type(obj["schemaVersion"]) is int and obj["schemaVersion"] == 2)
    name = obj["name"]
    _require(type(name) is str and re.fullmatch(r"[A-Za-z0-9一-鿿 ]{1,32}", name))
    _require(name == name.strip() and "  " not in name)
    _require(all(word.lower() in WORDS for word in re.findall("[A-Za-z]+", name)))
    checks = obj["checks"]
    _require(type(checks) is list and 1 <= len(checks) <= MAX_CHECKS)
    items = []
    packages = set()
    entry = None
    has_python = False
    count = 0
    for item in checks:
        _require(type(item) is dict and item.keys() == {"id", "params"})
        key, params = item["id"], item["params"]
        _require(type(key) is str and type(params) is dict)
        if key == ENTRY:
            _require(entry is None and params.keys() == {"entryId"})
            entry = params["entryId"]
            _require(type(entry) is str and entry in FILES)
            items.append(Check(key, entry, None))
            continue
        target = None
        if key == PYTHON:
            _require(not has_python)
            has_python = True
        else:
            _require(key == PACKAGE)
            target = params.get("packageId")
            _require(type(target) is str and target in ENTRIES and target not in packages)
            packages.add(target)
            _require(len(packages) <= MAX_PACKAGES)
        bounds = _bounds(params, key == PYTHON)
        count += int(bounds.minimum is not None) + int(bounds.before is not None)
        _require(count <= MAX_BOUNDS)
        items.append(Check(key, target, bounds))
    _require(has_python and (entry is None or all(entry in ENTRIES[p] for p in packages)))
    return Card(name, tuple(items))


def parse(raw):
    """Validate bytes without reflecting input or returning a v1 execution object."""
    try:
        return _parse(raw)
    except ValueError:
        pass
    raise ValueError("invalid v2 declaration")

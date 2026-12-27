"""Private one-shot protocol for reviewed v1 checks. Never interprets paths from a declaration."""
import hashlib
import json
import re
import secrets
import sys
from typing import NamedTuple

FILES = {"app": "app.py", "main": "main.py", "desktop": "desktop.py"}
PACKAGES = {"flask": ("python-flask", "Flask"), "pytest": ("python-pytest", "pytest"),
            "pyinstaller": ("windows-pyinstaller", "PyInstaller"),
            "appium-client": ("android-appium", "Appium-Python-Client"),
            "fastapi": (None, "FastAPI"), "requests": (None, "Requests"),
            "selenium": (None, "Selenium"), "openai": (None, "OpenAI"),
            "sqlalchemy": (None, "SQLAlchemy"), "pandas": (None, "Pandas")}
LABELS = {"python.version": "Python 版本", "entry.present": "项目入口",
          "distribution.metadata": "发行包元数据"}
LIMIT = 8192


class Selection(NamedTuple):
    declaration: tuple
    project: str
    device: int
    inode: int


def check(valid):
    if not valid:
        raise ValueError("invalid check protocol")


def encode(value):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    check(0 < len(raw) <= LIMIT)
    return raw


def document(d, schema):
    check(type(d) is schema.Declaration and type(d.checks) is tuple and 1 <= len(d.checks) <= 3)
    checks = []
    for item in d.checks:
        check(type(item) is tuple and len(item) == 2)
        key, value = item
        check(type(key) is str and key in schema.FIELDS)
        check(type(value) is (tuple if key == schema.VERSION else str))
        checks.append({"id": key, "params": {schema.FIELDS[key]: value}})
    obj = {"schemaVersion": 1, "name": d.name, "checks": checks}
    check(schema.parse(encode(obj)) == d)
    return obj


def select(d, raw, engine):
    document(d, engine.schema)
    path = engine.directory(raw)
    info = engine.rules.inspect(path, True)
    check(info.st_ino and engine.rules.executable("python", path) == engine.PYTHON)
    return Selection(d, str(path), info.st_dev, info.st_ino)


def request(selection, engine):
    s = selection
    check(type(s) is Selection and select(s.declaration, s.project, engine) == s)
    return encode([secrets.token_hex(16), document(s.declaration, engine.schema),
                   s.project, s.device, s.inode])


def unpack(raw, engine):
    check(type(raw) is bytes and 0 < len(raw) <= LIMIT)
    nonce, doc, path, dev, ino = json.loads(raw.decode("utf8"), object_pairs_hook=engine.rules.unique)
    check(type(nonce) is str and re.fullmatch("[0-9a-f]{32}", nonce))
    check(type(dev) is int and type(ino) is int)
    d = engine.schema.parse(encode(doc))
    s = select(d, path, engine)
    check(raw == encode([nonce, document(d, engine.schema), s.project, s.device, s.inode]))
    return s


def installed(key, root, rules, version):
    task, _ = PACKAGES[key]
    try:
        if task is None:
            _, lines = rules.probe("python", root, None, True, declared_id=key)
        else:
            _, lines = rules.probe("python", root, task, True)
        header = rules.decode(lines[0].encode("ascii"))
        check(header == {"version": list(sys.version_info[:3]), "releaselevel": sys.version_info.releaselevel})
        check(all(type(n) is int for n in header["version"]))
        if len(lines) == 2 and lines[1] == "missing":
            return "missing"
        check(len(lines) == 3 and rules.compat.stable(lines[1]))
        condition = lines[2]
        if not rules.compat.rules(condition) or version == "unknown":
            return "unknown"
        return lines[1] + "|" + condition
    except (OSError, ValueError, IndexError, KeyError):
        return "unknown"


def observe(s, engine):
    rules = engine.rules
    root = engine.directory(s.project)
    version = ".".join(map(str, sys.version_info[:3])) if sys.version_info.releaselevel == "final" else "unknown"
    facts = {}
    for key, param in s.declaration.checks:
        if key == engine.schema.VERSION:
            facts[key] = version
        elif key == engine.schema.ENTRY:
            try:
                rules.inspect(root / FILES[param])
                facts[key] = "found"
            except FileNotFoundError:
                facts[key] = "missing"
            except (ValueError, OSError):
                facts[key] = "unknown"
        else:
            check(key == engine.schema.PACKAGE)
            facts[key] = installed(param, root, rules, version)
    return facts


def assess(d, facts, engine):
    schema, compat = engine.schema, engine.rules.compat
    check(type(facts) is dict and tuple(facts) == tuple(k for k, _ in d.checks))
    actual = facts.get(schema.VERSION)
    rows = []
    for key, param in d.checks:
        fact = facts[key]
        check(type(fact) is str and len(fact) <= 150)
        if key == schema.VERSION:
            check(fact == "unknown" or compat.stable(fact))
            match = None if fact == "unknown" else compat.parts(fact)[:2] >= param
            text = ("?" if match is None else fact) + "，最低 %d.%d" % param
            step = "核对解释器和最低版本"
        elif key == schema.ENTRY:
            check(fact in ("found", "missing", "unknown"))
            match = {"found": True, "missing": False, "unknown": None}[fact]
            text = FILES[param] + {"found": "  已找到", "missing": "  缺失",
                                   "unknown": "  路径不安全、类型不符或不可读"}[fact]
            step = "核对项目根目录和入口文件"
        else:
            check(key == schema.PACKAGE)
            package = PACKAGES[param][1]
            if fact in ("missing", "unknown"):
                match = False if fact == "missing" else None
                text = package + ("  缺失" if fact == "missing" else "  ?")
            else:
                number, condition = fact.split("|")
                parsed = compat.rules(condition)
                check(compat.stable(number) and parsed and compat.stable(actual)
                      and re.fullmatch(r"[0-9.,<>=! ]{1,128}", condition))
                match = compat.fits(actual, parsed)
                text = f"{package} {number} · Python {condition}"
            step = "核对包元数据及支持的 Python"
        status = "UNKNOWN" if match is None else "PASS" if match else "BLOCKED"
        rows.append((status, LABELS[key], text, step if status != "PASS" else "—"))
    verdict = engine.rules.verdict([{"status": row[0]} for row in rows])
    return verdict, tuple(rows)


def response(raw, s, facts, engine):
    status, rows = assess(s.declaration, facts, engine)
    items = [[key, row[0], facts[key]] for key, row in zip(facts, rows, strict=True)]
    return encode([hashlib.sha256(raw).hexdigest(), status, items]), engine.rules.CODES[status]


def decode(output, code, raw, selection, engine):
    check(type(output) is bytes and 0 < len(output) <= LIMIT and type(code) is int)
    s = unpack(raw, engine)
    check(s == selection)
    _, _, items = json.loads(output.decode("utf8"))
    check(type(items) is list and len(items) == len(s.declaration.checks))
    facts = {}
    for item, (key, _) in zip(items, s.declaration.checks, strict=True):
        check(type(item) is list and len(item) == 3 and item[0] == key)
        facts[key] = item[2]
    if engine.schema.VERSION in facts:
        current = ".".join(map(str, sys.version_info[:3]))
        check(facts[engine.schema.VERSION] == (current if sys.version_info.releaselevel == "final" else "unknown"))
    # Canonical byte equality covers digest, order, counts, every status and exit code.
    check((output, code) == response(raw, s, facts, engine))
    return assess(s.declaration, facts, engine)


def serve(engine):
    raw = sys.stdin.buffer.read(LIMIT + 1)
    s = unpack(raw, engine)
    facts = observe(s, engine)
    check(select(s.declaration, s.project, engine) == s)
    output, code = response(raw, s, facts, engine)
    sys.stdout.buffer.write(output)
    return code

"""Single local collection. No CLI, interpreter selector, ranking or project execution."""
import ctypes
import hashlib
import itertools
from pathlib import Path
import re
import sys
from typing import NamedTuple

import evidence_match as match
import gui_backend as backend
import host_policy as policy

_RULES = backend.rules
_SCHEMA = match.schema
_SEQUENCE = itertools.count(1)
_SLOT = 1  # A second collection on this host is not a second environment.


class Collection(NamedTuple):
    sequence: int
    candidate: match.Candidate
    entry: match.Entry | None


def _identity(info):
    _RULES.require(info.st_ino != 0)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def _host_facts():
    flags = sys.flags
    return policy.HostFacts(sys.platform, sys.implementation.name, sys.version_info[3],
                            sys.version_info[:3], flags.isolated == 1, flags.no_site == 1,
                            flags.dont_write_bytecode == 1, sys.prefix == sys.base_prefix)


def _host(root):
    _RULES.require(policy.precheck(_host_facts()).status == "PRECHECK_OK")
    buf = ctypes.create_unicode_buffer(1024)
    size = ctypes.windll.kernel32.GetModuleFileNameW(None, buf, len(buf))
    _RULES.require(0 < size < len(buf) and Path(buf.value) == backend.PYTHON
                   and Path(sys.executable) == backend.PYTHON == Path(sys._base_executable))
    exe = _RULES.executable("python", root)
    _RULES.require(exe == backend.PYTHON and exe.parent == Path(sys.base_prefix))
    return _identity(_RULES.inspect(exe))


def _scope(project):
    _RULES.require(type(project) is str and 3 < len(project) <= 512)
    normalized = project.replace("\\", "/")
    _RULES.require(re.fullmatch(r"[A-Za-z]:/.+", normalized))
    for part in normalized[3:].split("/"):
        _RULES.component(part)
    root = backend.directory(project)
    _RULES.require(not backend.HOME.is_relative_to(root))
    return root, _identity(_RULES.inspect(root, True)), _host(root)


def _verify_binary(expected):
    with backend.PYTHON.open("rb") as stream:
        raw = stream.read(2 * 1024 * 1024 + 1)
    _RULES.require(len(raw) <= 2 * 1024 * 1024 and
                   policy.classify(_host_facts(), hashlib.sha256(raw).hexdigest()).status == "ELIGIBLE")
    _RULES.require(_identity(_RULES.inspect(backend.PYTHON)) == expected)


def _entry(root, key):
    try:
        info = _RULES.inspect(root / backend.declared.FILES[key])
        return match.Entry(key, "present"), _identity(info)
    except FileNotFoundError:
        return match.Entry(key, "missing"), None
    except (OSError, ValueError):
        return match.Entry(key, "unknown"), None


def _metadata(root, key):
    unknown = match.Package(_SLOT, key, "unknown")
    try:
        task, _ = backend.declared.PACKAGES[key]
        if task is None:
            path, lines = _RULES.probe("python", root, None, True, declared_id=key)
        else:
            path, lines = _RULES.probe("python", root, task, True)
        _RULES.require(type(path) is str and path == str(backend.PYTHON))
        _RULES.require(type(lines) is list and len(lines) in (2, 3))
        _RULES.require(all(type(line) is str and len(line) <= _RULES.CAP and line.isascii()
                           and line.isprintable() for line in lines))
        _RULES.require(sum(len(line) + 1 for line in lines) <= _RULES.CAP)
        header = _RULES.decode(lines[0].encode("ascii"))
        _RULES.require(header == {"version": list(sys.version_info[:3]), "releaselevel": "final"}
                       and all(type(v) is int for v in header["version"]))
        if len(lines) == 2:
            return match.Package(_SLOT, key, "missing") if lines[1] == "missing" else unknown
        version, rule = lines[1:]
        _RULES.require(_RULES.compat.stable(version))
        if rule == "unknown":
            rule = None
        else:
            _RULES.require(re.fullmatch(r"[0-9.,<>=! ]{1,128}", rule))
            if not _RULES.compat.rules(rule):
                rule = "unsupported"
        return match.Package(_SLOT, key, "present", version, rule)
    except Exception:
        # Never turn a failed probe, timeout or malformed frame into a missing package.
        return unknown


def collect(card, project):
    """Return one bounded snapshot or reject the entire scope without exposing paths."""
    try:
        match._validate_card(card)
        scope = _scope(project)
        root = scope[0]
        _verify_binary(scope[2])
        entry_id = next((c.target for c in card.checks if c.id == _SCHEMA.ENTRY), None)
        entry = _entry(root, entry_id) if entry_id else (None, None)
        keys = tuple(c.target for c in card.checks if c.id == _SCHEMA.PACKAGE)
        packages = []
        for key in keys:
            _RULES.require(_scope(project) == scope)
            packages.append(_metadata(root, key))
        _RULES.require(_scope(project) == scope)
        if entry_id:
            _RULES.require(_entry(root, entry_id) == entry)
        _verify_binary(scope[2])
        version = ".".join(map(str, sys.version_info[:3]))
        candidate = match.Candidate(_SLOT, version, tuple(packages))
        match._packages(candidate, set(keys))
        return Collection(next(_SEQUENCE), candidate, entry[0])
    except Exception:
        pass
    raise ValueError("invalid evidence scope")

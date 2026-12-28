"""Pure reviewed host identity policy. No observation, discovery, registry input or I/O.

Only a source-reviewed (version, executable SHA-256) pair may be eligible.
Eligibility is not evidence: the caller must independently verify the current
process identity, executable path, bytes and stable scope before/after collection.
"""
import re
from typing import NamedTuple


class HostFacts(NamedTuple):
    platform: str
    implementation: str
    release: str
    version: tuple[int, int, int]
    isolated: bool
    no_site: bool
    dont_write_bytecode: bool
    base_interpreter: bool


class Decision(NamedTuple):
    status: str
    reason: str


# Source-reviewed immutable pairs only. No external file, startup option,
# environment variable or runtime API may supply additional identities.
_REVIEWED_IDENTITIES = (
    ((3, 14, 4), "7ca24f26d6e3f463419ee4f537ddd3acd312c38fe45e678cce08572f26a8bd1a"),
)
_DIGEST = re.compile(r"[0-9a-f]{64}")


def _unknown(reason):
    return Decision("UNKNOWN", reason)


def _version(value):
    return type(value) is tuple and len(value) == 3 and all(
        type(x) is int and 0 <= x <= 9999 for x in value)


def reviewed_version_labels():
    """Display only source-reviewed version labels; never establish trust by version."""
    return tuple(dict.fromkeys(".".join(map(str, version)) for version, _digest in _REVIEWED_IDENTITIES))


def capture_version_allowed(value):
    """Shape/scope check for a capture from the original verified collector only."""
    return type(value) is str and value in reviewed_version_labels()


def precheck(facts):
    """Check prerequisite facts without I/O. PRECHECK_OK is not host eligibility."""
    if type(facts) is not HostFacts or len(facts) != len(HostFacts._fields):
        return _unknown("MALFORMED_FACTS")
    if not all(type(x) is str for x in (facts.platform, facts.implementation, facts.release)):
        return _unknown("MALFORMED_FACTS")
    if not all(type(x) is bool for x in (facts.isolated, facts.no_site, facts.dont_write_bytecode,
                                         facts.base_interpreter)):
        return _unknown("MALFORMED_FACTS")
    if not _version(facts.version):
        return _unknown("MALFORMED_VERSION")
    if facts.platform != "win32":
        return _unknown("UNSUPPORTED_PLATFORM")
    if facts.implementation != "cpython":
        return _unknown("UNSUPPORTED_IMPLEMENTATION")
    if not (facts.isolated and facts.no_site and facts.dont_write_bytecode):
        return _unknown("UNSAFE_STARTUP")
    if not facts.base_interpreter:
        return _unknown("VIRTUAL_ENVIRONMENT")
    if facts.release != "final":
        return _unknown("UNSUPPORTED_RELEASE")
    if not any(facts.version == version for version, _digest in _REVIEWED_IDENTITIES):
        return _unknown("UNREVIEWED_VERSION")
    return Decision("PRECHECK_OK", "REVIEWED_VERSION_ONLY")


def classify(facts, digest):
    """A reviewed pair is eligible, never a readiness result or executable selector."""
    decision = precheck(facts)
    if decision.status != "PRECHECK_OK":
        return decision
    if type(digest) is not str or not _DIGEST.fullmatch(digest):
        return _unknown("MALFORMED_DIGEST")
    if (facts.version, digest) not in _REVIEWED_IDENTITIES:
        return _unknown("UNREVIEWED_IDENTITY")
    return Decision("ELIGIBLE", "REVIEWED_PAIR")

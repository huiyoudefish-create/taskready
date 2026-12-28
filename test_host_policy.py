"""Pure T19-A host policy tests. Run alone with -I -B -S -X utf8."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location("host_policy", Path(__file__).with_name("host_policy.py"))
policy = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = policy
spec.loader.exec_module(policy)
FACTS = policy.HostFacts("win32", "cpython", "final", (3, 14, 4), True, True, True, True)
DIGEST = "7ca24f26d6e3f463419ee4f537ddd3acd312c38fe45e678cce08572f26a8bd1a"


class Policy(unittest.TestCase):
    def unknown(self, facts, reason, digest=DIGEST):
        self.assertEqual(policy.classify(facts, digest), policy.Decision("UNKNOWN", reason))

    def test_only_reviewed_pair_eligible(self):
        self.assertEqual(policy.precheck(FACTS), policy.Decision("PRECHECK_OK", "REVIEWED_VERSION_ONLY"))
        self.assertEqual(policy.classify(FACTS, DIGEST), policy.Decision("ELIGIBLE", "REVIEWED_PAIR"))
        self.assertEqual(policy._REVIEWED_IDENTITIES, (((3, 14, 4), DIGEST),))

    def test_unsupported_platform(self):
        for value in ("linux", "darwin", "WIN32", "windows", "", "private/path"):
            self.unknown(FACTS._replace(platform=value), "UNSUPPORTED_PLATFORM")

    def test_unsupported_implementation(self):
        for value in ("pypy", "CPython", "", "private"):
            self.unknown(FACTS._replace(implementation=value), "UNSUPPORTED_IMPLEMENTATION")

    def test_all_isolation_flags_required(self):
        for field in ("isolated", "no_site", "dont_write_bytecode"):
            self.unknown(FACTS._replace(**{field: False}), "UNSAFE_STARTUP")

    def test_base_interpreter_required(self):
        self.unknown(FACTS._replace(base_interpreter=False), "VIRTUAL_ENVIRONMENT")

    def test_final_release_required(self):
        for value in ("alpha", "beta", "candidate", "FINAL", ""):
            self.unknown(FACTS._replace(release=value), "UNSUPPORTED_RELEASE")

    def test_unreviewed_version_known_digest(self):
        for value in ((3, 14, 3), (3, 14, 5), (3, 13, 0), (3, 12, 0), (3, 15, 0)):
            self.unknown(FACTS._replace(version=value), "UNREVIEWED_VERSION")

    def test_known_version_unreviewed_digest(self):
        for value in ("0"*64, "f"*64, "1"+DIGEST[1:]):
            self.unknown(FACTS, "UNREVIEWED_IDENTITY", value)

    def test_malformed_digest(self):
        for value in (None, True, 1, b"0"*64, "0"*63, "0"*65, "G"*64, DIGEST.upper(), " "+DIGEST, DIGEST+"\n"):
            self.unknown(FACTS, "MALFORMED_DIGEST", value)

    def test_malformed_version(self):
        for value in ([3, 14, 4], (3, 14), (3, 14, 4, 0), (3, 14, True), (3, 14, -1), (3, 14, 10000), "3.14.4"):
            self.unknown(FACTS._replace(version=value), "MALFORMED_VERSION")

    def test_malformed_facts_and_flags(self):
        for value in (tuple(FACTS), {}, None, tuple.__new__(policy.HostFacts, ()), FACTS._replace(platform=[]),
                      FACTS._replace(release=1), FACTS._replace(implementation=None), FACTS._replace(isolated=1),
                      FACTS._replace(no_site="yes"), FACTS._replace(dont_write_bytecode=0),
                      FACTS._replace(base_interpreter=[])):
            self.unknown(value, "MALFORMED_FACTS")

    def test_capture_version_only_shape(self):
        self.assertEqual(policy.reviewed_version_labels(), ("3.14.4",))
        self.assertTrue(policy.capture_version_allowed("3.14.4"))
        for value in ("3.14.5", "3.14.04", "3.14.4\n", "unknown", None, True, (3, 14, 4)):
            self.assertFalse(policy.capture_version_allowed(value))

    def test_no_side_effects_or_input_reflection(self):
        mark = "PRIVATE_PATH_SENTINEL"
        before = repr(policy._REVIEWED_IDENTITIES)
        calls = [self.enterContext(patch(name, side_effect=AssertionError(name))) for name in
                 ("subprocess.Popen", "socket.socket", "os.getenv", "os.stat", "os.open",
                  "os.scandir", "os.system", "builtins.open", "builtins.__import__")]
        self.assertNotIn(mark, repr(policy.classify(FACTS._replace(platform=mark), mark)))
        self.assertNotIn(DIGEST, repr(policy.classify(FACTS, DIGEST)))
        self.assertEqual(repr(policy._REVIEWED_IDENTITIES), before)
        for call in calls:
            call.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)

"""T19-A integration with fake facts and I/O spies only. Windows import graph; no host collection."""
import importlib.util
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, mock_open, patch


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


load("compatibility")
schema = load("task_v2")
match = load("evidence_match")
policy = load("host_policy")
backend = load("gui_backend")
core = load("current_evidence")
sources = load("evidence_sources")
view = load("comparison_view")
FACTS = policy.HostFacts("win32", "cpython", "final", (3, 14, 4), True, True, True, True)
DIGEST = "7ca24f26d6e3f463419ee4f537ddd3acd312c38fe45e678cce08572f26a8bd1a"
PRIVATE = "PRIVATE_HOST_SENTINEL"
PYTHON = Path(r"C:\synthetic\python.exe")
ROOT = r"C:\synthetic-project"
INFO = SimpleNamespace(st_dev=1, st_ino=2, st_size=3, st_mtime_ns=4)
IDENTITY = (1, 2, 3, 4)
SCOPE = (Path(ROOT), IDENTITY, IDENTITY)
CARD = schema.parse(json.dumps({"schemaVersion": 2, "name": "API demo", "checks": [
    {"id": "python.version", "params": {"minimum": "3.11.0"}},
    {"id": "entry.present", "params": {"entryId": "app"}},
    {"id": "distribution.metadata", "params": {"packageId": "flask", "minimum": "1.0.0"}}
]}).encode())
ENTRY = match.Entry("app", "present")
PACKAGE = match.Package(1, "flask", "present", "2.0.0", ">=3.11")
SNAP = core.Collection(1, match.Candidate(1, "3.14.4", (PACKAGE,)), ENTRY)
ALTS = view.scenarios(CARD)


class Integration(unittest.TestCase):
    def setUp(self):
        for name in ("subprocess.Popen", "socket.socket", "_winapi.CreateProcess", "os.system", "os.startfile"):
            spy = self.enterContext(patch(name, side_effect=AssertionError(name)))
            self.addCleanup(spy.assert_not_called)

    def test_same_policy_module(self):
        self.assertIs(core.policy, policy)
        self.assertIs(sources.policy, policy)
        self.assertEqual(policy.reviewed_version_labels(), ("3.14.4",))

    def test_host_facts_mapping_without_host_reads(self):
        fake = SimpleNamespace(platform="win32", implementation=SimpleNamespace(name="cpython"),
                               version_info=(3, 14, 4, "final", 0),
                               flags=SimpleNamespace(isolated=1, no_site=1, dont_write_bytecode=1),
                               prefix="synthetic", base_prefix="synthetic")
        with patch.object(core, "sys", fake):
            self.assertEqual(core._host_facts(), FACTS)
            fake.flags.no_site = 0
            fake.prefix = "synthetic-venv"
            got = core._host_facts()
        self.assertEqual(got, FACTS._replace(no_site=False, base_interpreter=False))

    def test_reject_before_native_executable_checks(self):
        for facts in (FACTS._replace(platform="linux"), FACTS._replace(isolated=False),
                      FACTS._replace(base_interpreter=False), FACTS._replace(release="beta"),
                      FACTS._replace(implementation="pypy"), FACTS._replace(version=(3, 14, 5))):
            with patch.object(core, "_host_facts", return_value=facts), \
                    patch.object(core.ctypes, "create_unicode_buffer", side_effect=AssertionError) as native, \
                    patch.object(core._RULES, "executable", side_effect=AssertionError) as executable:
                with self.assertRaises(ValueError):
                    core._host(Path(ROOT))
                native.assert_not_called()
                executable.assert_not_called()

    def test_exact_current_process_path_constraints(self):
        def filename(_module, buf, length):
            buf.value = str(PYTHON)
            return len(buf.value)
        native = SimpleNamespace(kernel32=SimpleNamespace(GetModuleFileNameW=filename))
        for reported, base_exe, accepted in ((str(PYTHON), str(PYTHON), True),
                                             (str(PYTHON), r"C:\fake\python.exe", False),
                                             (r"C:\fake\python.exe", str(PYTHON), False)):
            with patch.object(core, "_host_facts", return_value=FACTS), \
                    patch.object(core.ctypes, "windll", native), \
                    patch.object(backend, "PYTHON", PYTHON), \
                    patch.object(sys, "executable", reported), \
                    patch.object(sys, "_base_executable", base_exe), \
                    patch.object(sys, "base_prefix", str(PYTHON.parent)), \
                    patch.object(core._RULES, "executable", return_value=PYTHON) as executable, \
                    patch.object(core._RULES, "inspect", return_value=INFO):
                if accepted:
                    self.assertEqual(core._host(Path(ROOT)), IDENTITY)
                    executable.assert_called_once_with("python", Path(ROOT))
                else:
                    with self.assertRaises(ValueError):
                        core._host(Path(ROOT))
                    executable.assert_not_called()

    def test_binary_pair_and_identity_recheck(self):
        for digest, facts, info, accepted in (
                (DIGEST, FACTS, INFO, True),
                ("0"*64, FACTS, INFO, False),
                (DIGEST, FACTS._replace(version=(3, 14, 5)), INFO, False),
                (DIGEST, FACTS, SimpleNamespace(st_dev=1, st_ino=999, st_size=3, st_mtime_ns=4), False)):
            op = mock_open(read_data=b"synthetic executable")
            with patch.object(backend, "PYTHON", SimpleNamespace(open=op)), \
                    patch.object(core, "_host_facts", return_value=facts), \
                    patch.object(core.hashlib, "sha256", return_value=SimpleNamespace(hexdigest=lambda: digest)) as hashing, \
                    patch.object(core._RULES, "inspect", return_value=info):
                if accepted:
                    core._verify_binary(IDENTITY)
                else:
                    with self.assertRaises(ValueError):
                        core._verify_binary(IDENTITY)
                op.assert_called_once_with("rb")
                hashing.assert_called_once_with(b"synthetic executable")

    def test_oversize_binary_stops_before_hash(self):
        with patch.object(backend, "PYTHON", SimpleNamespace(open=mock_open(read_data=b"x"*(2*1024*1024+1)))), \
                patch.object(core.hashlib, "sha256", side_effect=AssertionError) as hashing, \
                self.assertRaises(ValueError):
            core._verify_binary(IDENTITY)
        hashing.assert_not_called()

    def test_initial_binary_failure_discards_all(self):
        with patch.object(core, "_scope", return_value=SCOPE), \
                patch.object(core, "_verify_binary", side_effect=ValueError(PRIVATE)), \
                patch.object(core, "_entry", side_effect=AssertionError) as entry, \
                patch.object(core, "_metadata", side_effect=AssertionError) as meta:
            out = sources.compare(CARD, ROOT, ALTS)
        entry.assert_not_called(); meta.assert_not_called()
        self.assertEqual(out.capture, "unverified")
        self.assertEqual(out.assessments[0].status, "UNKNOWN")
        self.assertTrue(all(r.source == "unverified" for r in out.assessments[0].details))
        self.assertNotIn(PRIVATE, repr(out))
        for en in (False, True):
            rendered = view.render(CARD, out, en)
            self.assertIn("UNKNOWN", rendered)
            self.assertIn("not verified" if en else "未经验证", rendered)
            self.assertNotIn(PRIVATE, rendered)
            self.assertNotIn(DIGEST, rendered)

    def test_final_binary_failure_discards_all(self):
        with patch.object(core, "_scope", return_value=SCOPE), \
                patch.object(core, "_verify_binary", side_effect=[None, ValueError(PRIVATE)]) as verify, \
                patch.object(core, "_entry", return_value=(ENTRY, IDENTITY)), \
                patch.object(core, "_metadata", return_value=PACKAGE):
            out = sources.compare(CARD, ROOT, ALTS)
        self.assertEqual(verify.call_count, 2)
        self.assertEqual(out.capture, "unverified")
        self.assertEqual(out.assessments[0].status, "UNKNOWN")
        self.assertEqual(out.assessments[1].details[1].source, "unverified")

    def test_capture_checks_policy_and_no_synthetic_trust(self):
        sources._validate_capture(SNAP, CARD)
        for bad in (SNAP._replace(candidate=SNAP.candidate._replace(python="3.14.5")),
                    SNAP._replace(candidate=SNAP.candidate._replace(number=2))):
            with self.assertRaises(ValueError):
                sources._validate_capture(bad, CARD)
        fake = Mock(return_value=SNAP)
        # Both references are patched deliberately for this synthetic-only integration case.
        with patch.object(core, "collect", fake), patch.object(sources, "_collect", fake):
            out = sources.compare(CARD, ROOT, ALTS)
        self.assertEqual(out.capture, "in_call")
        self.assertEqual(out.assessments[0].status, "REVIEWABLE")
        self.assertTrue(all(x.status == "UNKNOWN" for x in out.assessments[1:]))
        with patch.object(sources, "_collect", fake):
            out = sources.compare(CARD, ROOT, ALTS)
        self.assertEqual(out.capture, "unverified")
        self.assertEqual(out.assessments[0].status, "UNKNOWN")


if __name__ == "__main__":
    unittest.main(verbosity=2)

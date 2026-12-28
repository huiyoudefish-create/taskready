"""Synthetic T14-A entry tests. Run alone with -I -B -S -X utf8."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


def load(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


load("compatibility")
s = load("task_v2")
m = load("evidence_match")


def card(*checks):
    return s.parse(json.dumps({"schemaVersion": 2, "name": "合成任务", "checks": checks}).encode())


PY = {"id": s.PYTHON, "params": {"minimum": "3.11.0", "before": "3.14.0"}}
WEB = {"id": s.PACKAGE, "params": {"packageId": "flask", "minimum": "2.9.0", "before": "2.10.0"}}
HTTP = {"id": s.PACKAGE, "params": {"packageId": "requests", "before": "4.0.0"}}
ENTRY = {"id": s.ENTRY, "params": {"entryId": "app"}}
TASK = card(WEB, PY, ENTRY)
FOUND = m.Entry("app", "present")


def env(n, py="3.12.0", ver="2.9.0", rule=">=3.11,<3.14"):
    return m.Candidate(n, py, (m.Package(n, "flask", "present", ver, rule),))


def statuses(report):
    return tuple(r.status for r in report.results)


class Evidence(unittest.TestCase):
    def reject(self, batch, task=TASK, entry=FOUND):
        with self.assertRaises(ValueError) as error:
            m.match(task, batch, entry)
        self.assertIn(str(error.exception), ("invalid match input", "invalid v2 declaration"))

    def test_known_conflict_and_evidence(self):
        out = m.match(TASK, (env(1), env(2, rule=">=3.13")), FOUND)
        self.assertEqual(statuses(out), ("READY", "BLOCKED"))
        r = out.results[1]
        self.assertEqual([f.target for f in r.findings], ["flask", "Python", "app"])
        self.assertIn("3.12.0", r.findings[0].evidence)
        self.assertIn("Requires-Python >=3.13", r.findings[0].evidence)
        self.assertIn("核对", r.findings[0].advice)
        self.assertNotIn(TASK.name, str(out))
        self.assertIn("传递依赖", out.scope)

    def test_python_endpoints(self):
        values = ("3.10.9999", "3.11.0", "3.13.9999", "3.14.0", "unknown", "missing")
        out = m.match(card(PY), tuple(m.Candidate(i, v) for i, v in enumerate(values, 1)))
        self.assertEqual(statuses(out), ("BLOCKED", "READY", "READY", "BLOCKED", "UNKNOWN", "BLOCKED"))

    def test_package_endpoints(self):
        versions = ("2.8.9999", "2.9.0", "2.9.9999", "2.10.0", None, "unsupported")
        out = m.match(TASK, tuple(env(i, ver=v) for i, v in enumerate(versions, 1)), FOUND)
        self.assertEqual(statuses(out), ("BLOCKED", "READY", "READY", "BLOCKED", "UNKNOWN", "UNKNOWN"))
        self.assertIn("<2.10.0", out.results[3].findings[0].evidence)

    def test_missing_unknown_and_conflict_priority(self):
        missing = m.Candidate(1, "unknown", (m.Package(1, "flask", "missing"),))
        absent = m.Candidate(2, "3.12.0")
        partial = m.Candidate(3, "3.12.0", (m.Package(3, "flask", "unknown"),))
        batch = (missing, absent, partial, env(4, ver=None, rule=">3.12"),
                 env(5, ver="2.10.0", rule=None), env(6, py="unsupported"))
        out = m.match(TASK, batch)
        self.assertEqual(statuses(out), ("BLOCKED", "UNKNOWN", "UNKNOWN", "BLOCKED", "BLOCKED", "UNKNOWN"))
        self.assertIn("缺包", out.results[0].findings[0].evidence)

    def test_unsupported_and_missing_rules(self):
        values = ("~=3.12", "==3.*", None, "unsupported", ">=3.11, !=3.12", ">=3.11, ~=3.14")
        out = m.match(TASK, tuple(env(i, rule=v) for i, v in enumerate(values, 1)), FOUND)
        self.assertEqual(statuses(out), ("UNKNOWN",)*4 + ("BLOCKED", "UNKNOWN"))

    def test_entry_independent(self):
        batch = (env(1), env(2))
        for entry in (None, m.Entry("app", "unknown")):
            self.assertEqual(statuses(m.match(TASK, batch, entry)), ("UNKNOWN",)*2)
        self.assertEqual(statuses(m.match(TASK, batch, m.Entry("app", "missing"))), ("BLOCKED",)*2)
        for entry in (m.Entry("desktop", "present"), m.Entry("../app", "present"),
                      m.Entry("app", True), {"app": "present"}):
            self.reject(batch, entry=entry)
        self.reject((m.Candidate(1, "unknown"), m.Candidate(2, "unknown")), card(PY))

    def test_no_borrowing(self):
        task = card(WEB, PY, HTTP)
        http = m.Package(2, "requests", "present", "3.0.0", ">=3")
        right = m.Candidate(2, "3.12.0", (http,))
        out = m.match(task, (env(1), right))
        self.assertEqual(statuses(out), ("UNKNOWN", "UNKNOWN"))
        self.assertEqual([r.status for r in out.results[0].findings], ["READY", "READY", "UNKNOWN"])
        self.reject((env(1), env(2)._replace(packages=env(1).packages)), task, None)
        mixed = env(1)._replace(packages=env(1).packages+(http,))
        self.reject((mixed, right), task, None)
        fixed = mixed._replace(packages=env(1).packages+(http._replace(owner=1),))
        self.assertEqual(statuses(m.match(task, (fixed, right))), ("READY", "UNKNOWN"))

    def test_ties_and_reordering(self):
        batch = (env(5), env(3, rule=None), env(1), env(4, rule=None))
        report = m.match(TASK, batch, FOUND)
        self.assertEqual([(g.status, g.numbers) for g in report.groups],
                         [("READY", (5, 1)), ("UNKNOWN", (3, 4))])
        other = m.match(TASK, batch[::-1], FOUND)
        self.assertEqual(report.results, other.results[::-1])
        self.assertFalse(hasattr(report, "best"))
        with self.assertRaises(AttributeError):
            report.results[0].number = 2

    def test_max_six_by_six(self):
        ids = tuple(s.ENTRIES)[4:]
        task = card(ENTRY, *({"id": s.PACKAGE, "params": {"packageId": k, "minimum": "1.0.0"}}
                             for k in ids), PY)
        batch = tuple(m.Candidate(i, "3.12.0", tuple(m.Package(i, k, "present", "1.0.0", ">=3.11")
                                                    for k in reversed(ids))) for i in range(1, 7))
        out = m.match(task, batch, FOUND)
        self.assertEqual(out.groups[0].numbers, (1, 2, 3, 4, 5, 6))
        self.assertEqual(statuses(out), ("READY",)*6)
        self.assertTrue(all(len(r.findings) == 8 for r in out.results))
        self.reject((batch[0]._replace(packages=batch[0].packages*2), batch[1]), task)

    def test_invalid_batch_and_fields(self):
        for batch in ((), (env(1),), (env(1),)*7, (env(1), env(1)), [env(1), env(2)],
                      (env(1), {"number": 2, "cmd": "private"}), (env(1), tuple(env(2)))):
            self.reject(batch)
        for identifier in (0, True, "1", 7, "../private", None):
            self.reject((env(identifier), env(2)))
        for bad in ("03.11.0", "3.14.0rc1", "3.11", "10000.0.0", "３.11.0", "", "x"*10000,
                    "C:\\private", "pip install", "https://invalid", "sk-test", 1, True, []):
            self.reject((env(1, py=bad), env(2)))
            self.reject((env(1, ver=bad), env(2)))
        for bad in ("", "==10000", ">=3,"*8+">=3", " "*126+">=3", ">=3\n", ">=3;cmd",
                    "../secret", "https://invalid", "%TEMP%", "==３", True, {}):
            self.reject((env(1, rule=bad), env(2)))

    def test_bad_package_contract(self):
        p = env(1).packages[0]
        for bad in (p._replace(owner=True), p._replace(package_id="Flask"),
                    p._replace(package_id="pandas"), p._replace(package_id="arbitrary"),
                    p._replace(state="unknown"), p._replace(state="missing"),
                    p._replace(state="maybe"), p._replace(state=1), tuple(p)):
            self.reject((m.Candidate(1, "3.12.0", (bad,)), env(2)))
        self.reject((m.Candidate(1, "3.12.0", (p, p)), env(2)), card(PY, WEB, HTTP), None)

    def test_forged_cards(self):
        py = TASK.checks[1]
        for invalid in (None, tuple(TASK), TASK._replace(name="../file"), TASK._replace(name="\ud800"),
                        TASK._replace(checks=()), TASK._replace(checks=(py, py)),
                        TASK._replace(checks=(py._replace(bounds=s.Bounds((3, 11, False), None)),)),
                        TASK._replace(checks=(py._replace(bounds=s.Bounds((3, 12, 0), (3, 11, 0))),)),
                        TASK._replace(checks=(py, TASK.checks[2]._replace(target="../app")))):
            self.reject((env(1), env(2)), invalid, None)

    def test_no_side_effects(self):
        batch = (env(1), env(2))
        before = repr((TASK, batch, FOUND))
        spies = [self.enterContext(patch(n, side_effect=AssertionError(n))) for n in
                 ("subprocess.Popen", "socket.socket", "os.getenv", "os.scandir", "os.stat",
                  "os.open", "os.system", "builtins.open", "builtins.exec", "builtins.__import__")]
        self.assertEqual(statuses(m.match(TASK, batch, FOUND)), ("READY", "READY"))
        self.reject((env(1), env(2, rule="cmd")))
        self.assertEqual(before, repr((TASK, batch, FOUND)))
        for spy in spies:
            spy.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)

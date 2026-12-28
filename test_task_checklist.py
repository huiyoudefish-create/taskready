"""Pure synthetic checklist entry tests. Run alone with -I -B -S -X utf8."""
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
load("evidence_match")
load("task_delta")
api = load("task_checklist")


def card(*checks, name="合成测试"):
    return s.parse(json.dumps({"schemaVersion": 2, "name": name, "checks": checks}).encode())


def py(low="3.11.0", high="3.14.0"):
    return {"id": s.PYTHON, "params": {"minimum": low, "before": high}}


def package(key, low="1.0.0", high="2.0.0"):
    params = {"packageId": key, "before": high}
    if low is not None:
        params["minimum"] = low
    return {"id": s.PACKAGE, "params": params}


def entry(target):
    return {"id": s.ENTRY, "params": {"entryId": target}}


OLD = card(py(), entry("app"), package("flask"), package("requests"))
NEW = card(package("pandas"), entry("main"), py(), package("requests", "1.5.0"))
HISTORY = api.Reference(s.PYTHON, "python", "history", "same", "recent", "comparable")


class Planning(unittest.TestCase):
    def pending(self, report):
        self.assertEqual(report.status, "PENDING")
        for r in report.requests:
            self.assertEqual((r.observation, r.status), ("UNOBSERVED", "PENDING"))
            self.assertIn("task.scope", r.required_fields)
            self.assertIn("observation.freshness", r.required_fields)
            self.assertTrue(all(c.use == "REFERENCE_ONLY" for c in r.references))
        for marker in ("READY", "合成测试", "PRIVATE", "https://", "C:\\"):
            self.assertNotIn(marker, repr(report))

    def reject(self, refs):
        with self.assertRaises(ValueError) as e:
            api.plan(OLD, NEW, refs)
        self.assertEqual(str(e.exception), "invalid checklist reference")

    def test_default_no_change(self):
        out = api.plan(OLD, OLD)
        self.pending(out)
        self.assertEqual(len(out.requests), 4)
        self.assertTrue(all(r.reason == "RECHECK_SCOPE_AND_FRESHNESS" and not r.references
                            for r in out.requests))

    def test_scope_replacement(self):
        old = (api.Reference(s.ENTRY, "app", "history"),
               api.Reference(s.PACKAGE, "flask", "history"))
        out = api.plan(OLD, NEW, old)
        self.pending(out)
        self.assertEqual(out, api.plan(OLD, NEW))
        self.assertEqual([(r.target, r.reason) for r in out.requests], [
            ("pandas", "VERIFY_ADDED"), ("requests", "RECHECK_CHANGED"),
            ("main", "VERIFY_ADDED"), ("python", "RECHECK_SCOPE_AND_FRESHNESS")])
        self.assertEqual(out.requests[1].bounds, s.Bounds((1, 5, 0), (2, 0, 0)))
        self.assertEqual(out.requests[1].relation, "STRICTER")
        self.assertIsNone(out.requests[2].bounds)

    def test_exact_required_fields(self):
        rows = {r.check_id: r for r in api.plan(OLD, NEW).requests}
        self.assertEqual(rows[s.PYTHON].required_source, "selected_python")
        self.assertEqual(rows[s.PYTHON].required_fields[2:],
                         ("python.identity", "python.releaselevel", "python.version"))
        self.assertEqual(rows[s.PACKAGE].required_source, "selected_python_metadata")
        self.assertEqual(rows[s.PACKAGE].required_fields[2:],
                         ("python.identity", "distribution.present", "distribution.version",
                          "distribution.requires_python"))
        self.assertEqual(rows[s.ENTRY].required_source, "selected_project")
        self.assertEqual(rows[s.ENTRY].required_fields[2:],
                         ("project.identity", "entry.present", "entry.regular_single_link"))

    def test_all_interval_directions(self):
        before = card(py("3.11.0", "3.13.0"))
        for low, high, relation in (("3.11.0", "3.14.0", "WIDER"),
                                    ("3.11.1", "3.12.0", "STRICTER"),
                                    ("3.12.0", "3.14.0", "OVERLAP"),
                                    ("3.13.0", "3.14.0", "DISJOINT")):
            out = api.plan(before, card(py(low, high)), (HISTORY,))
            self.pending(out)
            self.assertEqual(out.requests[0].relation, relation)
            self.assertEqual(out.requests[0].reason, "RECHECK_CHANGED")

    def test_equal_zero_new_bounds(self):
        out = api.plan(card(py(), package("pytest", None)), card(py(), package("pytest", "0.0.0")))
        self.assertEqual(out.requests[0].bounds.minimum, (0, 0, 0))
        self.assertEqual(out.requests[0].relation, "EQUAL")
        self.assertEqual(out.requests[0].reason, "RECHECK_SCOPE_AND_FRESHNESS")

    def test_names_order_and_stability(self):
        reordered = card(package("requests", "1.5.0"), py(), entry("main"),
                         package("pandas"), name="不同名字")
        refs = tuple(HISTORY._replace(source=k) for k in ("synthetic", "manual", "history"))
        out = api.plan(OLD, NEW, refs)
        self.assertEqual(out, api.plan(OLD, reordered, refs[::-1]))
        self.assertEqual([c.source for c in out.requests[-1].references],
                         ["history", "manual", "synthetic"])
        self.assertFalse(any(r.references for r in out.requests[:-1]))
        self.assertNotIn("不同名字", repr(out))
        with self.assertRaises(AttributeError):
            out.requests[-1].status = "READY"

    def test_incomparable_reference(self):
        bad = HISTORY._replace(scope="different", freshness="expired", comparability="incomparable")
        other = api.Reference(s.PACKAGE, "requests", "manual")
        out = api.plan(OLD, NEW, (bad, other))
        self.pending(out)
        self.assertEqual(out.requests[-1].references[0].caveats,
                         ("OTHER_SCOPE", "EXPIRED", "INCOMPARABLE"))
        self.assertEqual(out.requests[1].references[0].caveats,
                         ("SCOPE_UNKNOWN", "FRESHNESS_UNKNOWN", "COMPARABILITY_UNKNOWN"))

    def test_maximum_references_no_trust(self):
        full = card(py(), entry("desktop"), *(package(k) for k in tuple(s.ENTRIES)[4:]))
        refs = tuple(api.Reference(c.id, c.target or "python", source, "same", "recent", "comparable")
                     for c in full.checks for source in ("manual", "synthetic", "history"))
        self.assertEqual(len(refs), 24)
        out = api.plan(full, full, refs)
        self.pending(out)
        self.assertEqual(len(out.requests), 8)
        self.assertTrue(all(len(r.references) == 3 for r in out.requests))
        with self.assertRaises(ValueError):
            api.plan(full, full, refs + (HISTORY,))

    def test_forged_and_duplicate_sources(self):
        for source in ("current", "observed", "READY", "verified", "CURRENT", "recent", "../x",
                       "manual ", "x"*8193, [], True, None):
            self.reject((HISTORY._replace(source=source),))
        for refs in ((HISTORY, HISTORY), (HISTORY, HISTORY._replace(scope="different")),
                     [HISTORY], (tuple(HISTORY),), (tuple.__new__(api.Reference, ()),),
                     ({"source": "current", "status": "READY", "path": "PRIVATE"},)):
            self.reject(refs)

    def test_key_and_scope_rejection(self):
        for ref in (HISTORY._replace(scope="C:\\PRIVATE"), HISTORY._replace(freshness="now"),
                    HISTORY._replace(comparability="READY"), HISTORY._replace(target="pytest"),
                    HISTORY._replace(check_id="cmd"), api.Reference(s.PACKAGE, "pandas", "history"),
                    api.Reference(s.ENTRY, "app", "manual"), api.Reference(s.PACKAGE, "evil", "synthetic")):
            self.reject((ref,))

    def test_invalid_cards(self):
        for bad in (None, tuple(OLD), OLD._replace(name="../PRIVATE"),
                    OLD._replace(checks=OLD.checks + OLD.checks[:1])):
            for left, right in ((bad, NEW), (OLD, bad)):
                with self.assertRaises(ValueError):
                    api.plan(left, right)

    def test_no_effects(self):
        before = repr((OLD, NEW, HISTORY))
        forbidden = {"current_evidence", "gui_backend", "taskready_gui", "task_export", "evidence_sources"}
        self.assertFalse(forbidden.intersection(sys.modules))
        spies = [self.enterContext(patch(n, side_effect=AssertionError(n))) for n in
                 ("subprocess.Popen", "socket.socket", "os.getenv", "os.scandir", "os.stat",
                  "os.open", "os.system", "time.time", "time.monotonic", "builtins.open", "builtins.exec",
                  "builtins.__import__")]
        self.pending(api.plan(OLD, NEW, (HISTORY,)))
        self.reject((HISTORY._replace(source="current"),))
        self.assertEqual(before, repr((OLD, NEW, HISTORY)))
        for spy in spies:
            spy.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)

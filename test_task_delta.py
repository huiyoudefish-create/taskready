"""Synthetic, in-memory v2 condition comparisons. Run alone with -I -B -S -X utf8."""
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
delta = load("task_delta")


def interval(low, high, package=None):
    params = {}
    if package is not None:
        params["packageId"] = package
    if low is not None:
        params["minimum"] = low
    if high is not None:
        params["before"] = high
    return {"id": s.PACKAGE if package else s.PYTHON, "params": params}


def entry(target):
    return {"id": s.ENTRY, "params": {"entryId": target}}


def card(*checks, name="旧项目"):
    return s.parse(json.dumps({"schemaVersion": 2, "name": name, "checks": checks}).encode())


PY = interval("3.11.0", None)
WEB = interval("1.0.0", "2.0.0", "flask")
HTTP = interval("1.0.0", "2.0.0", "requests")
COMPLEX = card(PY, WEB, HTTP, entry("app"))


class Changes(unittest.TestCase):
    def reject(self, invalid):
        for pair in ((invalid, COMPLEX), (COMPLEX, invalid)):
            with self.assertRaises(ValueError) as e:
                delta.compare(*pair)
            self.assertEqual(str(e.exception), "invalid v2 card")
            self.assertIsNone(e.exception.__context__)

    def test_name_order_and_no_diff(self):
        new = card(entry("app"), HTTP, PY, WEB, name="新任务")
        out = delta.compare(COMPLEX, new)
        self.assertEqual(out.changes, ())
        self.assertEqual(len(out.rows), 4)
        self.assertTrue(all(r.operation == "UNCHANGED" for r in out.rows))
        self.assertEqual(out, delta.compare(new, COMPLEX))
        self.assertEqual(out, delta.compare(new, new))
        self.assertEqual([r.target for r in out.rows], ["flask", "requests", "app", "python"])
        self.assertNotIn(COMPLEX.name, repr(out))
        self.assertNotIn(new.name, repr(out))

    def test_entry_target_is_identity(self):
        out = delta.compare(card(PY, entry("app")), card(entry("main"), PY))
        self.assertEqual(out.changes, (
            delta.Row(s.ENTRY, "app", "REMOVED", None, None, None),
            delta.Row(s.ENTRY, "main", "ADDED", None, None, None)))
        self.assertEqual(delta.compare(card(PY), card(PY, entry("app"))).changes, (out.changes[1]._replace(target="app"),))

    def test_package_alignment(self):
        other = interval("1.0.0", "2.0.0", "pandas")
        changed = interval("1.1.0", "2.1.0", "requests")
        old = card(PY, HTTP, WEB)
        new = card(other, PY, changed)
        out = delta.compare(old, new)
        self.assertEqual([(r.target, r.operation, r.relation) for r in out.changes], [
            ("flask", "REMOVED", None), ("pandas", "ADDED", None), ("requests", "CHANGED", "OVERLAP")])
        self.assertEqual(out.changes[-1].old, s.Bounds((1, 0, 0), (2, 0, 0)))
        self.assertEqual(out.changes[-1].new, s.Bounds((1, 1, 0), (2, 1, 0)))
        self.assertEqual(out, delta.compare(card(WEB, PY, HTTP), card(changed, other, PY)))

    def test_python_open_top_and_adjacent(self):
        whole = card(PY)
        limited = card(interval("3.11.0", "3.15.0"))
        self.assertEqual(delta.compare(whole, limited).changes[0].relation, "STRICTER")
        self.assertEqual(delta.compare(limited, whole).changes[0].relation, "WIDER")
        earlier = card(interval("3.11.0", "3.12.0"))
        later = card(interval("3.12.0", None))
        for a, b in ((earlier, later), (later, earlier)):
            self.assertEqual(delta.compare(a, b).changes[0].relation, "DISJOINT")
        cross = card(interval("3.11.1", "3.12.1"))
        self.assertEqual(delta.compare(earlier, cross).changes[0].relation, "OVERLAP")

    def test_implicit_zero_and_extreme_versions(self):
        def demand(low, high):
            return card(PY, interval(low, high, "pandas"))
        left = demand(None, "0.0.1")
        same = demand("0.0.0", "0.0.1")
        row = delta.compare(left, same).rows[0]
        self.assertEqual((row.operation, row.relation), ("UNCHANGED", "EQUAL"))
        self.assertIsNone(row.old.minimum)
        self.assertEqual(row.new.minimum, (0, 0, 0))
        self.assertEqual(delta.compare(left, same).changes, ())
        maximum = "9999.9999.9999"
        last = demand(maximum, None)
        self.assertEqual(delta.compare(last, demand(None, maximum)).changes[0].relation, "DISJOINT")
        self.assertEqual(delta.compare(demand("2.9.0", None), demand("2.10.0", None)).changes[0].relation,
                         "STRICTER")
        self.assertEqual(delta.compare(demand("0.0.0", None), last).changes[0].relation, "STRICTER")

    def test_independent_set_oracle(self):
        # Representatives cover each bounded patch and the unbounded tail.
        samples = []
        for lo in (None, 0, 1, 2, 3, 4):
            for hi in (1, 2, 3, 4, None):
                if lo is None and hi is None:
                    continue
                points = {v for v in range(6) if (lo is None or v >= lo) and (hi is None or v < hi)}
                if not points:
                    continue
                bounds = [None if x is None else "0.0." + str(x) for x in (lo, hi)]
                samples.append((card(PY, interval(*bounds, "pytest")), points))
        self.assertEqual(len(samples), 19)
        for old, a in samples:
            for new, b in samples:
                expected = ("EQUAL" if a == b else "STRICTER" if b < a else "WIDER" if a < b
                            else "DISJOINT" if a.isdisjoint(b) else "OVERLAP")
                result = delta.compare(old, new)
                self.assertEqual(result.rows[0].relation, expected, (a, b))
                self.assertEqual(len(result.changes), int(a != b))

    def test_full_cards_and_immutable_results(self):
        checks = [interval(None, "2.0.0", k) for k in tuple(s.ENTRIES)[4:]]
        a = card(PY, *checks, entry("main"))
        b = card(entry("desktop"), *reversed(checks), PY)
        out = delta.compare(a, b)
        self.assertEqual((len(out.rows), len(out.changes)), (9, 2))
        with self.assertRaises(AttributeError):
            out.rows = ()
        with self.assertRaises(AttributeError):
            out.rows[0].relation = "READY"
        with self.assertRaises(TypeError):
            out.rows[0].old.before[0] = 9

    def test_invalid_objects_both_sides(self):
        for bad in (None, b"{}", "PRIVATE", tuple(COMPLEX), {"name": "secret"},
                    COMPLEX._replace(name="../PRIVATE"), COMPLEX._replace(name="\ud800"),
                    COMPLEX._replace(checks=list(COMPLEX.checks)), s.Card("测试", ()),
                    tuple.__new__(s.Card, ()), tuple.__new__(s.Card, ("测试", COMPLEX.checks, 1))):
            self.reject(bad)

    def test_forged_versions_and_types(self):
        py = COMPLEX.checks[0]
        for low in ((3, 11, False), (3, 11, 0.0), (3, 11), (3, 11, -1), [3, 11, 0],
                    (3, 11, 10000), (3, 10, 9), (3, 15, 0), None, "3.11.0"):
            self.reject(s.Card("测试", (py._replace(bounds=s.Bounds(low, None)),)))
        for bounds in (tuple(py.bounds), s.Bounds((3, 12, 0), (3, 12, 0)),
                       s.Bounds((3, 13, 0), (3, 12, 0)), s.Bounds((3, 11, 0), (3, 15, 1))):
            self.reject(s.Card("测试", (py._replace(bounds=bounds),)))

    def test_duplicate_unknown_and_conflicting_rules(self):
        py, flask, http, app = COMPLEX.checks
        for checks in ((py, py), (flask,), (py, app, app), (py, flask, flask),
                       (py, flask, flask._replace(bounds=http.bounds._replace(before=None))),
                       (py, flask, app._replace(target="main")), (py, http._replace(target="other")),
                       (py, app._replace(target="../file")), (py, app._replace(bounds=py.bounds)),
                       (py, http._replace(id="run")), (py, tuple(flask)), (py,)*9,
                       (py, *(http._replace(target=k) for k in tuple(s.ENTRIES)[:7]))):
            self.reject(s.Card("测试", checks))

    def test_no_side_effects_and_stable_output(self):
        old = COMPLEX
        new = card(PY, HTTP)
        before = repr((old, new))
        spies = [self.enterContext(patch(n, side_effect=AssertionError(n))) for n in
                 ("subprocess.Popen", "socket.socket", "os.getenv", "os.scandir", "os.stat",
                  "os.open", "os.system", "builtins.open", "builtins.exec", "builtins.__import__")]
        first = delta.compare(old, new)
        for _ in range(20):
            self.assertEqual(first, delta.compare(old, new))
        self.reject(old._replace(name="https://private.invalid"))
        self.assertEqual(repr((old, new)), before)
        self.assertNotIn("READY", repr(first))
        for spy in spies:
            spy.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)

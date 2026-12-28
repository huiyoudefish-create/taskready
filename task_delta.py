"""Compare v2 task conditions only. Direction is old to new, never a readiness verdict."""
from typing import NamedTuple

import task_v2 as schema
from evidence_match import _validate_card


class Row(NamedTuple):
    check_id: str
    target: str
    operation: str
    relation: str | None
    old: schema.Bounds | None
    new: schema.Bounds | None


class Delta(NamedTuple):
    rows: tuple[Row, ...]

    @property
    def changes(self) -> tuple[Row, ...]:
        return tuple(row for row in self.rows if row.operation != "UNCHANGED")


def _index(card):
    # Reuse the pure v2 type checks and parse round trip before indexing.
    # Even malformed tuple.__new__ instances must not get silently truncated.
    try:
        _validate_card(card)
    except (ValueError, IndexError, TypeError):
        pass
    else:
        return {(check.id, check.target or "python"): check.bounds for check in card.checks}
    raise ValueError("invalid v2 card")


def _relation(old, new):
    # The domain starts at 0.0.0. A missing upper bound has no finite cutoff.
    left = old.minimum or (0, 0, 0)
    right = new.minimum or (0, 0, 0)
    if left == right and old.before == new.before:
        return "EQUAL"
    if ((old.before is not None and old.before <= right)
            or (new.before is not None and new.before <= left)):
        return "DISJOINT"
    if left <= right and (old.before is None or
                          (new.before is not None and new.before <= old.before)):
        return "STRICTER"
    if right <= left and (new.before is None or
                          (old.before is not None and old.before <= new.before)):
        return "WIDER"
    return "OVERLAP"


def compare(old: schema.Card, new: schema.Card) -> Delta:
    """Return all aligned checks in stable key order, with a changes-only view."""
    previous, following = _index(old), _index(new)
    rows = []
    for key in sorted(previous.keys() | following.keys()):
        before, after = previous.get(key), following.get(key)
        relation = None
        # Presence cannot be inferred from bounds: entry checks have none.
        if key not in previous:
            operation = "ADDED"
        elif key not in following:
            operation = "REMOVED"
        elif key[0] == schema.ENTRY:
            operation = "UNCHANGED"
        else:
            relation = _relation(before, after)
            operation = "UNCHANGED" if relation == "EQUAL" else "CHANGED"
        rows.append(Row(*key, operation, relation, before, after))
    return Delta(tuple(rows))

# ==================================================================
#  PHASE 2 - FIRST WORKING TRACE (weeks 4-6)
# ==================================================================
"""Append-only aliases and query-time identity resolution."""
from .ingest import now


def _require_text(**fields):
    for name, value in fields.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{name} must be a non-empty string")


def add_sample(conn, sample_id, description):
    _require_text(sample_id=sample_id, description=description)
    with conn:
        conn.execute("INSERT INTO sample VALUES (?,?)", (sample_id, description))


def add_alias(conn, alias_id, sample_id, lab_group, local_label, evidence_ref,
              established_by, state="VERIFIED", supersedes=None):
    """A correction is a new row that supersedes an old one for the same label.

    An alias without evidence or an accountable author is not a mapping,
    so both are required to be non-empty.
    """
    _require_text(alias_id=alias_id, sample_id=sample_id, lab_group=lab_group,
                  local_label=local_label, evidence_ref=evidence_ref,
                  established_by=established_by)
    if state not in ("VERIFIED", "UNVERIFIED"):
        raise ValueError(f"unknown alias state: {state!r}")
    if supersedes:
        old = conn.execute("SELECT lab_group, local_label FROM sample_alias"
                           " WHERE alias_id = ?", (supersedes,)).fetchone()
        if old != (lab_group, local_label):
            raise ValueError("can only supersede an alias for the same lab and label")
    with conn:
        conn.execute("INSERT INTO sample_alias VALUES (?,?,?,?,?,?,?,?,?)",
                     (alias_id, sample_id, lab_group, local_label, evidence_ref,
                      established_by, state, supersedes, now()))


def resolve(conn, lab_group, local_label):
    rows = conn.execute(
        "SELECT alias_id, sample_id, evidence_ref, established_by FROM sample_alias"
        " WHERE lab_group = ? AND local_label = ? AND state = 'VERIFIED'"
        " AND alias_id NOT IN (SELECT supersedes FROM sample_alias"
        "                      WHERE supersedes IS NOT NULL)"
        " ORDER BY alias_id", (lab_group, local_label)).fetchall()
    samples = {r[1] for r in rows}
    state = {0: "UNRESOLVED", 1: "VERIFIED"}.get(len(samples), "CONFLICTED")
    return {"state": state,
            "sample_id": samples.pop() if state == "VERIFIED" else None,
            "evidence": [{"alias_id": a, "ref": ref, "by": by} for a, _, ref, by in rows]}

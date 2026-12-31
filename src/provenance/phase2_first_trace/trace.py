# ==================================================================
#  PHASE 2 - FIRST WORKING TRACE (weeks 4-6)
# ==================================================================
"""Backward lineage traversal. Read-only and deterministic.

Query-time checks (design plan §1, §5): every causal and contextual
file is re-hashed against the ledger, so altered or missing stored
bytes make the trace INCOMPLETE instead of silently COMPLETE, and a
damaged ledger (missing run, step or method version) is reported as
findings rather than crashing the query.
"""
import json

from .aliases import resolve
from .filestore import load_verified
from .statuses import assess


def _finding(rule, code, obj, severity):
    return {"rule_id": rule, "code": code, "object_id": obj, "severity": severity}


def _artifact(conn, aid):
    return conn.execute("SELECT kind, run_id, sha256 FROM artifact"
                        " WHERE artifact_id = ?", (aid,)).fetchone()


def _ids(conn, sql, *args):
    return [r[0] for r in conn.execute(sql, args)]


def trace(conn, store_root, target_id):
    if _artifact(conn, target_id) is None:
        return {"target_id": target_id, "trace_status": "NOT_FOUND"}
    state, arts, steps, findings = {}, {}, {}, []

    def visit(aid):
        if state.get(aid) == "ACTIVE":  # back edge = cycle
            findings.append(_finding("R-04", "CYCLE_DETECTED", aid, "BLOCK"))
            return
        if state.get(aid) == "DONE":  # shared or repeated parent
            return
        row = _artifact(conn, aid)
        if row is None:
            findings.append(_finding("R-01", "MISSING_PARENT", aid, "BLOCK"))
            state[aid] = "DONE"
            return
        state[aid], arts[aid] = "ACTIVE", row
        producer = conn.execute("SELECT step_id FROM step_outputs WHERE artifact_id = ?",
                                (aid,)).fetchone()
        if producer:
            sid = producer[0]
            parents = _ids(conn, "SELECT artifact_id FROM step_inputs WHERE step_id = ?"
                                 " ORDER BY artifact_id", sid)
            if not parents:
                findings.append(_finding("R-01", "MISSING_INPUTS", aid, "BLOCK"))
            for parent in parents:
                visit(parent)
            if sid not in steps:  # added after its parents: execution order
                step = conn.execute(
                    "SELECT method_version, parameters, status FROM processing_step"
                    " WHERE step_id = ? ORDER BY attempt DESC", (sid,)).fetchone()
                if step is None or step[2] != "SUCCEEDED":
                    findings.append(_finding("R-01", "MISSING_STEP", sid, "BLOCK"))
                    version, params = None, {}
                else:
                    version = step[0]
                    if not version:
                        findings.append(_finding("R-01", "MISSING_METHOD_VERSION",
                                                 sid, "BLOCK"))
                    try:
                        params = json.loads(step[1])
                    except ValueError:
                        findings.append(_finding("R-01", "INVALID_PARAMETERS",
                                                 sid, "BLOCK"))
                        params = {}
                steps[sid] = {
                    "step_id": sid, "method_version": version,
                    "parameters": params, "inputs": parents,
                    "outputs": _ids(conn, "SELECT artifact_id FROM step_outputs"
                                          " WHERE step_id = ? ORDER BY artifact_id", sid)}
        elif row[0] in ("DERIVED_DATA", "SUMMARY"):
            findings.append(_finding("R-01", "MISSING_PRODUCER", aid, "BLOCK"))
        state[aid] = "DONE"

    visit(target_id)

    runs, resolution, context = [], [], []
    for run_id in sorted({a[1] for a in arts.values() if a[1]}):
        row = conn.execute("SELECT * FROM run WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            findings.append(_finding("R-01", "MISSING_RUN", run_id, "BLOCK"))
            continue
        run = dict(zip(("run_id", "lab_group", "local_label", "instrument_id",
                        "protocol_ref", "acquisition_time", "tz_known"), row))
        run["tz_known"] = bool(run["tz_known"])
        runs.append(run)
        identity = resolve(conn, run["lab_group"], run["local_label"])
        resolution.append({"run_id": run_id, **identity})
        if identity["state"] != "VERIFIED":
            findings.append(_finding("R-02", f"IDENTITY_{identity['state']}", run_id, "REVIEW"))
        context += [a for a in _ids(conn, "SELECT artifact_id FROM artifact WHERE run_id = ?"
                                          " AND kind IN ('IMAGE','NOTE')", run_id)
                    if a not in arts]
    context = sorted(set(context))

    # Re-hash every file the trace points at, causal and contextual.
    verified = {}
    for aid in sorted(arts) + context:
        digest = arts[aid][2] if aid in arts else _artifact(conn, aid)[2]
        try:
            verified[aid] = load_verified(digest, store_root)
        except FileNotFoundError:
            findings.append(_finding("R-01", "STORED_FILE_MISSING", aid, "BLOCK"))
        except ValueError:
            findings.append(_finding("R-01", "STORED_FILE_ALTERED", aid, "BLOCK"))

    for obj in [r["run_id"] for r in runs] + list(arts) + list(steps):
        findings += [_finding(*r) for r in conn.execute(
            "SELECT rule_id, code, object_id, severity FROM quality_finding"
            " WHERE object_id = ? AND disposition = 'OPEN'", (obj,))]
    for aid in arts:
        if _ids(conn, "SELECT artifact_id FROM artifact WHERE supersedes = ?", aid):
            findings.append(_finding("R-06", "NEWER_INPUT_VERSION", aid, "REVIEW"))

    result = None
    if arts[target_id][0] == "SUMMARY" and target_id in verified:
        try:
            result = json.loads(verified[target_id])
            if not isinstance(result, dict):
                raise ValueError("summary is not a JSON object")
        except ValueError:
            findings.append(_finding("R-01", "INVALID_RESULT", target_id, "BLOCK"))
            result = None

    # One copy of each finding, in a stable order, however it was found.
    findings = [{"rule_id": rule, "code": code, "object_id": obj, "severity": sev}
                for rule, obj, code, sev in sorted(
                    {(f["rule_id"], f["object_id"], f["code"], f["severity"])
                     for f in findings})]
    # Broken lineage (R-01/R-04) is the only thing that makes a trace
    # incomplete; identity, data and version findings leave it COMPLETE.
    status = "INCOMPLETE" if any(f["rule_id"] in ("R-01", "R-04")
                                 for f in findings) else "COMPLETE"
    quality, usability = assess(findings)
    return {
        "target_id": target_id, "trace_status": status,
        "result": result,
        "sample_resolution": resolution, "runs": runs,
        "artifacts": [{"artifact_id": a, "kind": arts[a][0], "sha256": arts[a][2]}
                      for a in sorted(arts)],
        "steps": list(steps.values()), "contextual_references": context,
        "findings": findings, "measurement_quality": quality, "usability": usability}

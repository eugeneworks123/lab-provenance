# ==================================================================
#  PHASE 2 - FIRST WORKING TRACE (weeks 4-6)
# ==================================================================
"""The only way to write derived artifacts."""
import hashlib
import inspect
import json
import sqlite3

from .filestore import load_verified, store
from .ingest import now
from .methods import Input
from ..phase3_validation.rules import add_finding, unit_error  # [PHASE 3]

_EXTENSIONS = {"DERIVED_DATA": ".csv", "SUMMARY": ".json"}


def _code_hash(method):
    try:
        source = inspect.getsource(method.fn)
    except (OSError, TypeError):
        # Builtins, partials and callables defined interactively have no
        # retrievable source; record their identity instead of crashing.
        fn = method.fn
        source = f"{getattr(fn, '__module__', '?')}:" \
                 f"{getattr(fn, '__qualname__', type(fn).__name__)}"
    return hashlib.sha256(source.encode()).hexdigest()


def _log(conn, step_id, method, params, input_ids, status, error=None):
    attempt = conn.execute("SELECT COALESCE(MAX(attempt), 0) + 1 FROM processing_step"
                           " WHERE step_id = ?", (step_id,)).fetchone()[0]
    conn.execute("INSERT INTO processing_step VALUES (?,?,?,?,?,?,?,?,?,'WRAPPER')",
                 (step_id, attempt, method.version, _code_hash(method),
                  json.dumps(params), json.dumps(input_ids), status, error, now()))


def _refuse(conn, step_id, method, params, input_ids, status, error):
    with conn:
        _log(conn, step_id, method, params, input_ids, status, error)
        # [PHASE 3] keyed to the attempt, so it never taints a later successful trace
        attempt = conn.execute("SELECT MAX(attempt) FROM processing_step WHERE step_id = ?",
                               (step_id,)).fetchone()[0]
        rule = error[:4] if error.startswith("R-0") else "R-05"
        add_finding(conn, f"{step_id}#{attempt}", rule, f"STEP_{status}",
                    "BLOCK" if status == "BLOCKED" else "WARN", error)
    return {"status": status, "error": error, "published_outputs": []}


def _ancestors_or_self(conn, artifact_ids):
    """Every artifact the inputs already depend on, inputs included."""
    seen, queue = set(artifact_ids), list(artifact_ids)
    while queue:
        current = queue.pop()
        for (parent,) in conn.execute(
                "SELECT i.artifact_id FROM step_outputs o"
                " JOIN step_inputs i ON i.step_id = o.step_id"
                " WHERE o.artifact_id = ?", (current,)):
            if parent not in seen:
                seen.add(parent)
                queue.append(parent)
    return seen


def register_step(conn, store_root, step_id, method, input_ids, out_ids, params,
                  supersedes=None):
    """Run one processing step and publish its outputs, or publish nothing.

    `supersedes` optionally maps an output ID to the earlier version it
    replaces, so a recomputation continues the version chain (v2
    supersedes v1) instead of starting a second version-1 artifact.
    Parameters must be JSON-serializable: they are part of the record,
    and a step whose parameters cannot be recorded is not run at all.
    """
    input_ids, out_ids = list(input_ids), list(out_ids)
    supersedes = dict(supersedes or {})
    try:
        json.dumps(params)
        json.dumps(method.output_units)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"parameters must be JSON-serializable: {exc}") from None
    args = (conn, step_id, method, params, input_ids)

    def blocked(error):
        return _refuse(*args, "BLOCKED", error)

    if not isinstance(step_id, str) or not step_id.strip():
        raise ValueError("step_id must be a non-empty string")
    if any(not isinstance(a, str) or not a.strip() for a in input_ids + out_ids):
        return blocked("R-01: artifact IDs must be non-empty strings")
    if len(set(input_ids)) != len(input_ids) or len(set(out_ids)) != len(out_ids):
        return blocked("R-04: duplicate input or output artifact ID")
    if not out_ids:
        return blocked("R-01: no outputs requested")
    if method.output_kind not in _EXTENSIONS:
        return blocked(f"R-01: wrapper publishes derived artifacts only,"
                       f" not {method.output_kind!r}")
    if not callable(method.fn):
        return blocked("R-01: method is not callable")
    if set(supersedes) - set(out_ids):
        return blocked("R-01: supersedes names an artifact that is not an output")

    inputs, missing = {}, []
    try:
        for aid in input_ids:
            row = conn.execute("SELECT kind, run_id, sha256, units FROM artifact"
                               " WHERE artifact_id = ?", (aid,)).fetchone()
            if row is None:
                missing.append(aid)
            else:
                inputs[aid] = Input(row[0], row[1], load_verified(row[2], store_root),
                                    json.loads(row[3] or "{}"))
        if missing or not input_ids:
            return blocked(f"R-01: missing parent {missing}")
        if not isinstance(method.version, str) or not method.version:  # [PHASE 3]
            return blocked("R-01: missing method version")
        # R-04, checked before the method runs (design plan §3): an output
        # may not reuse an existing ID or close a cycle in the lineage.
        if set(out_ids) & _ancestors_or_self(conn, input_ids):
            return blocked("R-04: output would create a cycle")
        reused = [a for a in out_ids if conn.execute(
            "SELECT 1 FROM artifact WHERE artifact_id = ?", (a,)).fetchone()]
        if reused:
            return blocked(f"R-04: artifact ID already used: {reused}")
        versions = {}
        for aid, old_id in supersedes.items():
            old = conn.execute("SELECT kind, run_id, version FROM artifact"
                               " WHERE artifact_id = ?", (old_id,)).fetchone()
            if old is None:
                return blocked(f"R-01: no artifact to supersede: {old_id}")
            if old[0] != method.output_kind:
                return blocked(f"R-04: {old_id} is a different kind")
            if conn.execute("SELECT 1 FROM artifact WHERE supersedes = ?",
                            (old_id,)).fetchone():
                return blocked(f"R-04: {old_id} already has a newer version")
            versions[aid] = (old[2] + 1, old_id, old[1])
        runs = {i.run_id for i in inputs.values()}
        run_id = runs.pop() if len(runs) == 1 else None
        for _, old_id, old_run in versions.values():
            if run_id is not None and old_run is not None and old_run != run_id:
                return blocked(f"R-04: {old_id} belongs to a different run")
        problem = unit_error(inputs, method, params)  # [PHASE 3]
        if problem:
            return blocked(problem)
        payloads = method.fn(inputs, params)
        if not isinstance(payloads, (list, tuple)) or len(payloads) != len(out_ids):
            raise ValueError("wrong number of outputs")
        if any(not isinstance(p, (bytes, bytearray)) for p in payloads):
            raise ValueError("method outputs must be bytes")
        payloads = [bytes(p) for p in payloads]
    except Exception as exc:
        return _refuse(*args, "FAILED", f"{type(exc).__name__}: {exc}")

    try:
        with conn:  # all or nothing
            _log(*args, "SUCCEEDED")
            for aid, data in zip(out_ids, payloads):
                version, old_id = versions.get(aid, (1, None))[:2]
                conn.execute(
                    "INSERT INTO artifact VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (aid, method.output_kind, run_id, store(data, store_root),
                     aid + _EXTENSIONS[method.output_kind], f"step:{step_id}",
                     json.dumps(method.output_units) if method.output_units else None,
                     version, old_id, now()))
                conn.execute("INSERT INTO step_outputs VALUES (?,?)", (step_id, aid))
            for aid in input_ids:
                conn.execute("INSERT INTO step_inputs VALUES (?,?,'data')", (step_id, aid))
    except sqlite3.IntegrityError as exc:  # reused artifact ID or step ID
        return blocked(f"R-04: {exc}")
    except (OSError, ValueError) as exc:  # e.g. the file store is altered
        return _refuse(*args, "FAILED", f"{type(exc).__name__}: {exc}")
    return {"status": "SUCCEEDED", "published_outputs": list(out_ids)}

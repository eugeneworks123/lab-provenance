# ==================================================================
#  PHASE 3 - VALIDATION AND FAILURES (weeks 7-9)
# ==================================================================
"""Validation rules. Phase 2 code calls these at lines marked [PHASE 3].

R-01 and R-04 traversal checks live in trace.py; R-06 is computed there too.
"""
import csv
import io
import json
import math

from ..phase2_first_trace.aliases import resolve

METRICS = ("count", "min", "max", "mean")


def unit_error(inputs, method, params):
    """R-03: return a message if the units do not allow this calculation.

    Also rejects parameters the method would not faithfully record:
    an unsupported unit conversion (R-03) or unknown summary metrics (R-01).
    """
    if not isinstance(method.version, str) or not method.version:
        return "R-01: missing method version"
    if not isinstance(params, dict):
        return "R-01: parameters must be an object"
    if method.version.startswith("normalize_current"):
        factor = params.get("factor")
        if (params.get("from"), params.get("to")) != ("mA", "A") or \
                not isinstance(factor, (int, float)) or isinstance(factor, bool) \
                or factor != 0.001:
            return f"R-03: unsupported current conversion: {params!r}"
    if method.version.startswith("descriptive_summary"):
        metrics = params.get("metrics", list(METRICS))
        if not isinstance(metrics, list) or not metrics or \
                any(m not in METRICS for m in metrics):
            return f"R-01: unsupported summary metrics: {metrics!r}"
    for i in inputs.values():
        if method.version.startswith("normalize_current") and i.kind == "METADATA":
            units = json.loads(i.data.decode("utf-8-sig")).get("units", {})
            wanted = {"t": "s", "voltage": "V", "current": "mA"}
        elif method.version.startswith("normalize_current") and i.kind == "RAW_DATA" \
                and i.units:
            # The artifact record and the metadata must agree; if they
            # disagree, neither one gets to authorize the conversion.
            units, wanted = i.units, {"t": "s", "voltage": "V", "current": "mA"}
        elif method.version.startswith("descriptive_summary") and i.kind == "DERIVED_DATA":
            units, wanted = i.units, {"voltage": "V", "current": "A"}
        else:
            continue
        if not isinstance(units, dict):
            return f"R-03: units are not an object: {units!r}"
        for name, unit in wanted.items():
            if units.get(name) != unit:
                return f"R-03: {name} unit is {units.get(name)!r}, expected {unit!r}"
    return None


def measurement_codes(data: bytes):
    """R-05: problems in a raw CSV. The data is reported, never repaired.

    Bad values are a finding, not a reason to refuse the file: the raw
    bytes are ingested as-is and the trace carries the warning.
    """
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")))
    rows = list(reader)
    codes = []
    if not rows:
        codes.append("EMPTY_DATA")
    if any(not (r.get(c) or "").strip() for r in rows for c in ("t", "voltage", "current")):
        codes.append("MISSING_VALUE")
    times, invalid = [], False
    for r in rows:
        for c in ("t", "voltage", "current"):
            text = (r.get(c) or "").strip()
            if not text:
                continue
            try:
                value = float(text)
            except ValueError:
                invalid = True
                continue
            if not math.isfinite(value):  # NaN / inf are not measurements
                invalid = True
            elif c == "t":
                times.append(value)
    if invalid:
        codes.append("INVALID_VALUE")
    if any(later <= earlier for earlier, later in zip(times, times[1:])):
        codes.append("NON_MONOTONIC_TIME")
    return codes


def add_finding(conn, object_id, rule_id, code, severity, evidence):
    conn.execute("INSERT INTO quality_finding (object_id, rule_id, rule_version, code,"
                 " severity, evidence) VALUES (?,?,'1',?,?,?)",
                 (object_id, rule_id, code, severity, evidence))


def require_same_sample(conn, run_a, run_b):
    """R-02: gate for any cross-run or cross-lab comparison."""
    found = []
    for run_id in (run_a, run_b):
        row = conn.execute("SELECT lab_group, local_label FROM run WHERE run_id = ?",
                           (run_id,)).fetchone()
        if row is None:
            raise ValueError(f"unknown run: {run_id}")
        identity = resolve(conn, *row)
        if identity["state"] != "VERIFIED":
            raise ValueError(f"R-02: {run_id} identity is {identity['state']}")
        found.append(identity["sample_id"])
    if found[0] != found[1]:
        raise ValueError("R-02: runs belong to different samples")
    return found[0]

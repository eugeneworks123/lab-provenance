# ==================================================================
#  PHASE 2 - FIRST WORKING TRACE (weeks 4-6)
# ==================================================================
"""The two processing steps: P1 normalize current, P2 descriptive summary.

A method receives {artifact_id: Input} and returns a list of output bytes.
"""
import csv
import io
import json
import math
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation


@dataclass(frozen=True)
class Input:
    kind: str
    run_id: str
    data: bytes
    units: dict = None  # [PHASE 3]


@dataclass(frozen=True)
class Method:
    version: str
    output_kind: str
    output_units: dict
    fn: object


def _only(inputs, kind):
    found = [i for i in inputs.values() if i.kind == kind]
    if len(found) != 1:
        raise ValueError(f"expected exactly one {kind} input")
    return found[0]


def _finite_float(text, column):
    try:
        value = float(text)
    except ValueError:
        raise ValueError(f"{column} value is not a number: {text!r}") from None
    if not math.isfinite(value):
        raise ValueError(f"{column} value is not finite: {text!r}")
    return value


def _normalize(inputs, params):
    raw, meta_in = _only(inputs, "RAW_DATA"), _only(inputs, "METADATA")
    meta = json.loads(meta_in.data.decode("utf-8-sig"))
    if not raw.run_id == meta_in.run_id == meta["run_id"]:
        raise ValueError("metadata belongs to a different run")
    unit = meta["units"]["current"]
    if unit != params["from"] or (unit, params["to"], params["factor"]) != ("mA", "A", 0.001):
        raise ValueError(f"unsupported current unit or conversion: {unit!r}")
    if meta["units"]["t"] != "s" or meta["units"]["voltage"] != "V":
        raise ValueError("time must be in s and voltage in V")
    out = ["t_s,voltage_V,current_raw,current_unit_raw,current_A"]
    for r in csv.DictReader(io.StringIO(raw.data.decode("utf-8-sig"))):
        # [PHASE 3] blank values stay blank (R-05); text that is not a
        # finite number fails the step and publishes nothing.
        cells = {c: (r.get(c) or "").strip() for c in ("t", "voltage", "current")}
        t = str(_finite_float(cells["t"], "t")) if cells["t"] else ""
        volts = str(_finite_float(cells["voltage"], "voltage")) if cells["voltage"] else ""
        current = cells["current"]
        if current:
            _finite_float(current, "current")  # reject NaN / inf / text
            try:
                amps = f'{Decimal(current) * Decimal(str(params["factor"])):.6f}'
            except InvalidOperation:
                raise ValueError(f"current value is not a number: {current!r}") from None
        else:
            amps = ""
        out.append(f'{t},{volts},{current},{unit},{amps}')
    return [("\n".join(out) + "\n").encode()]


def _summarize(inputs, params):
    # The recorded parameters must describe what was actually computed,
    # so the metrics list is honored rather than merely logged.
    metrics = params.get("metrics", ["count", "min", "max", "mean"])
    if not isinstance(metrics, list) or not metrics or \
            any(m not in ("count", "min", "max", "mean") for m in metrics):
        raise ValueError(f"unsupported summary metrics: {metrics!r}")
    text = _only(inputs, "DERIVED_DATA").data.decode("utf-8-sig")
    rows = list(csv.DictReader(io.StringIO(text)))
    summary = {"count": len(rows)} if "count" in metrics else {}
    for column in ("current_A", "voltage_V"):
        values = []
        for r in rows:
            cell = (r.get(column) or "").strip()
            if not cell:
                continue
            try:
                value = Decimal(cell)
            except InvalidOperation:
                raise ValueError(f"{column} value is not a number: {cell!r}") from None
            if not value.is_finite():
                raise ValueError(f"{column} value is not finite: {cell!r}")
            values.append(value)
        if not values:
            raise ValueError(f"no usable values in {column}")
        if len(values) < len(rows):  # [PHASE 3] say what was left out
            summary.setdefault("excluded_missing", {})[column] = len(rows) - len(values)
        stats = {"min": float(min(values)), "max": float(max(values)),
                 "mean": float(sum(values) / len(values))}
        summary[column] = {m: stats[m] for m in metrics if m in stats}
    # allow_nan=False: a summary must be strict JSON, never NaN/Infinity.
    return [(json.dumps(summary, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()]


NORMALIZE = Method("normalize_current@1.0.0", "DERIVED_DATA",
                   {"t": "s", "voltage": "V", "current": "A"}, _normalize)
SUMMARIZE = Method("descriptive_summary@1.0.0", "SUMMARY",
                   {"voltage": "V", "current": "A"}, _summarize)

P1_PARAMS = {"from": "mA", "to": "A", "factor": 0.001}
P2_PARAMS = {"metrics": ["count", "min", "max", "mean"]}

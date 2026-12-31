# ==================================================================
#  PHASE 2 - FIRST WORKING TRACE (weeks 4-6)
# ==================================================================
"""Register original files without changing them."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .filestore import store


def now():
    return datetime.now(timezone.utc).isoformat()


def _check_supersedes(conn, kind, run_id, version, supersedes):
    """A new version continues one linear chain: same kind and run,
    version exactly one higher, and the old version not already replaced."""
    old = conn.execute("SELECT kind, run_id, version FROM artifact"
                       " WHERE artifact_id = ?", (supersedes,)).fetchone()
    if old is None:
        raise ValueError(f"R-01: no artifact to supersede: {supersedes}")
    if old[0] != kind or old[1] != run_id:
        raise ValueError(f"R-04: {supersedes} is a different kind or run")
    if version != old[2] + 1:
        raise ValueError(f"R-04: version must be {old[2] + 1} to supersede {supersedes}")
    if conn.execute("SELECT 1 FROM artifact WHERE supersedes = ?",
                    (supersedes,)).fetchone():
        raise ValueError(f"R-04: {supersedes} already has a newer version")


def ingest_artifact(conn, path, store_root, kind, run_id, units=None,
                    version=1, supersedes=None):
    """IDs come from file names and are never reused. Caller commits."""
    from ..phase3_validation.rules import add_finding, measurement_codes  # [PHASE 3]
    path = Path(path)
    if units is not None and not isinstance(units, dict):
        raise ValueError("units must be a dict or None")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise ValueError("version must be a positive integer")
    if conn.execute("SELECT 1 FROM artifact WHERE artifact_id = ?", (path.stem,)).fetchone():
        raise ValueError(f"R-04: artifact ID already used: {path.stem}")
    if supersedes is not None:
        _check_supersedes(conn, kind, run_id, version, supersedes)
    data = path.read_bytes()
    conn.execute(
        "INSERT INTO artifact VALUES (?,?,?,?,?,?,?,?,?,?)",
        (path.stem, kind, run_id, store(data, store_root), path.name,
         str(path.resolve()), json.dumps(units) if units else None,
         version, supersedes, now()))
    if kind == "RAW_DATA":  # [PHASE 3] R-05: warn and continue
        for code in measurement_codes(data):
            add_finding(conn, path.stem, "R-05", code, "REVIEW", path.name)
    return path.stem


def _log_rejected(conn, name, exc):
    """Record a refused import after its transaction has rolled back."""
    text = str(exc)
    if isinstance(exc, sqlite3.IntegrityError):
        rule = "R-04"
    elif text.startswith("R-0") and len(text) > 3:
        rule = text[:4]
    else:
        rule = "R-05"
    with conn:
        conn.execute(
            "INSERT INTO quality_finding (object_id, rule_id, rule_version, code,"
            " severity, evidence) VALUES (?,?,'1','IMPORT_REJECTED','BLOCK',?)",
            (f"import:{name}", rule, f"{type(exc).__name__}: {exc}"))


REJECTABLE = (ValueError, KeyError, TypeError, OSError, StopIteration, sqlite3.Error)


def ingest_run(conn, run_dir, store_root):
    try:
        return _ingest_run(conn, run_dir, store_root)
    except REJECTABLE as exc:
        _log_rejected(conn, Path(run_dir).name, exc)
        raise


def ingest_correction(conn, path, store_root, old_id):
    """Add a new version of a raw file. The old one is left untouched."""
    try:
        old = conn.execute("SELECT run_id, version, units FROM artifact"
                           " WHERE artifact_id = ? AND kind = 'RAW_DATA'", (old_id,)).fetchone()
        if old is None:
            raise ValueError(f"no raw file to supersede: {old_id}")
        with conn:
            return ingest_artifact(conn, path, store_root, "RAW_DATA", old[0],
                                   units=json.loads(old[2]) if old[2] else None,
                                   version=old[1] + 1, supersedes=old_id)
    except REJECTABLE as exc:
        _log_rejected(conn, Path(path).name, exc)
        raise


def _one(run_dir, pattern):
    """Exactly one file per role. Picking the first glob match would make
    ingestion depend on filesystem order when a folder holds two raw files."""
    matches = sorted(run_dir.glob(pattern))
    if len(matches) != 1:
        raise ValueError(f"expected exactly one {pattern} in {run_dir.name},"
                         f" found {len(matches)}")
    return matches[0]


def _ingest_run(conn, run_dir, store_root):
    """Ingest one run folder (CSV, metadata, note, image) in one transaction."""
    run_dir = Path(run_dir)
    meta_path = _one(run_dir, "metadata_*.json")
    # utf-8-sig: lab exports often carry a BOM. Stored bytes stay untouched.
    meta = json.loads(meta_path.read_text(encoding="utf-8-sig"))
    if not isinstance(meta, dict):
        raise ValueError("metadata must be a JSON object")
    for field in ("run_id", "lab_group", "local_label", "instrument_id"):
        if not isinstance(meta.get(field), str) or not meta[field].strip():
            raise ValueError(f"metadata field {field!r} must be a non-empty string")
    if not isinstance(meta.get("units", {}), dict):
        raise ValueError("metadata units must be an object")
    if meta.get("protocol_ref") is not None and not isinstance(meta["protocol_ref"], str):
        raise ValueError("metadata protocol_ref must be a string or null")
    run_id, when = meta["run_id"], meta.get("acquisition_time")
    if when is not None and not isinstance(when, str):
        raise ValueError("metadata acquisition_time must be a string or null")
    tz_known = bool(when) and datetime.fromisoformat(when).tzinfo is not None
    files = {kind: _one(run_dir, pattern) for pattern, kind in
             (("raw_*.csv", "RAW_DATA"), ("note_*.txt", "NOTE"),
              ("image_*.jpg", "IMAGE"))}
    files["METADATA"] = meta_path
    with conn:
        conn.execute("INSERT INTO run VALUES (?,?,?,?,?,?,?)",
                     (run_id, meta["lab_group"], meta["local_label"], meta["instrument_id"],
                      meta.get("protocol_ref"), when, int(tz_known)))
        for kind in ("RAW_DATA", "METADATA", "NOTE", "IMAGE"):
            ingest_artifact(conn, files[kind], store_root, kind, run_id,
                            units=meta.get("units") if kind == "RAW_DATA" else None)
        if not tz_known:
            code = "MISSING_TIMEZONE" if when else "MISSING_ACQUISITION_TIME"
            conn.execute(
                "INSERT INTO quality_finding (object_id, rule_id, rule_version, code,"
                " severity, evidence) VALUES (?,'R-05','1',?,'WARN',?)",
                (run_id, code, f"acquisition_time={when!r}"))
    return run_id

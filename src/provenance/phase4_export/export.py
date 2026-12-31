# ==================================================================
#  PHASE 4 - EXPORT, REVERSE QUERY, COMMAND LINE (weeks 10-12)
# ==================================================================
"""Portable bundle: the trace plus every file it refers to."""
import shutil
import uuid
from pathlib import Path

from ..phase1_foundation.canonical import canonical_json
from ..phase2_first_trace.filestore import load_verified
from ..phase2_first_trace.trace import trace


def export_bundle(conn, store_root, target_id, out_dir):
    """Write the bundle all-or-nothing.

    Every file is verified before anything is written, and the bundle is
    assembled in a temporary folder that is renamed into place, so a
    failed export never leaves a half-written folder that then blocks
    the retry with "not empty".
    """
    result = trace(conn, store_root, target_id)
    if result["trace_status"] == "NOT_FOUND":
        raise ValueError(f"unknown target: {target_id}")
    out = Path(out_dir)
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError(f"export folder is not empty: {out}")
    wanted = [a["artifact_id"] for a in result["artifacts"]] + \
        result["contextual_references"]
    manifest, payloads = {}, {}
    for aid in sorted(set(wanted)):
        row = conn.execute(
            "SELECT kind, run_id, sha256, original_filename, version, supersedes"
            " FROM artifact WHERE artifact_id = ?", (aid,)).fetchone()
        kind, run_id, digest, name, version, supersedes = row
        payloads[digest] = load_verified(digest, store_root)
        manifest[aid] = {"kind": kind, "run_id": run_id, "sha256": digest,
                         "original_filename": name, "version": version,
                         "supersedes": supersedes}
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.parent / f".{out.name}.tmp-{uuid.uuid4().hex}"
    try:
        (tmp / "files").mkdir(parents=True)
        for digest, data in payloads.items():
            (tmp / "files" / digest).write_bytes(data)
        (tmp / "trace.json").write_bytes(canonical_json(result).encode())
        (tmp / "manifest.json").write_bytes(canonical_json(manifest).encode())
        if out.exists():
            out.rmdir()  # known empty, checked above
        tmp.rename(out)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return out

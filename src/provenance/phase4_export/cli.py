# ==================================================================
#  PHASE 4 - EXPORT, REVERSE QUERY, COMMAND LINE (weeks 10-12)
# ==================================================================
"""Command-line tool. Run `provenance --help`."""
import argparse
import json
import re
import sqlite3
import sys
from pathlib import Path

from ..phase1_foundation.canonical import canonical_json
from ..phase1_foundation.db import connect, init_db
from ..phase2_first_trace.aliases import add_alias, add_sample
from ..phase2_first_trace.ingest import ingest_correction, ingest_run
from ..phase2_first_trace.methods import NORMALIZE, P1_PARAMS, P2_PARAMS, SUMMARIZE
from ..phase2_first_trace.register import register_step
from ..phase2_first_trace.trace import trace
from .affected import affected_by
from .export import export_bundle


def build_parser():
    p = argparse.ArgumentParser(prog="provenance", description="Lab data provenance.")
    p.add_argument("--workspace", default=".provenance", help="folder for database and files")
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("init", help="create an empty workspace")
    c.add_argument("--aliases", help="JSON file of samples and aliases")
    c = sub.add_parser("ingest", help="ingest one run folder")
    c.add_argument("run_dir")
    c = sub.add_parser("process", help="run P1 and P2 for a run")
    c.add_argument("run_id", help="for example R007")
    c.add_argument("--version", type=int, default=1, help="raw file version")
    c = sub.add_parser("correct", help="add a corrected raw CSV")
    c.add_argument("csv")
    c.add_argument("--supersedes", required=True)
    for name, text in (("trace", "where did a result come from?"),
                       ("affected-by", "what depends on a file?")):
        sub.add_parser(name, help=text).add_argument("artifact_id")
    c = sub.add_parser("export", help="write a portable bundle")
    c.add_argument("artifact_id")
    c.add_argument("out_dir")
    return p


def show(obj):
    print(canonical_json(obj), end="")


def _init(ws, db, aliases):
    if db.exists():
        raise ValueError(f"workspace already exists: {ws}")
    ref = json.loads(Path(aliases).read_text(encoding="utf-8-sig")) if aliases else {}
    if not isinstance(ref, dict):
        raise ValueError("aliases file must be a JSON object")
    ws.mkdir(parents=True, exist_ok=True)
    conn = None
    try:
        conn = init_db(db)
        for sample in ref.get("samples", []):
            add_sample(conn, **sample)
        for alias in ref.get("aliases", []):
            add_alias(conn, **alias)
    except BaseException:
        # A half-created workspace would block every retry with
        # "already exists"; remove it so init can simply be rerun.
        if conn is not None:
            conn.close()
        db.unlink(missing_ok=True)
        try:
            ws.rmdir()
        except OSError:
            pass
        raise
    conn.close()
    print(f"created {ws}")
    return 0


def run(args):
    ws = Path(args.workspace)
    db, store = ws / "ledger.db", ws / "store"
    if args.command == "init":
        return _init(ws, db, args.aliases)
    if not db.exists():
        raise ValueError("no workspace here; run `provenance init` first")
    conn = connect(db)
    try:
        if args.command == "ingest":
            print("ingested", ingest_run(conn, args.run_dir, store))
        elif args.command == "correct":
            old = conn.execute("SELECT version FROM artifact WHERE artifact_id = ?",
                               (args.supersedes,)).fetchone()
            if old is not None and re.search(r"_v\d+\Z", args.supersedes):
                expected = re.sub(r"_v\d+\Z", f"_v{old[0] + 1}", args.supersedes)
                if Path(args.csv).stem != expected:
                    raise ValueError(f"rename the corrected file to {expected}.csv"
                                     " so `process --version` can find it")
            print("ingested", ingest_correction(conn, args.csv, store, args.supersedes))
        elif args.command == "process":
            match = re.fullmatch(r"R?(\d+)", args.run_id)
            if not match or args.version < 1:
                raise ValueError("expected a run like R007 and a version of 1 or more")
            n, v = match.group(1).zfill(3), args.version
            if conn.execute("SELECT 1 FROM run WHERE run_id = ?",
                            (f"R{n}",)).fetchone() is None:
                raise ValueError(f"unknown run R{n}; ingest it first")
            steps = (("P1", NORMALIZE, [f"metadata_{n}_v1", f"raw_{n}_v{v}"],
                      "normalized", P1_PARAMS),
                     ("P2", SUMMARIZE, [f"normalized_{n}_v{v}"], "summary", P2_PARAMS))
            for step, method, inputs, out, params in steps:
                # A recomputation supersedes the previous version's output,
                # continuing the chain instead of forking version 1 again.
                supersedes = {f"{out}_{n}_v{v}": f"{out}_{n}_v{v - 1}"} if v > 1 else None
                result = register_step(conn, store, f"{step}_{n}_v{v}", method, inputs,
                                       [f"{out}_{n}_v{v}"], params,
                                       supersedes=supersedes)
                show(result)
                if result["status"] != "SUCCEEDED":
                    return 1
        elif args.command == "trace":
            result = trace(conn, store, args.artifact_id)
            show(result)
            return 1 if result["trace_status"] == "NOT_FOUND" else 0
        elif args.command == "affected-by":
            result = affected_by(conn, args.artifact_id)
            show(result)
            return 1 if result["status"] == "NOT_FOUND" else 0
        elif args.command == "export":
            print("wrote", export_bundle(conn, store, args.artifact_id, args.out_dir))
        return 0
    finally:
        conn.close()


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except (ValueError, KeyError, TypeError, OSError, StopIteration,
            sqlite3.Error) as exc:
        print(f"error: {exc or type(exc).__name__}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())

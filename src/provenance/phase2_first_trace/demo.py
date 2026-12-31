# ==================================================================
#  PHASE 2 - FIRST WORKING TRACE (weeks 4-6)
# ==================================================================
"""Run R007 end to end and print its trace:  python -m provenance.phase2_first_trace.demo"""
import json
import tempfile
from pathlib import Path

from ..phase1_foundation.canonical import canonical_json
from ..phase1_foundation.db import init_db
from .aliases import add_alias, add_sample
from .ingest import ingest_run
from .methods import NORMALIZE, P1_PARAMS, P2_PARAMS, SUMMARIZE
from .register import register_step
from .trace import trace

FIXTURES = Path(__file__).resolve().parents[3] / "fixtures"


def build_r007(store_root, skip_alias=()):
    conn = init_db()
    ref = json.loads((FIXTURES / "aliases.json").read_text(encoding="utf-8"))
    for s in ref["samples"]:
        add_sample(conn, **s)
    for a in ref["aliases"]:
        if a["alias_id"] not in skip_alias:
            add_alias(conn, **a)
    ingest_run(conn, FIXTURES / "runs" / "R007", store_root)
    for args in (("P1_007_v1", NORMALIZE, ["metadata_007_v1", "raw_007_v1"],
                  ["normalized_007_v1"], P1_PARAMS),
                 ("P2_007_v1", SUMMARIZE, ["normalized_007_v1"],
                  ["summary_007_v1"], P2_PARAMS)):
        result = register_step(conn, store_root, *args)
        if result["status"] != "SUCCEEDED":
            raise RuntimeError(result["error"])
    return conn


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root:
        print(canonical_json(trace(build_r007(root), root, "summary_007_v1")))

# ==================================================================
#  PHASE 2 - FIRST WORKING TRACE (weeks 4-6)
# ==================================================================
import json
import sqlite3
from pathlib import Path

import pytest

from provenance.phase1_foundation.canonical import canonical_json
from provenance.phase2_first_trace.aliases import resolve, add_alias, add_sample
from provenance.phase2_first_trace.demo import FIXTURES, build_r007
from provenance.phase2_first_trace.filestore import load_verified, store
from provenance.phase2_first_trace.ingest import ingest_artifact, ingest_run
from provenance.phase2_first_trace.methods import NORMALIZE, P1_PARAMS, SUMMARIZE, P2_PARAMS
from provenance.phase2_first_trace.register import register_step
from provenance.phase2_first_trace.trace import trace


def expected(name):
    return canonical_json(json.loads((FIXTURES / "expected" / f"{name}.json").read_text()))


def got(conn, root, target="summary_007_v1"):
    return canonical_json(trace(conn, root, target))


def test_T01_normal_trace_matches_answer_key(tmp_path):
    conn = build_r007(tmp_path)
    assert all(got(conn, tmp_path) == expected("trace_T01") for _ in range(10))


def test_T02_missing_alias(tmp_path):
    conn = build_r007(tmp_path, skip_alias=("AL-001",))
    ingest_run(conn, FIXTURES / "runs" / "R008", tmp_path)  # other lab, same SC-07 label
    assert got(conn, tmp_path) == expected("trace_T02")
    assert resolve(conn, "GroupB", "SC-07")["state"] == "UNRESOLVED"


def test_T03_missing_parent_and_unknown_target(tmp_path):
    conn = build_r007(tmp_path)
    assert got(conn, tmp_path, "summary_999_v1") == expected("trace_T03b")
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")  # deliberately corrupt a test copy
    conn.execute("DELETE FROM artifact WHERE artifact_id = 'metadata_007_v1'")
    assert got(conn, tmp_path) == expected("trace_T03a")


def test_T05_newer_input_version(tmp_path):
    conn = build_r007(tmp_path)
    with conn:
        ingest_artifact(conn, FIXTURES / "variants" / "raw_007_v2.csv", tmp_path,
                        "RAW_DATA", "R007", version=2, supersedes="raw_007_v1")
    assert got(conn, tmp_path) == expected("trace_T05")


def test_reused_output_id_publishes_nothing(tmp_path):
    conn = build_r007(tmp_path)
    r = register_step(conn, tmp_path, "P2_other", SUMMARIZE, ["normalized_007_v1"],
                      ["summary_007_v1"], P2_PARAMS)
    assert r["status"] == "BLOCKED" and r["published_outputs"] == []
    assert got(conn, tmp_path) == expected("trace_T01")


@pytest.mark.parametrize("run", ["003"])  # unknown unit
def test_bad_input_publishes_nothing(tmp_path, run):
    conn = build_r007(tmp_path)
    ingest_run(conn, FIXTURES / "runs" / f"R{run}", tmp_path)
    r = register_step(conn, tmp_path, f"P1_{run}_v1", NORMALIZE,
                      [f"metadata_{run}_v1", f"raw_{run}_v1"], [f"normalized_{run}_v1"], P1_PARAMS)
    assert r["status"] == "BLOCKED"
    assert trace(conn, tmp_path, f"normalized_{run}_v1")["trace_status"] == "NOT_FOUND"


def test_conflicting_and_superseded_aliases(tmp_path):
    conn = build_r007(tmp_path)
    add_sample(conn, "SAMPLE-X", "other")
    add_alias(conn, "AL-9", "SAMPLE-X", "GroupA", "SC-07", "ref", "me")
    assert resolve(conn, "GroupA", "SC-07")["state"] == "CONFLICTED"
    add_alias(conn, "AL-10", "SAMPLE-X", "GroupA", "SC-07", "ref", "me",
              state="UNVERIFIED", supersedes="AL-9")
    assert resolve(conn, "GroupA", "SC-07")["sample_id"] == "SAMPLE-007"


def test_altered_stored_file_is_detected(tmp_path):
    digest = store(b"abc", tmp_path)
    (tmp_path / digest).write_bytes(b"abd")
    with pytest.raises(ValueError):
        load_verified(digest, tmp_path)

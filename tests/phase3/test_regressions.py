# ==================================================================
#  PHASE 3 - VALIDATION AND FAILURES (weeks 7-9)
# ==================================================================
"""Regression tests from the review against the design plan.

Each test pins a case the plan calls for (query-time hash checks,
cycle rejection before execution, linear version chains, finite
measurements) that the first implementation handled incorrectly.
"""
import json
import shutil

import pytest

from provenance.phase2_first_trace.aliases import add_alias, add_sample
from provenance.phase2_first_trace.demo import FIXTURES, build_r007
from provenance.phase2_first_trace.filestore import load_verified, store
from provenance.phase2_first_trace.ingest import ingest_correction, ingest_run
from provenance.phase2_first_trace.methods import (
    NORMALIZE, P1_PARAMS, P2_PARAMS, SUMMARIZE, Method)
from provenance.phase2_first_trace.register import register_step
from provenance.phase2_first_trace.trace import trace
from provenance.phase3_validation.rules import measurement_codes


def codes(result):
    return {f["code"] for f in result["findings"]}


def digest_of(conn, artifact_id):
    return conn.execute("SELECT sha256 FROM artifact WHERE artifact_id = ?",
                        (artifact_id,)).fetchone()[0]


@pytest.mark.parametrize("artifact_id", ["raw_007_v1", "summary_007_v1",
                                         "image_007_v1"])
def test_altered_stored_file_makes_trace_incomplete(tmp_path, artifact_id):
    conn = build_r007(tmp_path)
    (tmp_path / digest_of(conn, artifact_id)).write_bytes(b"tampered")
    t = trace(conn, tmp_path, "summary_007_v1")  # reports, does not crash
    assert t["trace_status"] == "INCOMPLETE"
    assert "STORED_FILE_ALTERED" in codes(t)
    assert t["usability"]["within_run_summary"] == "BLOCKED"
    if artifact_id == "summary_007_v1":
        assert t["result"] is None


def test_missing_stored_file_makes_trace_incomplete(tmp_path):
    conn = build_r007(tmp_path)
    (tmp_path / digest_of(conn, "normalized_007_v1")).unlink()
    t = trace(conn, tmp_path, "summary_007_v1")
    assert t["trace_status"] == "INCOMPLETE"
    assert "STORED_FILE_MISSING" in codes(t)


def test_store_refuses_to_claim_tampered_bytes(tmp_path):
    digest = store(b"abc", tmp_path)
    (tmp_path / digest).write_bytes(b"abd")
    with pytest.raises(ValueError, match="altered"):
        store(b"abc", tmp_path)
    with pytest.raises(ValueError, match="invalid"):
        load_verified("../../etc/passwd", tmp_path)


def test_missing_run_and_step_are_findings_not_crashes(tmp_path):
    conn = build_r007(tmp_path)
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")  # deliberately corrupt a test copy
    conn.execute("DELETE FROM run WHERE run_id = 'R007'")
    conn.execute("DELETE FROM processing_step WHERE step_id = 'P1_007_v1'")
    t = trace(conn, tmp_path, "summary_007_v1")
    assert t["trace_status"] == "INCOMPLETE"
    assert {"MISSING_RUN", "MISSING_STEP"} <= codes(t)


def test_cycle_is_blocked_before_the_method_runs(tmp_path):
    conn = build_r007(tmp_path)
    ran = []
    method = Method("join@1", "SUMMARY", {},
                    lambda inputs, params: ran.append(1) or [b"{}"])
    r = register_step(conn, tmp_path, "CYC", method,
                      ["summary_007_v1"], ["raw_007_v1"], {})
    assert r["status"] == "BLOCKED" and r["error"].startswith("R-04")
    assert ran == []  # design plan §3: check first, never execute


@pytest.mark.parametrize("inputs,outputs", [
    (["normalized_007_v1", "normalized_007_v1"], ["s_dup"]),
    (["normalized_007_v1"], ["s_dup", "s_dup"]),
    (["normalized_007_v1"], []),
    (["normalized_007_v1"], ["summary_007_v1"]),  # reused ID
])
def test_duplicate_empty_and_reused_outputs_blocked(tmp_path, inputs, outputs):
    conn = build_r007(tmp_path)
    r = register_step(conn, tmp_path, "BAD", SUMMARIZE, inputs, outputs, P2_PARAMS)
    assert r["status"] == "BLOCKED" and r["published_outputs"] == []


def test_non_bytes_output_fails_without_publishing(tmp_path):
    conn = build_r007(tmp_path)
    method = Method("text@1", "SUMMARY", {}, lambda inputs, params: ["not bytes"])
    r = register_step(conn, tmp_path, "NB", method,
                      ["normalized_007_v1"], ["s_nb"], {})
    assert r["status"] == "FAILED"
    assert trace(conn, tmp_path, "s_nb")["trace_status"] == "NOT_FOUND"


def test_method_without_retrievable_source_still_registers(tmp_path):
    conn = build_r007(tmp_path)
    method = Method("builtin@1", "SUMMARY", {}, dict)  # no inspectable source
    r = register_step(conn, tmp_path, "BI", method,
                      ["normalized_007_v1"], ["s_bi"], {})
    # dict(inputs) is not a list of bytes, so the step fails cleanly
    # instead of crashing while hashing the method's source.
    assert r["status"] == "FAILED"


def test_summary_metrics_parameter_is_honored(tmp_path):
    conn = build_r007(tmp_path)
    r = register_step(conn, tmp_path, "M1", SUMMARIZE, ["normalized_007_v1"],
                      ["s_m1"], {"metrics": ["mean"]})
    assert r["status"] == "SUCCEEDED"
    result = json.loads(load_verified(digest_of(conn, "s_m1"), tmp_path))
    assert result == {"current_A": {"mean": 0.12}, "voltage_V": {"mean": 2.05}}
    r = register_step(conn, tmp_path, "M2", SUMMARIZE, ["normalized_007_v1"],
                      ["s_m2"], {"metrics": ["median"]})
    assert r["status"] == "BLOCKED" and r["error"].startswith("R-01")


def test_unsupported_conversion_is_blocked_not_failed(tmp_path):
    conn = build_r007(tmp_path)
    r = register_step(conn, tmp_path, "P1x", NORMALIZE,
                      ["metadata_007_v1", "raw_007_v1"], ["n_x"],
                      {"from": "mA", "to": "A", "factor": 0.01})
    assert r["status"] == "BLOCKED" and r["error"].startswith("R-03")


def test_measurement_codes_report_bad_values():
    assert measurement_codes(b"t,voltage,current\n") == ["EMPTY_DATA"]
    assert "INVALID_VALUE" in measurement_codes(b"t,voltage,current\nabc,2,150\n")
    assert "INVALID_VALUE" in measurement_codes(b"t,voltage,current\n0,2,NaN\n")
    assert "INVALID_VALUE" in measurement_codes(b"t,voltage,current\n0,2,inf\n")


def test_nan_current_is_flagged_and_publishes_no_summary(tmp_path):
    run = tmp_path / "R007"
    shutil.copytree(FIXTURES / "runs" / "R007", run)
    (run / "raw_007_v1.csv").write_bytes(
        b"t,voltage,current\n0.0,2.10,150.0\n1.0,2.05,NaN\n2.0,2.00,90.0\n")
    from provenance.phase1_foundation.db import init_db
    conn = init_db()
    ingest_run(conn, run, tmp_path / "store")  # ingested, with a finding
    assert "INVALID_VALUE" in codes(trace(conn, tmp_path / "store", "raw_007_v1"))
    r = register_step(conn, tmp_path / "store", "P1_007_v1", NORMALIZE,
                      ["metadata_007_v1", "raw_007_v1"], ["normalized_007_v1"],
                      P1_PARAMS)
    assert r["status"] == "FAILED" and r["published_outputs"] == []


def test_run_folder_with_two_raw_files_is_refused(tmp_path):
    run = tmp_path / "R007"
    shutil.copytree(FIXTURES / "runs" / "R007", run)
    (run / "raw_999_v1.csv").write_bytes(b"t,voltage,current\n0,1,1\n")
    from provenance.phase1_foundation.db import init_db
    conn = init_db()
    with pytest.raises(ValueError, match="exactly one"):
        ingest_run(conn, run, tmp_path / "store")


def test_correction_cannot_branch_the_version_chain(tmp_path):
    conn = build_r007(tmp_path)
    ingest_correction(conn, FIXTURES / "variants" / "raw_007_v2.csv",
                      tmp_path, "raw_007_v1")
    alt = tmp_path / "raw_007_v2b.csv"
    alt.write_bytes((FIXTURES / "variants" / "raw_007_v2.csv").read_bytes())
    with pytest.raises(ValueError, match="R-04"):
        ingest_correction(conn, alt, tmp_path, "raw_007_v1")


def test_alias_needs_evidence_and_author(tmp_path):
    conn = build_r007(tmp_path)
    add_sample(conn, "SAMPLE-X", "other")
    with pytest.raises(ValueError, match="evidence_ref"):
        add_alias(conn, "AL-9", "SAMPLE-X", "GroupA", "SC-07", "", "me")
    with pytest.raises(ValueError, match="established_by"):
        add_alias(conn, "AL-9", "SAMPLE-X", "GroupA", "SC-07", "ref", " ")


def test_recomputed_output_continues_the_version_chain(tmp_path):
    conn = build_r007(tmp_path)
    ingest_correction(conn, FIXTURES / "variants" / "raw_007_v2.csv",
                      tmp_path, "raw_007_v1")
    r = register_step(conn, tmp_path, "P1_007_v2", NORMALIZE,
                      ["metadata_007_v1", "raw_007_v2"], ["normalized_007_v2"],
                      P1_PARAMS, supersedes={"normalized_007_v2": "normalized_007_v1"})
    assert r["status"] == "SUCCEEDED"
    row = conn.execute("SELECT version, supersedes, original_filename FROM artifact"
                       " WHERE artifact_id = 'normalized_007_v2'").fetchone()
    assert row == (2, "normalized_007_v1", "normalized_007_v2.csv")
    from provenance.phase4_export.affected import affected_by
    assert affected_by(conn, "normalized_007_v1")["superseded_by"] == \
        ["normalized_007_v2"]

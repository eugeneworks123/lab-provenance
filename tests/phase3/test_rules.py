# ==================================================================
#  PHASE 3 - VALIDATION AND FAILURES (weeks 7-9)
# ==================================================================
import json

import pytest

from provenance.phase2_first_trace.demo import FIXTURES, build_r007
from provenance.phase2_first_trace.ingest import ingest_artifact, ingest_run
from provenance.phase2_first_trace.methods import (
    NORMALIZE, P1_PARAMS, P2_PARAMS, SUMMARIZE, Method)
from provenance.phase2_first_trace.register import register_step
from provenance.phase2_first_trace.trace import trace
from provenance.phase3_validation.rules import require_same_sample

OUT = json.loads((FIXTURES / "expected" / "outcomes_T04_T06.json").read_text())


def process(conn, root, run):
    p1 = register_step(conn, root, f"P1_{run}_v1", NORMALIZE,
                       [f"metadata_{run}_v1", f"raw_{run}_v1"], [f"normalized_{run}_v1"], P1_PARAMS)
    p2 = register_step(conn, root, f"P2_{run}_v1", SUMMARIZE,
                       [f"normalized_{run}_v1"], [f"summary_{run}_v1"], P2_PARAMS)
    return p1, p2


def codes(result):
    return {f["code"] for f in result["findings"]}


def test_T04_unknown_unit_is_blocked(tmp_path):
    conn = build_r007(tmp_path)
    ingest_run(conn, FIXTURES / "runs" / "R003", tmp_path)
    p1, _ = process(conn, tmp_path, "003")
    want = OUT["T-04a"]
    assert (p1["status"], p1["published_outputs"]) == (want["status"], want["outputs"])
    rules = conn.execute("SELECT rule_id FROM quality_finding WHERE object_id = 'P1_003_v1#1'")
    assert rules.fetchone()[0] == want["rule_id"]


def test_T04_conversion_is_correct(tmp_path):
    result = trace(build_r007(tmp_path), tmp_path, "summary_007_v1")["result"]
    want = OUT["T-04b"]
    assert abs(result["current_A"]["max"] - want["current_A"]) <= want["tolerance"]


@pytest.mark.parametrize("run,code", [("004", "MISSING_VALUE"), ("005", "NON_MONOTONIC_TIME")])
def test_bad_data_continues_but_needs_review(tmp_path, run, code):
    conn = build_r007(tmp_path)
    ingest_run(conn, FIXTURES / "runs" / f"R{run}", tmp_path)
    process(conn, tmp_path, run)
    t = trace(conn, tmp_path, f"summary_{run}_v1")
    assert code in codes(t) and t["measurement_quality"] == "FAIL"
    assert t["usability"]["within_run_summary"] == "REVIEW_REQUIRED"
    if run == "004":
        assert t["result"]["excluded_missing"] == {"current_A": 1}


def test_missing_acquisition_time_is_a_note(tmp_path):
    conn = build_r007(tmp_path)
    ingest_run(conn, FIXTURES / "runs" / "R006", tmp_path)
    process(conn, tmp_path, "006")
    t = trace(conn, tmp_path, "summary_006_v1")
    assert "MISSING_ACQUISITION_TIME" in codes(t)
    assert t["usability"]["within_run_summary"] == "USABLE_WITH_NOTE"


def test_R01_missing_version_and_missing_producer(tmp_path):
    conn = build_r007(tmp_path)
    bad = Method("", "SUMMARY", {}, SUMMARIZE.fn)
    r = register_step(conn, tmp_path, "PX", bad, ["normalized_007_v1"], ["x"], {})
    assert r["status"] == "BLOCKED" and r["error"].startswith("R-01")
    conn.execute("DELETE FROM step_outputs WHERE artifact_id = 'normalized_007_v1'")
    t = trace(conn, tmp_path, "summary_007_v1")
    assert t["trace_status"] == "INCOMPLETE" and "MISSING_PRODUCER" in codes(t)


def test_R02_comparison_gate(tmp_path):
    conn = build_r007(tmp_path)
    ingest_run(conn, FIXTURES / "runs" / "R008", tmp_path)
    assert require_same_sample(conn, "R007", "R007") == "SAMPLE-007"
    with pytest.raises(ValueError, match="R-02"):
        require_same_sample(conn, "R007", "R008")


def test_failed_attempt_does_not_taint_later_success(tmp_path):
    conn = build_r007(tmp_path)
    def crash(inputs, params):
        raise RuntimeError("boom")
    args = ["normalized_007_v1"], ["s2"], P2_PARAMS
    bad = Method(SUMMARIZE.version, "SUMMARY", SUMMARIZE.output_units, crash)
    assert register_step(conn, tmp_path, "P9", bad, *args)["status"] == "FAILED"
    assert register_step(conn, tmp_path, "P9", SUMMARIZE, *args)["status"] == "SUCCEEDED"
    assert codes(trace(conn, tmp_path, "s2")) == {"MISSING_TIMEZONE"}


def test_T06_shared_parent_listed_once(tmp_path):
    conn = build_r007(tmp_path)
    join = Method("join@1", "SUMMARY", {}, lambda inputs, params: [b"{}"])
    register_step(conn, tmp_path, "J1", join,
                  ["normalized_007_v1", "summary_007_v1"], ["joined"], {})
    t = trace(conn, tmp_path, "joined")
    ids = [a["artifact_id"] for a in t["artifacts"]]
    assert ids.count("normalized_007_v1") == OUT["T-06a"]["times_listed"]
    assert len(t["steps"]) == 3 and t["trace_status"] == "COMPLETE"


def test_T06_reused_id_rejected(tmp_path):
    conn = build_r007(tmp_path)
    r = register_step(conn, tmp_path, "P2b", SUMMARIZE, ["normalized_007_v1"],
                      ["summary_007_v1"], P2_PARAMS)
    assert r["status"] == OUT["T-06b"]["status"] and r["error"].startswith("R-04")
    with pytest.raises(ValueError, match="R-04"):
        ingest_artifact(conn, FIXTURES / "runs/R007/raw_007_v1.csv", tmp_path, "RAW_DATA", "R007")


def test_T06_injected_cycle_terminates(tmp_path):
    conn = build_r007(tmp_path)
    conn.execute("INSERT INTO step_inputs VALUES ('P1_007_v1','summary_007_v1','data')")
    t = trace(conn, tmp_path, "summary_007_v1")
    assert t["trace_status"] == OUT["T-06c"]["trace_status"]
    assert OUT["T-06c"]["code"] in codes(t)

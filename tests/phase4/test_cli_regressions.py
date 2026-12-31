# ==================================================================
#  PHASE 4 - EXPORT, REVERSE QUERY, COMMAND LINE (weeks 10-12)
# ==================================================================
"""Regression tests from the review against the design plan (CLI/export)."""
import json
import sqlite3

import pytest

from provenance.phase2_first_trace.demo import FIXTURES
from provenance.phase4_export.cli import main


@pytest.fixture
def cli(tmp_path, capsys):
    def call(*args):
        code = main(["--workspace", str(tmp_path / "ws"), *map(str, args)])
        return code, capsys.readouterr().out
    assert call("init", "--aliases", FIXTURES / "aliases.json")[0] == 0
    assert call("ingest", FIXTURES / "runs" / "R007")[0] == 0
    assert call("process", "R007")[0] == 0
    return call


def test_init_can_be_retried_after_a_bad_aliases_file(tmp_path, capsys):
    ws = tmp_path / "ws"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"samples": [{"sample_id": "S", "description": "x"},
                                           {"sample_id": "S", "description": "y"}],
                               "aliases": []}))
    assert main(["--workspace", str(ws), "init", "--aliases", str(bad)]) == 1
    capsys.readouterr()
    assert main(["--workspace", str(ws), "init", "--aliases",
                 str(FIXTURES / "aliases.json")]) == 0


def test_recompute_supersedes_previous_outputs(cli, tmp_path):
    assert cli("correct", FIXTURES / "variants" / "raw_007_v2.csv",
               "--supersedes", "raw_007_v1")[0] == 0
    assert cli("process", "R007", "--version", 2)[0] == 0
    conn = sqlite3.connect(tmp_path / "ws" / "ledger.db")
    rows = conn.execute("SELECT artifact_id, version, supersedes FROM artifact"
                        " WHERE artifact_id LIKE '%_v2' ORDER BY artifact_id").fetchall()
    assert rows == [("normalized_007_v2", 2, "normalized_007_v1"),
                    ("raw_007_v2", 2, "raw_007_v1"),
                    ("summary_007_v2", 2, "summary_007_v1")]
    out = json.loads(cli("affected-by", "normalized_007_v1")[1])
    assert out["superseded_by"] == ["normalized_007_v2"]
    assert out["review_required"] == ["summary_007_v1"]


def test_correction_file_must_carry_the_next_version_name(cli, tmp_path):
    wrong = tmp_path / "corrected.csv"
    wrong.write_bytes((FIXTURES / "variants" / "raw_007_v2.csv").read_bytes())
    assert cli("correct", wrong, "--supersedes", "raw_007_v1")[0] == 1


def test_process_unknown_run_is_a_clear_error(cli):
    assert cli("process", "R999")[0] == 1
    assert cli("process", "not-a-run")[0] == 1
    assert cli("process", "R007", "--version", 0)[0] == 1


def test_failed_export_leaves_no_partial_bundle(cli, tmp_path):
    conn = sqlite3.connect(tmp_path / "ws" / "ledger.db")
    digest = conn.execute("SELECT sha256 FROM artifact"
                          " WHERE artifact_id = 'image_007_v1'").fetchone()[0]
    stored = tmp_path / "ws" / "store" / digest
    original = stored.read_bytes()
    stored.write_bytes(b"tampered")
    out = tmp_path / "bundle"
    assert cli("export", "summary_007_v1", out)[0] == 1
    assert not out.exists()  # nothing half-written to block the retry
    stored.write_bytes(original)
    assert cli("export", "summary_007_v1", out)[0] == 0
    manifest = json.loads((out / "manifest.json").read_text())
    assert manifest["summary_007_v1"]["original_filename"] == "summary_007_v1.json"
    assert manifest["summary_007_v1"]["version"] == 1

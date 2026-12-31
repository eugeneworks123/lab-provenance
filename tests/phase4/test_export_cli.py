# ==================================================================
#  PHASE 4 - EXPORT, REVERSE QUERY, COMMAND LINE (weeks 10-12)
# ==================================================================
import json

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


def test_clean_run_matches_answer_key(cli):
    want = json.loads((FIXTURES / "expected" / "trace_T01.json").read_text())
    assert json.loads(cli("trace", "summary_007_v1")[1]) == want


def test_correction_review_and_recompute(cli):
    assert cli("correct", FIXTURES / "variants" / "raw_007_v2.csv",
               "--supersedes", "raw_007_v1")[0] == 0
    out = json.loads(cli("affected-by", "raw_007_v1")[1])
    assert out["review_required"] == ["normalized_007_v1", "summary_007_v1"]
    assert cli("process", "R007", "--version", 2)[0] == 0
    new = json.loads(cli("trace", "summary_007_v2")[1])
    assert round(new["result"]["current_A"]["mean"], 4) == 0.1217
    assert new["usability"]["within_run_summary"] == "USABLE_WITH_NOTE"


def test_export_bundle(cli, tmp_path):
    out = tmp_path / "bundle"
    assert cli("export", "summary_007_v1", out)[0] == 0
    manifest = json.loads((out / "manifest.json").read_text())
    assert len(manifest) == 6
    assert all((out / "files" / m["sha256"]).exists() for m in manifest.values())
    assert cli("export", "summary_007_v1", out)[0] == 1  # never overwrite


def test_errors_are_reported_and_logged(cli, tmp_path):
    assert cli("trace", "nope")[0] == 1
    assert cli("affected-by", "nope")[0] == 1
    assert cli("ingest", FIXTURES / "runs" / "R007")[0] == 1
    import sqlite3
    conn = sqlite3.connect(tmp_path / "ws" / "ledger.db")
    assert conn.execute("SELECT rule_id FROM quality_finding WHERE code = 'IMPORT_REJECTED'"
                        ).fetchall() == [("R-04",)]

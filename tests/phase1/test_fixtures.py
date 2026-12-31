# ==================================================================
#  PHASE 1 - FIXTURES AND CONTRACTS (weeks 1-3)
# ==================================================================
import csv, hashlib, json
from decimal import Decimal
from pathlib import Path
from provenance.phase1_foundation.canonical import canonical_json

FX = Path(__file__).resolve().parents[2] / "fixtures"
load = lambda p: json.loads((FX / p).read_text())

def test_eight_runs_each_with_four_files():
    runs = sorted((FX / "runs").iterdir())
    assert len(runs) == 8 and all(len(list(r.iterdir())) == 4 for r in runs)

def test_frozen_files_unchanged():
    for path, digest in load("manifest.json").items():
        assert hashlib.sha256((FX / path).read_bytes()).hexdigest() == digest, path

def test_answer_key_matches_raw_data():
    """Recompute R007 from the raw CSV, independently of the answer key."""
    rows = list(csv.DictReader((FX / "runs/R007/raw_007_v1.csv").open()))
    amps = [Decimal(r["current"]) * Decimal("0.001") for r in rows]
    out = list(csv.DictReader((FX / "expected/normalized_007_v1.csv").open()))
    assert [Decimal(r["current_A"]) for r in out] == amps
    assert load("expected/summary_007_v1.json")["current_A"]["mean"] == float(sum(amps) / len(amps))

def test_baseline_has_five_causal_edges():
    t = load("expected/trace_T01.json")
    edges = sum(len(s["inputs"]) + len(s["outputs"]) for s in t["steps"])
    ids = {a["artifact_id"] for a in t["artifacts"]}
    assert edges == 5 and len(ids) == 4 and not ids & set(t["contextual_references"])

def test_canonical_json_is_stable():
    assert canonical_json({"b": 0.1 + 0.2, "a": 1}) == canonical_json({"a": 1, "b": 0.3})

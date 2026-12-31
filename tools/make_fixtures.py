"""Writes the synthetic fixtures once. Fixtures are frozen: review any diff.

Needs Pillow (pip install -e ".[tools]"). JPEG bytes can differ between
Pillow versions, which changes fixture hashes in manifest.json.
fixtures/expected/outcomes_T04_T06.json is maintained by hand and is
not regenerated here.
"""
import hashlib, json
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[1] / "fixtures"
BASE = [(0.0, 2.10, 150.0), (1.0, 2.05, 120.0), (2.0, 2.00, 90.0)]

def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode())

def csv(rows):
    return "t,voltage,current\n" + "".join(f"{t},{v},{i}\n" for t, v, i in rows)

#      run    group     label          current unit, rows, acquisition time, purpose
RUNS = [
 ("001","GroupA","SC-01","mA",BASE,"2026-08-18T09:00:00-07:00","clean"),
 ("002","GroupB","Batch2-cellB","mA",BASE,"2026-08-18T11:00:00-07:00","clean, no alias"),
 ("003","GroupA","SC-03","units?",BASE,"2026-08-19T09:00:00-07:00","unknown unit"),
 ("004","GroupA","SC-04","mA",[BASE[0],(1.0,2.05,""),BASE[2]],"2026-08-19T10:00:00-07:00","missing value"),
 ("005","GroupB","Batch2-cellC","mA",[BASE[0],BASE[2],BASE[1]],"2026-08-19T11:00:00-07:00","time out of order"),
 ("006","GroupA","SC-06","mA",BASE,None,"missing acquisition time"),
 ("007","GroupA","SC-07","mA",BASE,"2026-08-20T14:05:00","design example, no time zone"),
 ("008","GroupB","SC-07","mA",BASE,"2026-08-21T10:00:00-07:00","same label, other lab"),
]


def main():
    for n, group, label, unit, rows, when, purpose in RUNS:
        d = ROOT / "runs" / f"R{n}"
        write(d / f"raw_{n}_v1.csv", csv(rows))
        write(d / f"metadata_{n}_v1.json", json.dumps({
            "run_id": f"R{n}", "lab_group": group, "local_label": label,
            "instrument_id": "POT-02", "acquisition_time": when, "file_version": 1,
            "units": {"t": "s", "voltage": "V", "current": unit}}, indent=2) + "\n")
        write(d / f"note_{n}_v1.txt", f"Synthetic operator note for R{n} ({purpose}).\n")
        Image.new("RGB", (8, 8), (int(n) * 25, 80, 120)).save(d / f"image_{n}_v1.jpg")

    write(ROOT / "variants" / "raw_007_v2.csv", csv([BASE[0], (1.0, 2.05, 125.0), BASE[2]]))
    alias = lambda i, g, l, ref, who: {"alias_id": i, "sample_id": "SAMPLE-007", "lab_group": g,
        "local_label": l, "evidence_ref": ref, "established_by": who, "state": "VERIFIED", "supersedes": None}
    write(ROOT / "aliases.json", json.dumps({
        "samples": [{"sample_id": "SAMPLE-007", "description": "Supercapacitor cell (synthetic)"}],
        "aliases": [alias("AL-001","GroupA","SC-07","transfer_log_2026-08-14.pdf#p2","lab_manager_a"),
                    alias("AL-002","GroupB","Batch2-cellA","handoff_email_2026-08-15","lab_manager_b")]},
        indent=2) + "\n")

    # Expected derived files: values typed by hand, so Phase 2 code has an answer key.
    write(ROOT / "expected" / "normalized_007_v1.csv",
          "t_s,voltage_V,current_raw,current_unit_raw,current_A\n"
          "0.0,2.1,150.0,mA,0.150000\n1.0,2.05,120.0,mA,0.120000\n2.0,2.0,90.0,mA,0.090000\n")
    write(ROOT / "expected" / "summary_007_v1.json", json.dumps({
        "count": 3,
        "current_A": {"min": 0.09, "max": 0.15, "mean": 0.12},
        "voltage_V": {"min": 2.0, "max": 2.1, "mean": 2.05}}, indent=2, sort_keys=True) + "\n")

    # Manifest of every frozen input and derived file.
    files = sorted(p for p in ROOT.rglob("*") if p.is_file()
                   and p.name != "manifest.json" and not p.name.startswith(("trace_", "outcomes_")))
    sha = {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
           for p in files}
    write(ROOT / "manifest.json", json.dumps(sha, indent=2) + "\n")
    by_name = {Path(rel).name: digest for rel, digest in sha.items()}

    # Expected traces.
    def art(name, kind):
        return {"artifact_id": name.rsplit(".", 1)[0], "kind": kind, "sha256": by_name[name]}
    def finding(rule, code, obj, severity):
        return {"rule_id": rule, "code": code, "object_id": obj, "severity": severity}
    def usable(a, b):
        return {"within_run_summary": a, "cross_lab_comparison": b}

    tz = finding("R-05", "MISSING_TIMEZONE", "R007", "WARN")
    base = {
     "target_id": "summary_007_v1", "trace_status": "COMPLETE",
     "result": {"count": 3, "current_A": {"min": 0.09, "max": 0.15, "mean": 0.12},
                "voltage_V": {"min": 2.0, "max": 2.1, "mean": 2.05}},
     "sample_resolution": [{"run_id": "R007", "state": "VERIFIED", "sample_id": "SAMPLE-007",
         "evidence": [{"alias_id": "AL-001", "ref": "transfer_log_2026-08-14.pdf#p2",
                       "by": "lab_manager_a"}]}],
     "runs": [{"run_id": "R007", "lab_group": "GroupA", "local_label": "SC-07",
               "instrument_id": "POT-02", "protocol_ref": None,
               "acquisition_time": "2026-08-20T14:05:00", "tz_known": False}],
     "artifacts": [art("metadata_007_v1.json","METADATA"), art("normalized_007_v1.csv","DERIVED_DATA"),
                   art("raw_007_v1.csv","RAW_DATA"), art("summary_007_v1.json","SUMMARY")],
     "steps": [
       {"step_id": "P1_007_v1", "method_version": "normalize_current@1.0.0",
        "inputs": ["metadata_007_v1","raw_007_v1"], "outputs": ["normalized_007_v1"],
        "parameters": {"from": "mA", "to": "A", "factor": 0.001}},
       {"step_id": "P2_007_v1", "method_version": "descriptive_summary@1.0.0",
        "inputs": ["normalized_007_v1"], "outputs": ["summary_007_v1"],
        "parameters": {"metrics": ["count","min","max","mean"]}}],
     "contextual_references": ["image_007_v1", "note_007_v1"],
     "findings": [tz], "measurement_quality": "PASS",
     "usability": usable("USABLE_WITH_NOTE", "USABLE_WITH_NOTE")}

    cases = {"trace_T01": base,
     "trace_T02": {**base,
        "sample_resolution": [{"run_id": "R007", "state": "UNRESOLVED", "sample_id": None, "evidence": []}],
        "findings": [finding("R-02","IDENTITY_UNRESOLVED","R007","REVIEW"), tz],
        "usability": usable("USABLE_WITH_NOTE", "BLOCKED")},
     "trace_T03a": {**base, "trace_status": "INCOMPLETE",
        "artifacts": base["artifacts"][1:],
        "findings": [finding("R-01","MISSING_PARENT","metadata_007_v1","BLOCK"), tz],
        "usability": usable("BLOCKED", "BLOCKED")},
     "trace_T03b": {"target_id": "summary_999_v1", "trace_status": "NOT_FOUND"},
     "trace_T05": {**base,
        "findings": [tz, finding("R-06","NEWER_INPUT_VERSION","raw_007_v1","REVIEW")],
        "usability": usable("REVIEW_REQUIRED", "REVIEW_REQUIRED")}}
    for name, body in cases.items():
        write(ROOT / "expected" / f"{name}.json", json.dumps(body, indent=2, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()

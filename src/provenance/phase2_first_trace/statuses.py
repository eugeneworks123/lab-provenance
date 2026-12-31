# ==================================================================
#  PHASE 2 - FIRST WORKING TRACE (weeks 4-6)
# ==================================================================
"""Turns findings into statuses, following the table in docs/contract.md."""
ORDER = ["USABLE", "USABLE_WITH_NOTE", "REVIEW_REQUIRED", "BLOCKED"]


def assess(findings):
    quality = "PASS"
    use = {"within_run_summary": 0, "cross_lab_comparison": 0}
    for f in findings:
        rule, level = f["rule_id"], {k: 0 for k in use}
        if rule in ("R-01", "R-03", "R-04"):
            level = {k: 3 for k in use}
        elif rule == "R-02":
            level["cross_lab_comparison"] = 3
        elif rule == "R-05" and f["code"].startswith("MISSING_") and "TIME" in f["code"]:
            level = {k: 1 for k in use}
        elif rule in ("R-05", "R-06"):
            level = {k: 2 for k in use}
            if rule == "R-05":
                quality = "FAIL"
        use = {k: max(v, level[k]) for k, v in use.items()}
    return quality, {k: ORDER[v] for k, v in use.items()}

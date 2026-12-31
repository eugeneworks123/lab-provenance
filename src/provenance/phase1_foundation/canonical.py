# ==================================================================
#  PHASE 1 - FIXTURES AND CONTRACTS (weeks 1-3)
# ==================================================================
import json


def _clean(value):
    if isinstance(value, float):
        return float(f"{value:.12g}")
    if isinstance(value, dict):
        return {k: _clean(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_clean(v) for v in value]
    return value


def canonical_json(obj):
    """Stable text form used to compare traces. List order is the caller's job."""
    return json.dumps(_clean(obj), sort_keys=True, indent=2, allow_nan=False) + "\n"

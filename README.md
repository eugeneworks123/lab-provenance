# Lab Provenance

Lab data provenance and traceability layer. Given a processed result,
find its original measurements,
sample records, transformations and open issues without guessing.

A local Python + SQLite **prototype** using **synthetic data only**. It was built with
AI assistance. It shows where results came from, not that they are scientifically correct.

## Quick start
Needs Python 3.10 or newer.

    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -e ".[test]"
    pytest

## Walkthrough
Run from the repository root.

    provenance init --aliases fixtures/aliases.json
    provenance ingest fixtures/runs/R007
    provenance process R007
    provenance trace summary_007_v1

    # A corrected raw file arrives
    provenance correct fixtures/variants/raw_007_v2.csv --supersedes raw_007_v1
    provenance affected-by raw_007_v1
    provenance process R007 --version 2
    provenance trace summary_007_v2

    provenance export summary_007_v1 bundle

To start over, delete the `.provenance` and `bundle` folders.

## Layout
| Path | Contents |
| --- | --- |
| `src/provenance/phase1_foundation/` | Schema, database, canonical JSON |
| `src/provenance/phase2_first_trace/` | File store, ingestion, aliases, processing, trace |
| `src/provenance/phase3_validation/` | Rules R-01 to R-06 |
| `src/provenance/phase4_export/` | `affected_by`, export, command line |
| `tests/phase1` ... `tests/phase4` | Tests, grouped the same way |
| `fixtures/` | Synthetic runs and expected answers |
| `docs/` | Design plan, code guide, trace contract |

## Where the brief's questions are answered
| Question | Design plan | Code |
| --- | --- | --- |
| 1. End-to-end process | §1 | `ingest.py`, `register.py`, `trace.py` |
| 2. Schemas and identifiers | §2, appendix | `schema.sql` |
| 3. Registration, trace, LLM role | §3 | `register.py`, `trace.py` (no LLM used) |
| 4. Values, units, parents, mappings, changes | §2, §4 | `methods.py`, `aliases.py` |
| 5. Blocking and review rules | §5 | `rules.py`, `statuses.py` |
| 6. Testing | §6 | `tests/` |
| 7. MVP plan | §7 | phase folders |

## Known limits
- Lineage is recorded only for code run through `register_step()`.
- A lab reusing a label for a new sample would need date-scoped aliases.
- Alias corrections are available from Python (`add_alias`), not the command line.
- The R-02 gate is `require_same_sample()`; callers must use it before comparing runs.
- An export bundle is for review; there is no command to import one back.
- A workspace created by an older schema is not migrated; start over with
  `provenance init` in a new folder.
- The expected answers in `fixtures/expected/` are frozen fixtures, reviewed
  against the design plan; review any diff before regenerating them with
  `tools/make_fixtures.py`.

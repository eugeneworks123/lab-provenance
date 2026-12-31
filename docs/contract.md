# Trace contract (frozen in Phase 1)

## Response fields
`target_id`, `trace_status`, `result`, `sample_resolution`, `runs`, `artifacts`,
`steps`, `contextual_references`, `findings`, `measurement_quality`, `usability`.
An unknown target returns only `target_id` and `trace_status: NOT_FOUND`.

## Canonical JSON
- Keys sorted; floats rounded to 12 significant digits.
- `artifacts` and `runs` sorted by ID; `inputs`, `outputs` and context sorted.
- `steps` in execution order; `findings` sorted by `rule_id`, then `object_id`.
- Excluded: timestamps of processing and ingestion, `code_sha256`, database row IDs.
  They are stored in the ledger but change between rebuilds.

## Derived file format
`current_A` is the decimal product of the raw value and 0.001, written with 6 decimals.

## Statuses
| Finding | trace_status | measurement_quality | within_run_summary | cross_lab_comparison |
| --- | --- | --- | --- | --- |
| none | COMPLETE | PASS | USABLE | USABLE |
| R-01 missing lineage | INCOMPLETE | unchanged | BLOCKED | BLOCKED |
| R-01 stored file missing or altered | INCOMPLETE | unchanged | BLOCKED | BLOCKED |
| R-02 identity | unchanged | unchanged | unchanged | BLOCKED |
| R-04 cycle | INCOMPLETE | unchanged | BLOCKED | BLOCKED |
| R-05 missing time zone or time | unchanged | unchanged | USABLE_WITH_NOTE | USABLE_WITH_NOTE |
| R-05 bad, missing or non-finite values | unchanged | FAIL | REVIEW_REQUIRED | REVIEW_REQUIRED |
| R-06 newer input | unchanged | unchanged | REVIEW_REQUIRED | REVIEW_REQUIRED |

When several apply, the most severe wins:
BLOCKED > REVIEW_REQUIRED > USABLE_WITH_NOTE > USABLE.
R-03 blocks a step before any output exists, so it is logged against the attempt.

`trace` re-hashes every causal and contextual file against the ledger at
query time. Altered or missing stored bytes, a missing run or step record,
or a summary that is not a JSON object are R-01 findings, not exceptions,
and `result` is null when the summary bytes cannot be verified.
Identity (R-02), data (R-05) and version (R-06) findings leave
`trace_status` COMPLETE: the lineage is whole, the result needs review.

Version chains are linear. A correction or recomputation supersedes
exactly one earlier artifact of the same kind and run, at version + 1;
an artifact that already has a successor cannot be superseded again.

## Blocked and failed attempts
Stored in `processing_step` with `requested_inputs` as JSON text. They get no edges.

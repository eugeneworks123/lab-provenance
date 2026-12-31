# Code guide

## Path of one result
1. `ingest_run` hashes each file, stores the bytes and records the run.
   A run folder must hold exactly one file per role.
2. `register_step` checks parents, units, reused IDs and cycles before
   running P1 or P2, then saves the output, the step and its links in
   one transaction. A recomputation passes `supersedes` so the new
   output continues the version chain.
3. `trace` walks backward from a result, re-hashes every file it points
   at, then adds identity, context, findings and statuses.
4. `affected_by` walks forward from a file.

## Files
| File | Job |
| --- | --- |
| `schema.sql` | Tables and the constraints the database enforces |
| `db.py` | Opens the database with foreign keys on |
| `canonical.py` | Stable JSON for comparing traces |
| `filestore.py` | Stores bytes by SHA-256 and re-checks them on read |
| `ingest.py` | Imports runs and corrections; logs refusals |
| `aliases.py` | Append-only mappings, resolved at query time |
| `methods.py` | P1 (mA to A) and P2 (summary) |
| `register.py` | The only writer of derived files |
| `trace.py`, `statuses.py` | Backward traversal and the four statuses |
| `demo.py` | Builds R007 and prints its trace |
| `rules.py` | Unit checks, data checks, comparison gate |
| `affected.py`, `export.py`, `cli.py` | Reverse query, bundle, commands |

## Rules and their tests
| Rule | Meaning | Test |
| --- | --- | --- |
| R-01 | Missing parent, producer, version or stored file | `phase2` T-03, `phase3` R01 + regressions |
| R-02 | Unverified identity | `phase2` T-02, `phase3` R02 |
| R-03 | Wrong unit or unsupported conversion | `phase3` T-04 + regressions |
| R-04 | Reused ID, cycle, branched version chain | `phase3` T-06 + regressions |
| R-05 | Data problems, failed steps | `phase3` bad data + regressions |
| R-06 | Newer input exists | `phase2` T-05, `phase4` regressions |

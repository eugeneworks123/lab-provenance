-- ==================================================================
--  PHASE 1 - FIXTURES AND CONTRACTS (weeks 1-3)
-- ==================================================================
CREATE TABLE sample (
  sample_id TEXT PRIMARY KEY,
  description TEXT NOT NULL
);
CREATE TABLE sample_alias (
  alias_id TEXT PRIMARY KEY,
  sample_id TEXT NOT NULL REFERENCES sample,
  lab_group TEXT NOT NULL,
  local_label TEXT NOT NULL,
  evidence_ref TEXT NOT NULL,
  established_by TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('VERIFIED','UNVERIFIED')),
  supersedes TEXT UNIQUE REFERENCES sample_alias,
  recorded_at TEXT NOT NULL
);
CREATE TABLE run (
  run_id TEXT PRIMARY KEY,
  lab_group TEXT NOT NULL,
  local_label TEXT NOT NULL,
  instrument_id TEXT NOT NULL,
  protocol_ref TEXT,
  acquisition_time TEXT,
  tz_known INTEGER NOT NULL CHECK (tz_known IN (0,1))
);
CREATE TABLE artifact (
  artifact_id TEXT PRIMARY KEY,
  kind TEXT NOT NULL CHECK (kind IN
    ('RAW_DATA','METADATA','IMAGE','NOTE','DERIVED_DATA','SUMMARY')),
  run_id TEXT REFERENCES run,
  sha256 TEXT NOT NULL CHECK (length(sha256) = 64
    AND sha256 NOT GLOB '*[^0-9a-f]*'),
  original_filename TEXT NOT NULL,
  source_location TEXT NOT NULL,
  units TEXT CHECK (units IS NULL OR json_valid(units)),
  version INTEGER NOT NULL CHECK (version >= 1),
  -- UNIQUE: a version chain is linear, so an artifact has at most
  -- one successor (NULLs are exempt, as with sample_alias above).
  supersedes TEXT UNIQUE REFERENCES artifact,
  ingestion_time TEXT NOT NULL
);
CREATE TABLE processing_step (
  step_id TEXT NOT NULL,
  attempt INTEGER NOT NULL DEFAULT 1,
  method_version TEXT,
  code_sha256 TEXT CHECK (code_sha256 IS NULL OR (length(code_sha256) = 64
    AND code_sha256 NOT GLOB '*[^0-9a-f]*')),
  parameters TEXT NOT NULL CHECK (json_valid(parameters)),
  requested_inputs TEXT NOT NULL CHECK (json_valid(requested_inputs)),
  -- JSON text: may name IDs that do not exist
  status TEXT NOT NULL CHECK (status IN ('SUCCEEDED','FAILED','BLOCKED')
    AND (status <> 'SUCCEEDED'
         OR (method_version IS NOT NULL AND method_version <> ''))),
  error TEXT,
  processing_time TEXT NOT NULL,
  writer_mode TEXT NOT NULL CHECK (writer_mode IN ('WRAPPER','MANUAL_FIXTURE')),
  PRIMARY KEY (step_id, attempt)
);
-- Edges exist only for successful steps.
CREATE UNIQUE INDEX one_success ON processing_step(step_id) WHERE status = 'SUCCEEDED';
CREATE TABLE step_inputs (
  step_id TEXT NOT NULL,
  artifact_id TEXT NOT NULL REFERENCES artifact,
  input_role TEXT NOT NULL,
  PRIMARY KEY (step_id, artifact_id)
);
CREATE TABLE step_outputs (
  step_id TEXT NOT NULL,
  artifact_id TEXT NOT NULL UNIQUE REFERENCES artifact,  -- at most one producer
  PRIMARY KEY (step_id, artifact_id)
);
CREATE TABLE quality_finding (
  finding_id INTEGER PRIMARY KEY,
  object_id TEXT NOT NULL,
  rule_id TEXT NOT NULL,
  rule_version TEXT NOT NULL,
  code TEXT NOT NULL,
  severity TEXT NOT NULL CHECK (severity IN ('BLOCK','WARN','REVIEW')),
  evidence TEXT NOT NULL,
  disposition TEXT NOT NULL DEFAULT 'OPEN'
    CHECK (disposition IN ('OPEN','RESOLVED','WAIVED'))
);
CREATE TRIGGER alias_no_update BEFORE UPDATE ON sample_alias
  BEGIN SELECT RAISE(ABORT, 'aliases are append-only'); END;
CREATE TRIGGER alias_no_delete BEFORE DELETE ON sample_alias
  BEGIN SELECT RAISE(ABORT, 'aliases are append-only'); END;
CREATE TRIGGER artifact_no_update BEFORE UPDATE ON artifact
  BEGIN SELECT RAISE(ABORT, 'artifacts are immutable'); END;
CREATE TRIGGER step_inputs_need_step BEFORE INSERT ON step_inputs
  WHEN NOT EXISTS (SELECT 1 FROM processing_step
                   WHERE step_id = NEW.step_id AND status = 'SUCCEEDED')
  BEGIN SELECT RAISE(ABORT, 'edge needs a successful step'); END;
CREATE TRIGGER step_outputs_need_step BEFORE INSERT ON step_outputs
  WHEN NOT EXISTS (SELECT 1 FROM processing_step
                   WHERE step_id = NEW.step_id AND status = 'SUCCEEDED')
  BEGIN SELECT RAISE(ABORT, 'edge needs a successful step'); END;
CREATE INDEX artifact_supersedes ON artifact(supersedes);
CREATE INDEX alias_label ON sample_alias(lab_group, local_label);
CREATE INDEX finding_object ON quality_finding(object_id);

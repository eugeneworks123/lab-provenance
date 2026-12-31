# ==================================================================
#  PHASE 1 - FIXTURES AND CONTRACTS (weeks 1-3)
# ==================================================================
import sqlite3
import pytest
from provenance.phase1_foundation.db import init_db

SHA = "a" * 64

@pytest.fixture
def conn():
    c = init_db()
    c.execute("INSERT INTO sample VALUES ('S1','x')")
    c.execute("INSERT INTO sample_alias VALUES ('AL1','S1','GroupA','SC-07','ref','me','VERIFIED',NULL,'t')")
    for a in ("in1", "out1"):
        c.execute("INSERT INTO artifact VALUES (?,'RAW_DATA',NULL,?,'f','loc',NULL,1,NULL,'t')", (a, SHA))
    return c

def rejects(conn, sql, *args):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(sql, args)

def test_missing_parent_rejected(conn):
    rejects(conn, "INSERT INTO step_inputs VALUES ('P1','ghost','data')")

def test_one_producer_per_artifact(conn):
    for s in ("P1", "P2"):
        conn.execute("INSERT INTO processing_step VALUES (?,1,'v',NULL,'{}','[]','SUCCEEDED',NULL,'t','WRAPPER')", (s,))
    conn.execute("INSERT INTO step_outputs VALUES ('P1','out1')")
    rejects(conn, "INSERT INTO step_outputs VALUES ('P2','out1')")

def test_duplicate_artifact_id_rejected(conn):
    rejects(conn, "INSERT INTO artifact VALUES ('in1','NOTE',NULL,?,'f','l',NULL,1,NULL,'t')", "b" * 64)

def test_artifacts_immutable(conn):
    rejects(conn, "UPDATE artifact SET sha256 = ? WHERE artifact_id = 'in1'", "b" * 64)

@pytest.mark.parametrize("sql", ["UPDATE sample_alias SET state='UNVERIFIED'", "DELETE FROM sample_alias"])
def test_aliases_append_only(conn, sql):
    rejects(conn, sql)

def test_bad_step_status_rejected(conn):
    rejects(conn, "INSERT INTO processing_step VALUES ('P1',1,'v',NULL,'{}','[]','OK',NULL,'t','WRAPPER')")

@pytest.mark.parametrize("table,row", [("step_inputs", "('nope','in1','data')"),
                                       ("step_outputs", "('nope','out1')")])
def test_edge_needs_successful_step(conn, table, row):
    rejects(conn, f"INSERT INTO {table} VALUES {row}")

# ==================================================================
#  PHASE 1 - FIXTURES AND CONTRACTS (weeks 1-3)
# ==================================================================
import sqlite3
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")


def connect(path=":memory:"):
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(path=":memory:"):
    """Create a new, empty ledger. Fails if the tables already exist."""
    conn = connect(path)
    conn.executescript(SCHEMA.read_text(encoding="utf-8"))
    return conn

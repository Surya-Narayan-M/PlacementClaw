import sqlite3
from contextlib import contextmanager
from pathlib import Path


def get_conn(workspace: Path) -> sqlite3.Connection:
    """
    Open a SQLite connection to workspace/placements.db.
    Returns sqlite3.Connection; raises sqlite3.Error on failure.
    """
    db_path = workspace / "placements.db"
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    return conn


@contextmanager
def transaction(conn: sqlite3.Connection):
    """
    Context manager for SQLite transactions.
    Returns a cursor; raises sqlite3.Error and rolls back on failure.
    """
    cursor = conn.cursor()
    try:
        yield cursor
        conn.commit()
    except Exception:
        conn.rollback()
        raise

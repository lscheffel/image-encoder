"""SQLite WAL connection manager with online backup and integrity checks (ADR-003, P3-03)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from types import TracebackType

from image_encoder.persistence.migrations import apply_migrations, get_schema_version

DEFAULT_BUSY_TIMEOUT_MS = 5_000


class CatalogDatabase:
    """Manages a local SQLite catalog configured with WAL + synchronous=FULL + foreign_keys=ON.

    P3-03 constraint: keep ``db_path`` on local machine storage, never on cloud-synced
    or network drives (e.g., Google Drive ``G:\\`` or TeraBox). Always back up using
    ``backup_to()`` or after ``checkpoint_and_close()``.
    """

    def __init__(self, db_path: Path, *, busy_timeout_ms: int = DEFAULT_BUSY_TIMEOUT_MS) -> None:
        self._db_path = Path(db_path)
        self._busy_timeout_ms = busy_timeout_ms
        self._conn: sqlite3.Connection | None = None

    @property
    def db_path(self) -> Path:
        return self._db_path

    @property
    def connection(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("CatalogDatabase is not open. Call open() or use a context manager.")
        return self._conn

    def open(self) -> list[int]:
        """Open the database, enforce safety PRAGMAs, and apply pending migrations."""
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(self._db_path),
            timeout=self._busy_timeout_ms / 1000.0,
            isolation_level=None,  # explicit transaction control via BEGIN/COMMIT
        )
        conn.row_factory = sqlite3.Row
        conn.execute(f"PRAGMA busy_timeout = {self._busy_timeout_ms}")
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA synchronous = FULL")
        conn.execute("PRAGMA temp_store = MEMORY")
        self._conn = conn
        return apply_migrations(conn)

    def schema_version(self) -> int:
        return get_schema_version(self.connection)

    def journal_mode(self) -> str:
        row = self.connection.execute("PRAGMA journal_mode").fetchone()
        return str(row[0]).lower() if row else ""

    def synchronous_level(self) -> int:
        row = self.connection.execute("PRAGMA synchronous").fetchone()
        return int(row[0]) if row else -1

    def foreign_keys_enabled(self) -> bool:
        row = self.connection.execute("PRAGMA foreign_keys").fetchone()
        return bool(row and int(row[0]) == 1)

    def integrity_check(self) -> tuple[bool, list[str]]:
        """Run SQLite PRAGMA integrity_check and foreign_key_check."""
        conn = self.connection
        issues: list[str] = []
        for row in conn.execute("PRAGMA integrity_check").fetchall():
            val = str(row[0])
            if val.lower() != "ok":
                issues.append(f"integrity: {val}")
        for row in conn.execute("PRAGMA foreign_key_check").fetchall():
            issues.append(f"foreign_key: {tuple(row)}")
        return (len(issues) == 0), issues

    def backup_to(self, target_path: Path) -> Path:
        """Create a consistent snapshot via SQLite's online backup API (safe under WAL)."""
        dest = Path(target_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f"{dest.name}.partial")
        if tmp.exists():
            tmp.unlink()
        dst_conn: sqlite3.Connection | None = None
        try:
            dst_conn = sqlite3.connect(str(tmp))
            with dst_conn:
                self.connection.backup(dst_conn)
            dst_conn.close()
            dst_conn = None
            tmp.replace(dest)
            return dest
        except Exception:
            if dst_conn is not None:
                dst_conn.close()
            if tmp.exists():
                tmp.unlink(missing_ok=True)
            raise

    def checkpoint_and_close(self) -> None:
        """Truncate the WAL cleanly and close the connection."""
        if self._conn is None:
            return
        try:
            self._conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        finally:
            self._conn.close()
            self._conn = None

    def close(self) -> None:
        """Close the connection without forcing a WAL truncate."""
        if self._conn is None:
            return
        self._conn.close()
        self._conn = None

    def __enter__(self) -> CatalogDatabase:
        self.open()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self.checkpoint_and_close()

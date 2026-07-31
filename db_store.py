"""SQLite 저장소 — 최종 pnp_log + 처리 이력 processed_files."""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from config import FINAL_COLUMNS

PNP_TABLE = "pnp_log"
PROCESSED_TABLE = "processed_files"


def file_fingerprint(path: Path) -> str:
    """path + size + mtime 기반 중복 키."""
    st = path.stat()
    resolved = str(path.resolve()).lower()
    return f"{resolved}|{st.st_size}|{st.st_mtime_ns}"


class Store:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _init_schema(self) -> None:
        cols_sql = []
        for col in FINAL_COLUMNS:
            if col in ("Date", "Line", "PartNumber", "Package", "Spec"):
                cols_sql.append(f'"{col}" TEXT')
            elif col == "ErrorRate":
                cols_sql.append(f'"{col}" REAL')
            elif col == "cost2":
                cols_sql.append(f'"{col}" REAL')
            else:
                cols_sql.append(f'"{col}" INTEGER')

        with self._connect() as conn:
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {PNP_TABLE} (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    {", ".join(cols_sql)},
                    source_file TEXT,
                    ingested_at TEXT
                )
                """
            )
            conn.execute(
                f"""
                CREATE TABLE IF NOT EXISTS {PROCESSED_TABLE} (
                    file_key TEXT PRIMARY KEY,
                    path TEXT NOT NULL,
                    role TEXT,
                    rows INTEGER DEFAULT 0,
                    processed_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS idx_pnp_date ON {PNP_TABLE}(Date)"
            )
            conn.execute(
                f"CREATE INDEX IF NOT EXISTS idx_pnp_line ON {PNP_TABLE}(Line)"
            )

    def is_processed(self, path: Path) -> bool:
        try:
            key = file_fingerprint(path)
        except OSError:
            return False
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT 1 FROM {PROCESSED_TABLE} WHERE file_key = ?",
                (key,),
            ).fetchone()
        return row is not None

    def mark_processed(self, path: Path, role: str, rows: int = 0) -> None:
        try:
            key = file_fingerprint(path)
            path_str = str(path.resolve())
        except OSError:
            key = str(path).lower()
            path_str = str(path)
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                f"""
                INSERT INTO {PROCESSED_TABLE}(file_key, path, role, rows, processed_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(file_key) DO UPDATE SET
                    rows=excluded.rows,
                    processed_at=excluded.processed_at,
                    role=excluded.role
                """,
                (key, path_str, role, rows, now),
            )

    def append_pnp_log(self, df: pd.DataFrame, source_file: str) -> int:
        if df.empty:
            return 0

        out = df.copy()
        for col in FINAL_COLUMNS:
            if col not in out.columns:
                if col in ("Package", "Spec", "Date", "Line", "PartNumber"):
                    out[col] = ""
                elif col in ("ErrorRate", "cost2"):
                    out[col] = None
                else:
                    out[col] = 0
        out = out[FINAL_COLUMNS]
        out["source_file"] = source_file
        out["ingested_at"] = datetime.now(timezone.utc).isoformat()

        with self._connect() as conn:
            out.to_sql(PNP_TABLE, conn, if_exists="append", index=False)
            total = conn.execute(f"SELECT COUNT(*) FROM {PNP_TABLE}").fetchone()[0]
        return int(total)

    def count_pnp(self) -> int:
        with self._connect() as conn:
            return int(conn.execute(f"SELECT COUNT(*) FROM {PNP_TABLE}").fetchone()[0])

    def line_counts(self) -> dict:
        with self._connect() as conn:
            rows = conn.execute(
                f'SELECT "Line", COUNT(*) FROM {PNP_TABLE} GROUP BY "Line"'
            ).fetchall()
        return {r[0]: r[1] for r in rows}

"""Keep finished investigations in SQLite."""

import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel

from backend.models import Case, Result
from backend.paths import RESULTS

FILE = RESULTS / "flippoint.db"


class Record(BaseModel):
    id: int
    created: str
    # Paths inside the case are absolute, so it can be run again from anywhere.
    case: Case
    result: Result
    folder: str


class Store:
    def __init__(self, file: Path = FILE):
        self.file = Path(file)
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS investigations (
                id INTEGER PRIMARY KEY, created TEXT NOT NULL, case_json TEXT NOT NULL,
                result_json TEXT NOT NULL, folder TEXT NOT NULL)""")

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.file, timeout=10)

    def add(self, case: Case, result: Result, folder: Path) -> int:
        with closing(self._connect()) as db, db:
            return db.execute(
                "INSERT INTO investigations (created, case_json, result_json, folder) VALUES (?, ?, ?, ?)",
                (datetime.now(timezone.utc).isoformat(timespec="seconds"), case.model_dump_json(),
                 result.model_dump_json(), str(folder))).lastrowid

    def update(self, number: int, case: Case, result: Result) -> None:
        with closing(self._connect()) as db, db:
            db.execute("UPDATE investigations SET case_json = ?, result_json = ? WHERE id = ?",
                       (case.model_dump_json(), result.model_dump_json(), number))

    def get(self, number: int) -> Record | None:
        return next(iter(self._read("WHERE id = ?", (number,))), None)

    def recent(self, limit: int = 20) -> list[Record]:
        return self._read("ORDER BY id DESC LIMIT ?", (limit,))

    def _read(self, clause: str, values: tuple) -> list[Record]:
        with closing(self._connect()) as db:
            rows = db.execute("SELECT id, created, case_json, result_json, folder "
                              f"FROM investigations {clause}", values).fetchall()
        return [Record(id=r[0], created=r[1], case=Case.model_validate_json(r[2]),
                       result=Result.model_validate_json(r[3]), folder=r[4]) for r in rows]

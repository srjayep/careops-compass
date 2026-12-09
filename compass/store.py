import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .domain import Evidence, Intake, assess, seed


class Store:
    def __init__(self, path=None):
        self.path = Path(path or os.getenv("CAREOPS_DB", "careops.sqlite3"))
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY, request TEXT, owner TEXT, scenario TEXT, revision INTEGER DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS evidence (
                    sequence INTEGER PRIMARY KEY, id TEXT UNIQUE, case_id TEXT REFERENCES cases(id), data TEXT
                );
            """)

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def create(self, intake: Intake):
        case_id = uuid4().hex
        with self.connection() as db:
            db.execute("INSERT INTO cases (id, request, owner, scenario) VALUES (?, ?, ?, ?)",
                       (case_id, intake.request, intake.owner, intake.scenario))
            for evidence in seed(intake.scenario):
                self._insert(db, case_id, evidence)
        return self.get(case_id)

    @staticmethod
    def _insert(db, case_id, evidence):
        db.execute("INSERT INTO evidence (id, case_id, data) VALUES (?, ?, ?)",
                   (uuid4().hex, case_id, evidence.model_dump_json(exclude_none=True)))

    def add(self, case_id, evidence: Evidence):
        if not evidence.model_dump(exclude={"source", "verified"}, exclude_none=True):
            raise ValueError("Include at least one evidence field.")
        with self.connection() as db:
            updated = db.execute("UPDATE cases SET revision=revision+1 WHERE id=?", (case_id,))
            if updated.rowcount != 1:
                raise KeyError(case_id)
            self._insert(db, case_id, evidence)
            return self._get(db, case_id)

    def list(self):
        with self.connection() as db:
            db.execute("BEGIN")
            case_ids = db.execute("SELECT id FROM cases ORDER BY rowid DESC").fetchall()
            return [self._get(db, row["id"]) for row in case_ids]

    def get(self, case_id):
        with self.connection() as db:
            db.execute("BEGIN")
            return self._get(db, case_id)

    @staticmethod
    def _get(db, case_id):
        case = db.execute("SELECT * FROM cases WHERE id=?", (case_id,)).fetchone()
        if case is None:
            raise KeyError(case_id)
        rows = db.execute("SELECT id, data FROM evidence WHERE case_id=? ORDER BY sequence", (case_id,))
        evidence = [{"id": row["id"], "data": json.loads(row["data"])} for row in rows]
        return {**dict(case), "evidence": evidence, "assessment": assess(evidence)}

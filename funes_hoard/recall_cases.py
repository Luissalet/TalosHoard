"""Saved recall queries, notes and source references in the activity database."""
from __future__ import annotations

import json
import time
from uuid import uuid4

from pydantic import BaseModel, Field

from .db import Database


class RecallPin(BaseModel):
    source: str
    citation: str
    time: str | None = None
    ref: dict = Field(default_factory=dict)


class RecallCaseInput(BaseModel):
    name: str
    note: str = ""
    query: str = ""
    at: str | None = None
    since: str | None = None
    until: str | None = None
    window_minutes: float = 15
    include_dropped: bool = False
    pins: list[RecallPin] = Field(default_factory=list)


class RecallCaseSave(RecallCaseInput):
    id: str | None = None


class RecallCaseId(BaseModel):
    id: str


def list_cases(db: Database) -> dict:
    rows = db.query("SELECT id, body, updated_at FROM recall_cases ORDER BY updated_at DESC, id")
    return {"items": [{"id": row["id"], "updated_at": row["updated_at"], **json.loads(row["body"])} for row in rows]}


def save_case(db: Database, case: RecallCaseSave) -> dict:
    case_id = case.id or uuid4().hex
    updated_at = time.time()
    body = case.model_dump(exclude={"id"})
    db.execute(
        """INSERT INTO recall_cases(id, body, updated_at) VALUES (?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET body=excluded.body, updated_at=excluded.updated_at""",
        (case_id, json.dumps(body, ensure_ascii=False), updated_at),
    )
    return {"id": case_id, "updated_at": updated_at, **body}


def delete_case(db: Database, case_id: str) -> dict:
    db.execute("DELETE FROM recall_cases WHERE id=?", (case_id,))
    return {"id": case_id}

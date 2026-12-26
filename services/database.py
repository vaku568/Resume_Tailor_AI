"""SQLite persistence layer for workflow state, version history, isolated comments, and approvals.

Guarantees:
- User feedback/comments live in a separate `user_feedback` table from `draft_versions`.
- Once a session is approved/frozen, `save_draft_version` refuses modifications.
- Duplicate request prevention via `request_locks` table.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from models.schemas import (
    ApprovalRecord,
    DraftVersion,
    FinalATSReport,
    QCReport,
    TailoredResume,
    UserFeedbackItem,
    utc_now_iso,
)


class FrozenResumeError(Exception):
    """Raised when attempting to modify a resume version after human approval freeze."""


def compute_resume_sha256(resume: TailoredResume) -> str:
    canonical = json.dumps(resume.model_dump(), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class DatabaseService:
    """Lightweight SQLite store for end-to-end Resume Tailor workflow persistence."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    resume_filename TEXT,
                    job_title TEXT,
                    workflow_state_json TEXT,
                    is_frozen INTEGER NOT NULL DEFAULT 0,
                    approved_version_id TEXT
                );

                CREATE TABLE IF NOT EXISTS draft_versions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    version_number INTEGER NOT NULL,
                    version_label TEXT NOT NULL,
                    source TEXT NOT NULL,
                    resume_content_json TEXT NOT NULL,
                    change_notes_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    is_frozen INTEGER NOT NULL DEFAULT 0,
                    approved_version_id TEXT,
                    UNIQUE(session_id, version_number),
                    FOREIGN KEY(session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );

                -- Strictly separate table for user comments & editing instructions
                CREATE TABLE IF NOT EXISTS user_feedback (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    stage TEXT NOT NULL,
                    target_section TEXT NOT NULL,
                    instruction TEXT NOT NULL,
                    sent_to_agent3 INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS qc_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS approvals (
                    approved_version_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL UNIQUE,
                    version_number INTEGER NOT NULL,
                    approved_at TEXT NOT NULL,
                    approved_by TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    reviewer_note TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY(session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS ats_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    approved_version_id TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS execution_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    step_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(session_id) REFERENCES sessions(session_id) ON DELETE CASCADE
                );

                -- Prevents duplicate submissions of identical active requests
                CREATE TABLE IF NOT EXISTS request_locks (
                    request_key TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def ensure_session(self, session_id: str, resume_filename: str = "", job_title: str = "") -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (session_id, created_at, updated_at, resume_filename, job_title)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(session_id) DO UPDATE SET
                    updated_at = excluded.updated_at,
                    resume_filename = CASE WHEN excluded.resume_filename != '' THEN excluded.resume_filename ELSE sessions.resume_filename END,
                    job_title = CASE WHEN excluded.job_title != '' THEN excluded.job_title ELSE sessions.job_title END
                """,
                (session_id, now, now, resume_filename, job_title),
            )

    def is_session_frozen(self, session_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT is_frozen FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            return bool(row and row["is_frozen"])

    def save_workflow_state(self, session_id: str, state: Dict[str, Any]) -> None:
        # Never persist raw LangGraph __interrupt__ objects; store only JSON-safe state & extracted metadata
        safe_state = {k: v for k, v in state.items() if k != "__interrupt__"}
        self.ensure_session(
            session_id,
            resume_filename=(safe_state.get("parsed_document") or {}).get("filename", ""),
            job_title=(safe_state.get("jd_analysis") or {}).get("job_title", ""),
        )
        serialized = json.dumps(safe_state, ensure_ascii=False)
        with self._connect() as conn:
            conn.execute(
                "UPDATE sessions SET workflow_state_json = ?, updated_at = ? WHERE session_id = ?",
                (serialized, utc_now_iso(), session_id),
            )

    def load_workflow_state(self, session_id: str) -> Optional[Dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT workflow_state_json FROM sessions WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if not row or not row["workflow_state_json"]:
                return None
            return json.loads(row["workflow_state_json"])

    def list_sessions(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT session_id, created_at, updated_at, resume_filename, job_title, is_frozen, approved_version_id
                FROM sessions
                ORDER BY updated_at DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
            return [dict(r) for r in rows]

    def save_draft_version(self, session_id: str, draft: DraftVersion) -> None:
        self.ensure_session(session_id)
        if self.is_session_frozen(session_id) and not draft.is_frozen:
            raise FrozenResumeError(
                "Cannot save a new draft version: this resume has already been approved and frozen."
            )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO draft_versions (
                    session_id, version_number, version_label, source,
                    resume_content_json, change_notes_json, created_at,
                    is_frozen, approved_version_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    draft.version_number,
                    draft.version_label,
                    draft.source,
                    json.dumps(draft.resume_content.model_dump(), ensure_ascii=False),
                    json.dumps(draft.change_notes, ensure_ascii=False),
                    draft.created_at,
                    1 if draft.is_frozen else 0,
                    draft.approved_version_id,
                ),
            )

    def get_draft_versions(self, session_id: str) -> List[DraftVersion]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM draft_versions WHERE session_id = ? ORDER BY version_number ASC",
                (session_id,),
            ).fetchall()
            return [
                DraftVersion(
                    version_number=row["version_number"],
                    version_label=row["version_label"],
                    source=row["source"],
                    resume_content=TailoredResume.model_validate(json.loads(row["resume_content_json"])),
                    change_notes=json.loads(row["change_notes_json"]),
                    created_at=row["created_at"],
                    is_frozen=bool(row["is_frozen"]),
                    approved_version_id=row["approved_version_id"],
                )
                for row in rows
            ]

    def save_feedback(self, session_id: str, item: UserFeedbackItem) -> None:
        self.ensure_session(session_id)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO user_feedback (
                    id, session_id, stage, target_section, instruction, sent_to_agent3, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    item.id,
                    session_id,
                    item.stage,
                    item.target_section,
                    item.instruction,
                    1 if item.sent_to_agent3 else 0,
                    item.created_at,
                ),
            )

    def get_feedback(self, session_id: str) -> List[UserFeedbackItem]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM user_feedback WHERE session_id = ? ORDER BY created_at ASC",
                (session_id,),
            ).fetchall()
            return [
                UserFeedbackItem(
                    id=row["id"],
                    stage=row["stage"],
                    target_section=row["target_section"],
                    instruction=row["instruction"],
                    sent_to_agent3=bool(row["sent_to_agent3"]),
                    created_at=row["created_at"],
                )
                for row in rows
            ]

    def save_qc_report(self, session_id: str, report: QCReport) -> None:
        self.ensure_session(session_id)
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO qc_reports (session_id, report_json, created_at) VALUES (?, ?, ?)",
                (session_id, json.dumps(report.model_dump(), ensure_ascii=False), utc_now_iso()),
            )

    def freeze_approval(
        self,
        session_id: str,
        approval: ApprovalRecord,
        frozen_resume: TailoredResume,
    ) -> None:
        self.ensure_session(session_id)
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT approved_version_id FROM approvals WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if existing:
                raise FrozenResumeError(
                    f"Session already approved under version ID {existing['approved_version_id']}."
                )

            conn.execute(
                """
                INSERT INTO approvals (
                    approved_version_id, session_id, version_number,
                    approved_at, approved_by, content_sha256, reviewer_note
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    approval.approved_version_id,
                    session_id,
                    approval.version_number,
                    approval.approved_at,
                    approval.approved_by,
                    approval.content_sha256,
                    approval.reviewer_note,
                ),
            )
            conn.execute(
                """
                INSERT OR REPLACE INTO draft_versions (
                    session_id, version_number, version_label, source,
                    resume_content_json, change_notes_json, created_at,
                    is_frozen, approved_version_id
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    session_id,
                    approval.version_number,
                    f"Approved ({approval.approved_version_id})",
                    "approved_frozen",
                    json.dumps(frozen_resume.model_dump(), ensure_ascii=False),
                    json.dumps([f"Approved and frozen by {approval.approved_by}."]),
                    approval.approved_at,
                    approval.approved_version_id,
                ),
            )
            conn.execute(
                """
                UPDATE sessions
                SET is_frozen = 1, approved_version_id = ?, updated_at = ?
                WHERE session_id = ?
                """,
                (approval.approved_version_id, utc_now_iso(), session_id),
            )

    def get_approval(self, session_id: str) -> Optional[ApprovalRecord]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM approvals WHERE session_id = ?",
                (session_id,),
            ).fetchone()
            if not row:
                return None
            return ApprovalRecord(
                approved_version_id=row["approved_version_id"],
                version_number=row["version_number"],
                approved_at=row["approved_at"],
                approved_by=row["approved_by"],
                content_sha256=row["content_sha256"],
                is_frozen=True,
                reviewer_note=row["reviewer_note"],
            )

    def save_ats_report(self, session_id: str, report: FinalATSReport) -> None:
        self.ensure_session(session_id)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO ats_reports (session_id, approved_version_id, report_json, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    session_id,
                    report.approved_version_id,
                    json.dumps(report.model_dump(), ensure_ascii=False),
                    utc_now_iso(),
                ),
            )

    def log_event(self, session_id: str, step_name: str, status: str, message: str) -> None:
        self.ensure_session(session_id)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO execution_logs (session_id, step_name, status, message, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (session_id, step_name, status, message, utc_now_iso()),
            )

    def get_logs(self, session_id: str, limit: int = 100) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT step_name, status, message, created_at
                FROM execution_logs
                WHERE session_id = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (session_id, limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def acquire_request_lock(self, session_id: str, request_key: str) -> bool:
        """Prevent duplicate concurrent submission of the same workflow action."""
        with self._connect() as conn:
            existing = conn.execute(
                "SELECT status FROM request_locks WHERE request_key = ?",
                (request_key,),
            ).fetchone()
            if existing and existing["status"] == "running":
                return False
            conn.execute(
                """
                INSERT OR REPLACE INTO request_locks (request_key, session_id, status, created_at)
                VALUES (?, ?, 'running', ?)
                """,
                (request_key, session_id, utc_now_iso()),
            )
            return True

    def release_request_lock(self, request_key: str, status: str = "done") -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE request_locks SET status = ? WHERE request_key = ?",
                (status, request_key),
            )

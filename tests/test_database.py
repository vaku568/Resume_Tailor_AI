"""Tests for SQLite persistence, isolated comments, duplicate locks, and freeze immutability."""

from __future__ import annotations

import pytest

from models.schemas import ApprovalRecord, DraftVersion, UserFeedbackItem
from services.database import DatabaseService, FrozenResumeError, compute_resume_sha256
from tests.conftest import build_sample_tailored_resume


def test_comments_stored_separately_and_freeze_blocks_edits(tmp_path):
    db = DatabaseService(tmp_path / "db.sqlite")
    sid = "sess-1"
    resume = build_sample_tailored_resume()

    db.save_draft_version(
        sid,
        DraftVersion(version_number=1, version_label="v1", source="agent3_initial", resume_content=resume),
    )
    db.save_feedback(
        sid,
        UserFeedbackItem(id="fb-1", stage="initial_review", instruction="Shorten summary please"),
    )

    drafts = db.get_draft_versions(sid)
    feedback = db.get_feedback(sid)
    assert len(drafts) == 1
    assert len(feedback) == 1
    assert "Shorten summary please" not in drafts[0].resume_content.to_plain_text()

    approval = ApprovalRecord(
        approved_version_id="APR-FREEZE1",
        version_number=2,
        approved_at="2026-12-24T12:00:00+00:00",
        content_sha256=compute_resume_sha256(resume),
        reviewer_note="Internal note only",
    )
    db.freeze_approval(sid, approval, resume)
    assert db.is_session_frozen(sid) is True

    with pytest.raises(FrozenResumeError):
        db.save_draft_version(
            sid,
            DraftVersion(version_number=3, version_label="v3", source="manual_edit", resume_content=resume),
        )


def test_duplicate_request_lock(tmp_path):
    db = DatabaseService(tmp_path / "lock.sqlite")
    assert db.acquire_request_lock("s1", "req-abc") is True
    assert db.acquire_request_lock("s1", "req-abc") is False
    db.release_request_lock("req-abc", status="done")
    assert db.acquire_request_lock("s1", "req-abc") is True

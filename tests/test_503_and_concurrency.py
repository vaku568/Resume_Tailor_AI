"""Deterministic regression tests for HTTP 503, Retry-After, concurrency limits, and sequential fallback."""

from __future__ import annotations

import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from graph.workflow import ResumeTailorWorkflow
from models.schemas import AgentStatus, JobDescriptionAnalysis, ResumeAnalysis
from services.database import DatabaseService
from services.gemini_service import (
    GeminiService,
    GeminiServiceUnavailableError,
    _extract_retry_after_seconds,
    _is_service_unavailable_error,
    is_connection_or_capacity_error,
)
from tests.conftest import (
    FakeGeminiService,
    SAMPLE_JD_TEXT,
    SAMPLE_RESUME_TEXT,
    build_sample_jd_analysis,
    build_sample_resume_analysis,
)


class FakeServer503Error(Exception):
    def __init__(self, message: str = "503 UNAVAILABLE: This model is currently experiencing high demand.", retry_after=None):
        super().__init__(message)
        self.code = 503
        self.response = SimpleNamespace(headers={"Retry-After": str(retry_after)} if retry_after is not None else {})


def test_503_classified_as_temporary_unavailable():
    err = FakeServer503Error()
    assert _is_service_unavailable_error(err) is True
    assert is_connection_or_capacity_error(err) is True
    assert is_connection_or_capacity_error(GeminiServiceUnavailableError("high demand 503")) is True


def test_retry_after_header_numeric_and_http_date():
    assert _extract_retry_after_seconds(FakeServer503Error(retry_after="5")) == 5.0
    future_dt = datetime.now(timezone.utc) + timedelta(seconds=12)
    parsed = _extract_retry_after_seconds(FakeServer503Error(retry_after=format_datetime(future_dt, usegmt=True)))
    assert parsed is not None and 8.0 <= parsed <= 15.0


def test_successful_retry_after_503_respects_retry_after(test_settings, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyValidDummyTestKey1234567890ABCD")
    cfg = test_settings.__class__(**{**test_settings.__dict__, "gemini_max_retries": 3, "gemini_retry_max_delay_seconds": 10.0})
    svc = GeminiService(settings=cfg)

    attempts = {"count": 0}
    recorded_sleeps = []

    def flaky_503(**kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise FakeServer503Error(retry_after="3")
        return SimpleNamespace(text="OK")

    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=flaky_503), close=lambda: None)
    with patch.object(svc, "_build_client", return_value=fake_client), patch(
        "services.gemini_service.time.sleep", side_effect=lambda d: recorded_sleeps.append(d)
    ):
        reply = svc.generate_text(prompt="Ping", system_instruction="Test", agent_name="Agent 1")

    assert reply == "OK"
    assert attempts["count"] == 2
    assert len(recorded_sleeps) == 1
    assert recorded_sleeps[0] >= 3.0


def test_persistent_503_stops_at_max_retries_with_clear_message(test_settings, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyValidDummyTestKey1234567890ABCD")
    cfg = test_settings.__class__(**{**test_settings.__dict__, "gemini_max_retries": 3})
    svc = GeminiService(settings=cfg)

    attempts = {"count": 0}

    def always_503(**kwargs):
        attempts["count"] += 1
        raise FakeServer503Error()

    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=always_503), close=lambda: None)
    with patch.object(svc, "_build_client", return_value=fake_client), patch("services.gemini_service.time.sleep"):
        with pytest.raises(GeminiServiceUnavailableError, match="high demand"):
            svc.generate_text(prompt="Ping", system_instruction="Test", agent_name="Agent 1 — Resume Analyzer")

    assert attempts["count"] == 3


def test_concurrency_semaphore_enforces_limit(test_settings, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyValidDummyTestKey1234567890ABCD")
    cfg = test_settings.__class__(**{**test_settings.__dict__, "gemini_max_concurrency": 1})
    svc = GeminiService(settings=cfg)

    lock = threading.Lock()
    state = {"active": 0, "peak": 0}

    def slow_generate(**kwargs):
        with lock:
            state["active"] += 1
            state["peak"] = max(state["peak"], state["active"])
        time.sleep(0.08)
        with lock:
            state["active"] -= 1
        return SimpleNamespace(text="OK")

    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=slow_generate), close=lambda: None)
    with patch.object(svc, "_build_client", return_value=fake_client):
        t1 = threading.Thread(target=lambda: svc.generate_text(prompt="1", system_instruction="t", agent_name="A1"))
        t2 = threading.Thread(target=lambda: svc.generate_text(prompt="2", system_instruction="t", agent_name="A2"))
        t1.start()
        t2.start()
        t1.join()
        t2.join()

    assert state["peak"] == 1


def test_parallel_503_triggers_sequential_fallback_preserving_agent2_and_db_interrupt(test_settings):
    """Agent 1 hits 503 during parallel run; Agent 2 succeeds ONCE and is NOT re-run; full workflow completes."""

    class Parallel503Gemini(FakeGeminiService):
        def __init__(self):
            super().__init__()
            self.a1_calls = 0
            self.a2_calls = 0

        def generate_structured(self, *, prompt, system_instruction, response_model, temperature=None, agent_name="GeminiService"):
            if response_model is ResumeAnalysis:
                self.a1_calls += 1
                if self.a1_calls == 1:
                    raise GeminiServiceUnavailableError("HTTP 503 high demand")
                return build_sample_resume_analysis()
            if response_model is JobDescriptionAnalysis:
                self.a2_calls += 1
                return build_sample_jd_analysis()
            return super().generate_structured(
                prompt=prompt,
                system_instruction=system_instruction,
                response_model=response_model,
                temperature=temperature,
                agent_name=agent_name,
            )

    gemini = Parallel503Gemini()
    db = DatabaseService(test_settings.sqlite_db_path)
    wf = ResumeTailorWorkflow(settings=test_settings, gemini_service=gemini)
    sid = "wf-503-full-cycle"

    s1 = wf.start(
        session_id=sid,
        resume_text_input=SAMPLE_RESUME_TEXT,
        job_description_text=SAMPLE_JD_TEXT,
        execution_mode="parallel",
        auto_fallback=True,
    )
    assert s1["fallback_used"] is True
    assert s1["has_failure"] is False
    assert gemini.a1_calls == 2
    assert gemini.a2_calls == 1  # Preserved! Never re-executed!
    assert "__interrupt__" not in s1
    assert s1["pending_interrupt"]["interrupt_type"] == "initial_review"
    assert s1["ats_report"] is None
    db.save_workflow_state(sid, s1)

    s2 = wf.resume(session_id=sid, payload={"action": "skip_qc"})
    assert s2["pending_interrupt"]["interrupt_type"] == "human_review"
    assert s2["ats_report"] is None
    assert s2["agent_statuses"]["agent_4_quality_checker"]["status"] == AgentStatus.SKIPPED.value
    db.save_workflow_state(sid, s2)

    s3 = wf.resume(session_id=sid, payload={"action": "approve"})
    assert s3["is_approved"] is True
    assert s3["is_interrupted"] is False
    assert s3["ats_report"] is not None
    assert s3["exports_ready"] is True
    db.save_workflow_state(sid, s3)

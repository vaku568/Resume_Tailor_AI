"""Tests for disconnect retries, permanent error short-circuit, sequential/parallel modes, and targeted retry."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import httpx
import pytest

from graph.workflow import ResumeTailorWorkflow
from models.schemas import AgentStatus, JobDescriptionAnalysis, ResumeAnalysis, TailoringAgentResponse
from services.gemini_service import (
    GeminiConfigurationError,
    GeminiNetworkError,
    GeminiService,
    _is_permanent_config_error,
    _is_transient_error,
)
from tests.conftest import (
    FakeGeminiService,
    SAMPLE_JD_TEXT,
    SAMPLE_RESUME_TEXT,
    build_sample_jd_analysis,
    build_sample_resume_analysis,
    build_sample_tailored_resume,
)


def test_server_disconnected_is_classified_as_transient():
    exc = httpx.RemoteProtocolError("Server disconnected without sending a response.")
    assert _is_transient_error(exc) is True
    assert _is_transient_error(RuntimeError("Server disconnected without sending a response.")) is True
    assert _is_transient_error(httpx.ReadTimeout("timed out")) is True
    assert _is_transient_error(httpx.ConnectError("connection refused")) is True


def test_permanent_auth_and_404_not_retried():
    assert _is_permanent_config_error(RuntimeError("401 UNAUTHENTICATED API_KEY_INVALID")) is True
    assert _is_permanent_config_error(RuntimeError("403 PERMISSION_DENIED")) is True
    assert _is_permanent_config_error(RuntimeError("404 NOT_FOUND model no longer available")) is True
    assert _is_transient_error(RuntimeError("401 UNAUTHENTICATED API_KEY_INVALID")) is False


def test_retry_after_temporary_server_disconnect_succeeds(test_settings, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyValidDummyTestKey1234567890ABCD")
    monkeypatch.setenv("GEMINI_MAX_RETRIES", "3")
    svc = GeminiService(settings=test_settings.__class__(**{**test_settings.__dict__, "gemini_max_retries": 3}))

    attempts = {"count": 0}

    def fake_generate_content(**kwargs):
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise httpx.RemoteProtocolError("Server disconnected without sending a response.")
        return SimpleNamespace(text="OK")

    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=fake_generate_content), close=lambda: None)

    with patch.object(svc, "_build_client", return_value=fake_client), patch("services.gemini_service.time.sleep"):
        result = svc.generate_text(
            prompt="Say OK",
            system_instruction="Test",
            agent_name="Agent 1 — Resume Analyzer",
        )
    assert result == "OK"
    assert attempts["count"] == 2


def test_persistent_network_failure_raises_gemini_network_error(test_settings, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyValidDummyTestKey1234567890ABCD")
    svc = GeminiService(settings=test_settings.__class__(**{**test_settings.__dict__, "gemini_max_retries": 2}))

    attempts = {"count": 0}

    def always_disconnect(**kwargs):
        attempts["count"] += 1
        raise httpx.RemoteProtocolError("Server disconnected without sending a response.")

    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=always_disconnect), close=lambda: None)

    with patch.object(svc, "_build_client", return_value=fake_client), patch("services.gemini_service.time.sleep"):
        with pytest.raises(GeminiNetworkError, match="Server disconnected"):
            svc.generate_text(
                prompt="Say OK",
                system_instruction="Test",
                agent_name="Agent 1 — Resume Analyzer",
            )
    assert attempts["count"] == 2


def test_permanent_401_fails_on_first_attempt_without_retry(test_settings, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaSyValidDummyTestKey1234567890ABCD")
    svc = GeminiService(settings=test_settings.__class__(**{**test_settings.__dict__, "gemini_max_retries": 4}))

    attempts = {"count": 0}

    def auth_error(**kwargs):
        attempts["count"] += 1
        raise RuntimeError("401 UNAUTHENTICATED: API_KEY_INVALID")

    fake_client = SimpleNamespace(models=SimpleNamespace(generate_content=auth_error), close=lambda: None)

    with patch.object(svc, "_build_client", return_value=fake_client), patch("services.gemini_service.time.sleep"):
        with pytest.raises(GeminiConfigurationError, match="authentication failed"):
            svc.generate_text(prompt="Say OK", system_instruction="Test", agent_name="HealthCheck")
    assert attempts["count"] == 1


def test_sequential_mode_runs_cleanly(test_settings, fake_gemini):
    wf = ResumeTailorWorkflow(settings=test_settings, gemini_service=fake_gemini)
    state = wf.start(
        session_id="wf-seq-1",
        resume_text_input=SAMPLE_RESUME_TEXT,
        job_description_text=SAMPLE_JD_TEXT,
        execution_mode="sequential",
    )
    assert state["analysis_execution_mode"] == "sequential"
    assert state["has_failure"] is False
    assert state["agent_statuses"]["agent_1_resume_analyzer"]["status"] == AgentStatus.COMPLETED.value
    assert state["agent_statuses"]["agent_2_job_analyzer"]["status"] == AgentStatus.COMPLETED.value
    assert state["agent_statuses"]["agent_3_resume_tailor"]["status"] == AgentStatus.COMPLETED.value
    call_order = [c["model"] for c in fake_gemini.calls]
    assert call_order[:3] == ["ResumeAnalysis", "JobDescriptionAnalysis", "TailoringAgentResponse"]


def test_parallel_mode_auto_fallback_preserves_completed_agent(test_settings):
    """Agent 1 disconnects once in parallel mode; Agent 2 succeeds and is NOT re-run during fallback."""
    class FlakyParallelGemini(FakeGeminiService):
        def __init__(self):
            super().__init__()
            self.a1_calls = 0
            self.a2_calls = 0

        def generate_structured(self, *, prompt, system_instruction, response_model, temperature=None, agent_name="GeminiService"):
            if response_model is ResumeAnalysis:
                self.a1_calls += 1
                if self.a1_calls == 1:
                    raise GeminiNetworkError("Server disconnected without sending a response.")
                return build_sample_resume_analysis()
            if response_model is JobDescriptionAnalysis:
                self.a2_calls += 1
                return build_sample_jd_analysis()
            if response_model is TailoringAgentResponse:
                return super().generate_structured(
                    prompt=prompt,
                    system_instruction=system_instruction,
                    response_model=response_model,
                    temperature=temperature,
                )
            return super().generate_structured(
                prompt=prompt,
                system_instruction=system_instruction,
                response_model=response_model,
                temperature=temperature,
            )

    flaky = FlakyParallelGemini()
    wf = ResumeTailorWorkflow(settings=test_settings, gemini_service=flaky)
    state = wf.start(
        session_id="wf-par-fallback",
        resume_text_input=SAMPLE_RESUME_TEXT,
        job_description_text=SAMPLE_JD_TEXT,
        execution_mode="parallel",
        auto_fallback=True,
    )
    assert state["fallback_used"] is True
    assert state["has_failure"] is False
    assert state["current_resume"] is not None
    assert flaky.a1_calls == 2  # Failed once, retried in sequential fallback
    assert flaky.a2_calls == 1  # Preserved! Never re-executed!
    assert state["agent_statuses"]["agent_3_resume_tailor"]["status"] == AgentStatus.COMPLETED.value


def test_manual_retry_failed_agents_preserves_agent2(test_settings):
    """When auto_fallback=False and Agent 1 fails, manual retry runs ONLY Agent 1 + Agent 3."""
    class ManualRetryGemini(FakeGeminiService):
        def __init__(self):
            super().__init__()
            self.a1_calls = 0
            self.a2_calls = 0

        def generate_structured(self, *, prompt, system_instruction, response_model, temperature=None, agent_name="GeminiService"):
            if response_model is ResumeAnalysis:
                self.a1_calls += 1
                if self.a1_calls == 1:
                    raise GeminiNetworkError("Server disconnected without sending a response.")
                return build_sample_resume_analysis()
            if response_model is JobDescriptionAnalysis:
                self.a2_calls += 1
                return build_sample_jd_analysis()
            return super().generate_structured(
                prompt=prompt,
                system_instruction=system_instruction,
                response_model=response_model,
                temperature=temperature,
            )

    mock = ManualRetryGemini()
    wf = ResumeTailorWorkflow(settings=test_settings, gemini_service=mock)
    failed = wf.start(
        session_id="wf-manual-retry",
        resume_text_input=SAMPLE_RESUME_TEXT,
        job_description_text=SAMPLE_JD_TEXT,
        execution_mode="parallel",
        auto_fallback=False,
    )
    assert failed["has_failure"] is True
    assert failed["jd_analysis"] is not None
    assert failed["resume_analysis"] is None
    assert mock.a1_calls == 1
    assert mock.a2_calls == 1

    recovered = wf.retry_failed_agents(session_id="wf-manual-retry", current_state=failed)
    assert recovered["has_failure"] is False
    assert recovered["current_resume"] is not None
    assert mock.a1_calls == 2
    assert mock.a2_calls == 1  # Preserved!

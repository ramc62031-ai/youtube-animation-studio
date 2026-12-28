"""Tests for the 9-agent orchestrator, retries, and strict missing-key gating."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.agents.base import run_with_retry
from app.agents.orchestrator import StudioOrchestrator
from app.database import StudioDatabase
from app.providers.llm import MissingCredentialsError
from app.security import SecretVault


def test_preproduction_template_and_render_gate(tmp_path: Path, monkeypatch) -> None:
    for k in ("GEMINI_API_KEY", "OPENAI_API_KEY", "RUNWAY_API_KEY", "REPLICATE_API_TOKEN"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("app.agents.base.PROJECTS_DIR", tmp_path / "projects")

    db = StudioDatabase(tmp_path / "studio.db")
    vault = SecretVault(tmp_path / ".secret.key", tmp_path / "secrets.enc.json")
    orch = StudioOrchestrator(database=db, secret_vault=vault)

    proj = db.create_project(
        {
            "story_idea": "आरव ने एक चमकती सौर पतंग बनाई जो रात में भी उड़ती है",
            "video_format": "shorts",
            "target_duration": 30,
            "character_ids": ["char_aarav", "char_chikoo"],
        }
    )

    job = orch.start_preproduction(proj["id"], allow_template_draft=True, background=False)
    assert job["status"] == "completed"
    assert job["progress"] == 100

    loaded = db.get_project(proj["id"], include_scenes=True)
    assert loaded is not None
    assert loaded["generation_mode"] == "template_draft"
    assert loaded["status"] == "ready_to_render"
    assert len(loaded["scenes"]) >= 3
    assert loaded["youtube"].get("titles")
    assert loaded["final_video_verified"] is False

    # Hard gate: render MUST raise MissingCredentialsError when no video API key exists.
    with pytest.raises(MissingCredentialsError):
        orch.start_render(proj["id"], background=False)


def test_retry_helper_recovers_transient_errors() -> None:
    calls = {"n": 0}

    def flaky() -> str:
        calls["n"] += 1
        if calls["n"] < 3:
            raise RuntimeError("transient 503")
        return "ok"

    result = run_with_retry(flaky, max_retries=2, base_delay=0.01)
    assert result == "ok"
    assert calls["n"] == 3


def test_retry_helper_does_not_retry_missing_credentials() -> None:
    calls = {"n": 0}

    def missing() -> None:
        calls["n"] += 1
        raise MissingCredentialsError("GEMINI_API_KEY", "Gemini Omni")

    with pytest.raises(MissingCredentialsError):
        run_with_retry(missing, max_retries=3, base_delay=0.01)
    assert calls["n"] == 1

"""End-to-end FastAPI REST contract tests."""

from __future__ import annotations

import time
import zipfile
from io import BytesIO
from pathlib import Path

from fastapi.testclient import TestClient

from app.agents.orchestrator import StudioOrchestrator
from app.database import StudioDatabase
from app.main import app
from app.security import SecretVault


def test_api_end_to_end_without_video_key(tmp_path: Path, monkeypatch) -> None:
    for k in ("GEMINI_API_KEY", "OPENAI_API_KEY", "RUNWAY_API_KEY", "REPLICATE_API_TOKEN", "ELEVENLABS_API_KEY"):
        monkeypatch.delenv(k, raising=False)

    # Isolate database, vault, and project dir so tests never read user secrets or real data.
    iso_db = StudioDatabase(tmp_path / "api_test.db")
    iso_vault = SecretVault(tmp_path / ".secret.key", tmp_path / "secrets.enc.json")
    iso_orch = StudioOrchestrator(database=iso_db, secret_vault=iso_vault)
    monkeypatch.setattr("app.main.db", iso_db)
    monkeypatch.setattr("app.main.vault", iso_vault)
    monkeypatch.setattr("app.main.orchestrator", iso_orch)
    monkeypatch.setattr("app.agents.base.PROJECTS_DIR", tmp_path / "projects")
    monkeypatch.setattr("app.utils.exporter.PROJECTS_DIR", tmp_path / "projects")

    client = TestClient(app)

    # 1. Health & frontend shell.
    h = client.get("/api/health")
    assert h.status_code == 200
    assert h.json()["ffmpeg_available"] is True
    assert len(h.json()["agents"]) == 9
    assert client.get("/").status_code == 200

    # 2. Settings report missing video credentials cleanly.
    s = client.get("/api/settings")
    assert s.status_code == 200
    assert s.json()["readiness"]["video_ready"] is False

    # 3. Create project.
    p_resp = client.post(
        "/api/projects",
        json={
            "title": "API Smoke Test Story",
            "story_idea": "आरव और चीकू ने जादुई बगीचे में चमकता पौधा खोजा",
            "video_format": "shorts",
            "target_duration": 30,
            "character_ids": ["char_aarav", "char_chikoo"],
        },
    )
    assert p_resp.status_code == 201
    proj_id = p_resp.json()["project"]["id"]

    # 4. Run pre-production (explicit template draft without LLM key).
    pre = client.post(f"/api/projects/{proj_id}/preproduce", json={"allow_template_draft": True})
    assert pre.status_code == 202
    job_id = pre.json()["job"]["id"]
    for _ in range(30):
        jr = client.get(f"/api/jobs/{job_id}").json()["job"]
        if jr["status"] != "running":
            break
        time.sleep(0.1)
    assert jr["status"] == "completed"

    # 5. Render MUST fail with HTTP 428 (never fakes video!).
    ren = client.post(f"/api/projects/{proj_id}/render", json={})
    assert ren.status_code == 428
    assert ren.json()["error"] == "missing_api_credentials"

    # 6. /video MUST return 404 when no verified MP4 exists.
    vid = client.get(f"/api/projects/{proj_id}/video")
    assert vid.status_code == 404

    # 7. Export ZIP succeeds and excludes any secrets.
    zr = client.get(f"/api/projects/{proj_id}/export/zip")
    assert zr.status_code == 200
    with zipfile.ZipFile(BytesIO(zr.content), "r") as zf:
        names = zf.namelist()
        assert "project/script.md" in names
        assert "project/character-bible.md" in names
        assert "production/asset-manifest.csv" in names
        assert "exports/final.mp4" not in names

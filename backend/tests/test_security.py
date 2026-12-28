"""Tests for encrypted SecretVault, masking, permissions, and secret-free ZIP export."""

from __future__ import annotations

import stat
import zipfile
from pathlib import Path

from app.security import SecretVault, mask_secret
from app.utils.exporter import export_project_zip


def test_secret_vault_encrypts_and_masks(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    key_path = tmp_path / ".secret.key"
    vault_path = tmp_path / "secrets.enc.json"
    v = SecretVault(key_path=key_path, vault_path=vault_path)

    fake_key = "AIzaSyTEST-SUPER-SECRET-1234567890"
    v.set_secrets({"GEMINI_API_KEY": fake_key})

    # Plaintext key must NEVER appear in the encrypted vault file.
    raw_disk = vault_path.read_text(encoding="utf-8")
    assert fake_key not in raw_disk
    assert v.get_secret("GEMINI_API_KEY") == fake_key
    assert v.get_secret_source("GEMINI_API_KEY") == "vault"

    # File permissions must be user-only 0600.
    mode = stat.S_IMODE(key_path.stat().st_mode)
    assert mode == 0o600

    # Public API status must return masked value only.
    status = v.get_public_status()
    assert status["keys"]["GEMINI_API_KEY"]["configured"] is True
    assert status["keys"]["GEMINI_API_KEY"]["masked"] == mask_secret(fake_key)
    assert fake_key not in str(status)
    assert status["readiness"]["video_ready"] is True

    # Clearing removes vault entry.
    v.set_secrets({"GEMINI_API_KEY": ""})
    assert v.get_secret("GEMINI_API_KEY") == ""
    assert v.get_public_status()["readiness"]["video_ready"] is False


def test_export_zip_excludes_secrets(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("app.utils.exporter.PROJECTS_DIR", tmp_path)
    project = {
        "id": "proj_testzip",
        "title": "Test Export",
        "story_idea": "Aarav builds a kite",
        "video_format": "shorts",
        "target_duration": 30,
        "language": "hi",
        "story": {"hook": "नमस्ते!", "synopsis": "एक कहानी", "moral": "दोस्ती"},
        "world_bible": [],
        "youtube": {"titles": ["T1"]},
        "qc": {},
    }
    scenes = [
        {
            "id": "sc_1",
            "scene_number": 1,
            "title": "Hook",
            "duration_sec": 6.0,
            "video_status": "pending",
            "voice_status": "pending",
            "sfx_status": "pending",
            "video_prompt": "Aarav in sunlit courtyard",
            "negative_prompt": "no watermark",
            "dialogue_hi": "चलो उड़ते हैं!",
        }
    ]
    zip_path = export_project_zip(project, scenes, [])
    assert zip_path.is_file()
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = zf.namelist()
        assert "project/script.md" in names
        assert "production/asset-manifest.csv" in names
        assert "prompts/scenes/scene_01.txt" in names
        assert not any(".env" in n or "secret" in n.lower() for n in names)

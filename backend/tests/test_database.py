"""Tests for SQLite persistence layer."""

from __future__ import annotations

from pathlib import Path

from app.database import StudioDatabase


def test_database_seeds_starters_and_crud(tmp_path: Path) -> None:
    db = StudioDatabase(tmp_path / "test_studio.db")
    chars = db.list_characters()
    assert len(chars) == 3
    ids = {c["id"] for c in chars}
    assert {"char_aarav", "char_chikoo", "char_dadi"}.issubset(ids)

    proj = db.create_project(
        {
            "story_idea": "आरव और चीकू का मज़ेदार विज्ञान प्रयोग",
            "video_format": "shorts",
            "target_duration": 30,
            "language": "hi",
            "character_ids": ["char_aarav", "char_chikoo"],
        }
    )
    assert proj["id"].startswith("proj_")
    assert proj["final_video_verified"] is False

    scenes = db.replace_scenes(
        proj["id"],
        [
            {
                "scene_number": 1,
                "title": "Opening",
                "duration_sec": 6.0,
                "dialogue_hi": "देखो चीकू!",
                "video_prompt": "Aarav waves at Chikoo",
            }
        ],
    )
    assert len(scenes) == 1
    assert scenes[0]["dialogue_hi"] == "देखो चीकू!"

    updated = db.update_scene(scenes[0]["id"], {"duration_sec": 7.5})
    assert updated is not None and updated["duration_sec"] == 7.5

    assert db.delete_project(proj["id"]) is True
    assert db.get_project(proj["id"]) is None

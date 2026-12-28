"""Real FFmpeg VideoEditingAgent, MusicSfxAgent, and QualityControlAgent integration tests.

Uses FFmpeg's built-in testsrc generator strictly inside pytest tmp_path to verify
real 9:16 and 16:9 encoding, audio mixing, Devanagari ASS subtitle burn-in,
ffprobe verification, and black-frame/silence QC scans.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.agents.base import AgentContext
from app.agents.music_sfx import MusicSfxAgent
from app.agents.quality_control import QualityControlAgent
from app.agents.video_editor import VideoEditingAgent
from app.database import StudioDatabase
from app.providers.audio import AudioSfxProvider
from app.providers.llm import LLMProvider
from app.providers.tts import HindiTTSProvider
from app.providers.video import VideoGenerationProvider
from app.security import SecretVault
from app.utils.ffmpeg import ffprobe_inspect


def _make_ffmpeg_fixture_clip(dest: Path, w: int = 640, h: int = 360, dur: float = 2.0, freq: int = 440) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=duration={dur}:size={w}x{h}:rate=24",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency={freq}:duration={dur}",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(dest),
    ]
    subprocess.run(cmd, check=True)
    return dest


def _make_fixture_voice(dest: Path, dur: float = 1.6, freq: int = 320) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency={freq}:duration={dur}",
        "-c:a",
        "libmp3lame",
        str(dest),
    ]
    subprocess.run(cmd, check=True)
    return dest


@pytest.mark.parametrize(
    "video_format,exp_w,exp_h",
    [
        ("shorts", 1080, 1920),
        ("long", 1920, 1080),
    ],
)
def test_real_ffmpeg_assembly_and_qc(tmp_path: Path, monkeypatch, video_format: str, exp_w: int, exp_h: int) -> None:
    monkeypatch.setattr("app.agents.base.PROJECTS_DIR", tmp_path / "projects")
    db = StudioDatabase(tmp_path / "studio.db")
    vault = SecretVault(tmp_path / ".secret.key", tmp_path / "secrets.enc.json")

    proj = db.create_project(
        {
            "title": f"FFmpeg {video_format} test",
            "story_idea": "Testing real FFmpeg pipeline assembly",
            "video_format": video_format,
            "target_duration": 30 if video_format == "shorts" else 60,
        }
    )
    clip1 = _make_ffmpeg_fixture_clip(tmp_path / f"{video_format}_c1.mp4", dur=2.0, freq=440)
    clip2 = _make_ffmpeg_fixture_clip(tmp_path / f"{video_format}_c2.mp4", dur=2.0, freq=520)
    voice1 = _make_fixture_voice(tmp_path / f"{video_format}_v1.mp3", dur=1.6, freq=300)

    scenes = db.replace_scenes(
        proj["id"],
        [
            {
                "scene_number": 1,
                "title": "Hook",
                "duration_sec": 2.2,
                "speaker": "Aarav",
                "dialogue_hi": "नमस्ते दोस्तों! आज कुछ कमाल होने वाला है!",
                "music_mood": "playful",
                "video_prompt": "Test shot 1",
            },
            {
                "scene_number": 2,
                "title": "Ending",
                "duration_sec": 2.2,
                "speaker": "Narrator",
                "narration_hi": "साथ मिलकर हर मुश्किल आसान हो जाती है।",
                "music_mood": "heartwarming",
                "video_prompt": "Test shot 2",
            },
        ],
    )
    db.update_scene(scenes[0]["id"], {"video_path": str(clip1), "video_status": "completed", "voice_path": str(voice1), "voice_status": "completed", "voice_duration_sec": 1.6})
    db.update_scene(scenes[1]["id"], {"video_path": str(clip2), "video_status": "completed"})
    db.update_project(proj["id"], {"youtube": {"titles": ["Test"], "description": "Desc"}})

    ctx = AgentContext(
        project_id=proj["id"],
        db=db,
        vault=vault,
        llm=LLMProvider(vault),
        video=VideoGenerationProvider(vault),
        tts=HindiTTSProvider(vault),
        audio=AudioSfxProvider(vault),
        options={"include_subtitles": True, "music_volume": 0.18},
    )

    music_res = MusicSfxAgent().run(ctx)
    assert Path(music_res["music_path"]).is_file()

    edit_res = VideoEditingAgent().run(ctx)
    final_mp4 = Path(edit_res["final_video_path"])
    assert final_mp4.is_file()

    meta = ffprobe_inspect(final_mp4)
    assert meta["has_video"] is True
    assert meta["has_audio"] is True
    assert meta["width"] == exp_w
    assert meta["height"] == exp_h
    assert meta["fps"] == 24.0
    assert meta["duration_sec"] >= 4.0

    qc_res = QualityControlAgent().run(ctx)
    assert qc_res["verified_mp4"] is True
    assert qc_res["overall"] in ("pass", "verified_with_warnings")
    loaded = db.get_project(proj["id"])
    assert loaded is not None and loaded["final_video_verified"] is True

"""Pydantic schemas for REST endpoints and inter-agent payloads."""

from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field


class CharacterCreate(BaseModel):
    id: Optional[str] = None
    name: str = Field(..., min_length=1, max_length=80)
    role: str = Field(default="protagonist", max_length=60)
    age_category: str = Field(default="child", max_length=40)
    appearance: str = Field(default="", max_length=1200)
    outfit: str = Field(default="", max_length=600)
    color_palette: str = Field(default="warm marigold, teal, cream", max_length=200)
    personality: str = Field(default="", max_length=600)
    voice_style: str = Field(default="energetic, warm Hindi child voice", max_length=300)
    tts_voice: str = Field(default="hi-IN-MadhurNeural", max_length=120)
    accent_color: str = Field(default="#E8A035", max_length=24)
    master_prompt: str = Field(default="", max_length=2000)
    negative_prompt: str = Field(default="", max_length=1000)
    is_starter: bool = False


class CharacterUpdate(BaseModel):
    name: Optional[str] = None
    role: Optional[str] = None
    age_category: Optional[str] = None
    appearance: Optional[str] = None
    outfit: Optional[str] = None
    color_palette: Optional[str] = None
    personality: Optional[str] = None
    voice_style: Optional[str] = None
    tts_voice: Optional[str] = None
    accent_color: Optional[str] = None
    master_prompt: Optional[str] = None
    negative_prompt: Optional[str] = None


class ProjectCreate(BaseModel):
    title: Optional[str] = Field(default=None, max_length=140)
    story_idea: str = Field(..., min_length=5, max_length=3000)
    video_format: Literal["shorts", "long"] = "shorts"
    target_duration: int = Field(default=30, ge=10, le=600)
    language: str = Field(default="hi", max_length=12)
    tone: str = Field(default="heartwarming adventure", max_length=80)
    audience: str = Field(default="family-friendly", max_length=80)
    visual_style: Optional[str] = None
    character_ids: List[str] = Field(default_factory=list)


class ProjectUpdate(BaseModel):
    title: Optional[str] = None
    story_idea: Optional[str] = None
    video_format: Optional[Literal["shorts", "long"]] = None
    target_duration: Optional[int] = Field(default=None, ge=10, le=600)
    language: Optional[str] = None
    tone: Optional[str] = None
    audience: Optional[str] = None
    visual_style: Optional[str] = None
    character_ids: Optional[List[str]] = None


class SceneUpdate(BaseModel):
    title: Optional[str] = None
    duration_sec: Optional[float] = Field(default=None, ge=2.0, le=15.0)
    location: Optional[str] = None
    framing: Optional[str] = None
    camera_movement: Optional[str] = None
    action: Optional[str] = None
    lighting_mood: Optional[str] = None
    speaker: Optional[str] = None
    dialogue_hi: Optional[str] = None
    narration_hi: Optional[str] = None
    sfx_cue: Optional[str] = None
    music_mood: Optional[str] = None
    transition: Optional[str] = None
    video_prompt: Optional[str] = None
    negative_prompt: Optional[str] = None
    character_ids: Optional[List[str]] = None


class SettingsUpdate(BaseModel):
    secrets: Dict[str, Optional[str]] = Field(default_factory=dict)
    config: Dict[str, str] = Field(default_factory=dict)


class PreproduceRequest(BaseModel):
    allow_template_draft: bool = True


class RenderRequest(BaseModel):
    include_subtitles: bool = True
    regenerate_existing: bool = False
    music_volume: float = Field(default=0.18, ge=0.0, le=0.6)
    video_provider_override: Optional[str] = None
    max_retries: int = Field(default=2, ge=0, le=5)


class RetrySceneRequest(BaseModel):
    target: Literal["video", "voice", "both"] = "video"
    max_retries: int = Field(default=2, ge=0, le=5)


class ConnectionTestRequest(BaseModel):
    provider: str

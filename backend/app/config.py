"""Application configuration, filesystem paths, and provider catalog."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Any

STUDIO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("STUDIO_DATA_DIR", STUDIO_ROOT / "data"))
PROJECTS_DIR = DATA_DIR / "projects"
CHARACTER_UPLOADS_DIR = DATA_DIR / "characters"
DB_PATH = DATA_DIR / "studio.db"
SECRET_KEY_PATH = DATA_DIR / ".secret.key"
SECRETS_FILE_PATH = DATA_DIR / "secrets.enc.json"
FRONTEND_DIR = STUDIO_ROOT / "frontend"

# Ensure base runtime directories exist.
for _d in (DATA_DIR, PROJECTS_DIR, CHARACTER_UPLOADS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# Video format presets (strict YouTube specs).
FORMAT_SPECS: Dict[str, Dict[str, Any]] = {
    "shorts": {
        "label": "YouTube Shorts (9:16)",
        "aspect_ratio": "9:16",
        "width": 1080,
        "height": 1920,
        "runway_ratio": "720:1280",
        "fps": 24,
        "min_duration": 15,
        "max_duration": 60,
        "default_duration": 30,
        "recommended_clip_seconds": 6,
    },
    "long": {
        "label": "Long Video (16:9)",
        "aspect_ratio": "16:9",
        "width": 1920,
        "height": 1080,
        "runway_ratio": "1280:720",
        "fps": 24,
        "min_duration": 60,
        "max_duration": 600,
        "default_duration": 120,
        "recommended_clip_seconds": 8,
    },
}

DEFAULT_LANGUAGE = "hi"
DEFAULT_VISUAL_STYLE = (
    "Original Pixar-inspired stylized 3D CGI cartoon animation, expressive "
    "faces, warm cinematic global illumination, subsurface scattering skin, "
    "tactile fabric and wood textures, subtle depth of field, appealing "
    "silhouettes, smooth 24fps film motion, family-friendly tone, no text, no watermarks"
)

DEFAULT_NEGATIVE_CONTINUITY = (
    "no face redesign, no outfit or color changes, no extra unplanned characters, "
    "no duplicated limbs or distorted hands, no text, no logos, no watermarks, "
    "no sudden location or lighting jumps, no flicker, no jitter, no inconsistent scale"
)

# API keys managed by the encrypted secret vault (never exposed in full).
MANAGED_SECRET_KEYS = [
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "RUNWAY_API_KEY",
    "REPLICATE_API_TOKEN",
    "ELEVENLABS_API_KEY",
]

# Non-secret provider preferences stored alongside encrypted secrets.
MANAGED_CONFIG_DEFAULTS: Dict[str, str] = {
    "video_provider": os.environ.get("DEFAULT_VIDEO_PROVIDER", "gemini_omni"),
    "gemini_video_model": "gemini-omni-1.2-flash",
    "gemini_video_resolution": "720p",
    "runway_video_model": "gen4.5",
    "replicate_video_model": os.environ.get("REPLICATE_VIDEO_MODEL", "minimax/video-01"),
    "llm_provider": os.environ.get("DEFAULT_LLM_PROVIDER", "gemini"),
    "gemini_llm_model": "gemini-flash-lite-latest",
    "openai_llm_model": "gpt-4o-mini",
    "tts_provider": os.environ.get("DEFAULT_TTS_PROVIDER", "edge_tts"),
    "elevenlabs_voice_id": os.environ.get("ELEVENLABS_VOICE_ID", "JBFqnCBsd6RMkjVDRZzb"),
    "elevenlabs_tts_model": "eleven_multilingual_v2",
    "openai_tts_voice": "coral",
    "edge_tts_default_voice": "hi-IN-MadhurNeural",
    "sfx_provider": os.environ.get("DEFAULT_SFX_PROVIDER", "procedural"),
}

PROVIDER_CATALOG: Dict[str, Any] = {
    "video": [
        {
            "id": "gemini_omni",
            "name": "Google Gemini Omni 1.2 Flash",
            "required_key": "GEMINI_API_KEY",
            "models": ["gemini-omni-1.2-flash"],
            "supports_ref_images": True,
            "supports_native_audio": True,
            "clip_range_sec": [3, 15],
            "aspect_ratios": ["9:16", "16:9"],
            "docs_url": "https://aistudio.google.com/docs/omni",
            "notes": "Paid Gemini API tier required. Supports up to 6 reference images for character consistency and 3–15s clips with native audio.",
        },
        {
            "id": "runway",
            "name": "Runway Dev API",
            "required_key": "RUNWAY_API_KEY",
            "models": ["gen4.5", "gen4_turbo", "kling_4_flash"],
            "supports_ref_images": True,
            "supports_native_audio": False,
            "clip_range_sec": [4, 10],
            "aspect_ratios": ["9:16", "16:9"],
            "docs_url": "https://docs.dev.runwayml.com/",
            "notes": "Uses Runway developer credits (POST /v1/text_to_video or /v1/image_to_video).",
        },
        {
            "id": "replicate",
            "name": "Replicate Video API",
            "required_key": "REPLICATE_API_TOKEN",
            "models": ["minimax/video-01", "wan-video/wan-2.6-i2v"],
            "supports_ref_images": True,
            "supports_native_audio": False,
            "clip_range_sec": [5, 10],
            "aspect_ratios": ["9:16", "16:9"],
            "docs_url": "https://replicate.com/collections/text-to-video",
            "notes": "Runs configurable open/partner video models via Replicate predictions API.",
        },
    ],
    "llm": [
        {
            "id": "gemini",
            "name": "Google Gemini (Interactions API)",
            "required_key": "GEMINI_API_KEY",
            "models": ["gemini-flash-lite-latest", "gemini-flash-latest", "gemini-3.8-flash", "gemini-4-neon", "gemini-4-carbon"],
            "docs_url": "https://aistudio.google.com/docs/models",
        },
        {
            "id": "openai",
            "name": "OpenAI Chat Completions",
            "required_key": "OPENAI_API_KEY",
            "models": ["gpt-4o-mini", "gpt-4o"],
            "docs_url": "https://platform.openai.com/docs/models",
        },
    ],
    "tts": [
        {
            "id": "elevenlabs",
            "name": "ElevenLabs Multilingual Hindi TTS",
            "required_key": "ELEVENLABS_API_KEY",
            "models": ["eleven_multilingual_v2", "eleven_v4"],
            "docs_url": "https://elevenlabs.io/docs/api-reference/text-to-speech/convert",
        },
        {
            "id": "openai",
            "name": "OpenAI gpt-4o-mini-tts (Hindi)",
            "required_key": "OPENAI_API_KEY",
            "models": ["gpt-4o-mini-tts"],
            "docs_url": "https://developers.openai.com/api/docs/guides/text-to-speech",
        },
        {
            "id": "edge_tts",
            "name": "Microsoft Edge Neural Hindi TTS",
            "required_key": None,
            "models": ["hi-IN-MadhurNeural", "hi-IN-SwaraNeural"],
            "docs_url": "https://github.com/rany2/edge-tts",
            "notes": "No API key needed, requires outbound internet access to Microsoft Speech endpoints.",
        },
    ],
    "sfx": [
        {
            "id": "elevenlabs",
            "name": "ElevenLabs Sound Effects",
            "required_key": "ELEVENLABS_API_KEY",
            "models": ["eleven_text_to_sound_v2", "eleven_text_to_sound_v3"],
            "docs_url": "https://elevenlabs.io/docs/api-reference/text-to-sound-effects/convert",
        },
        {
            "id": "procedural",
            "name": "Procedural Royalty-Free Music Bed (Local Synth)",
            "required_key": None,
            "models": ["warm_marimba_pad_v1"],
            "notes": "Generates original royalty-free WAV background music locally based on scene mood (no external key required).",
        },
    ],
}

AGENT_DEFINITIONS = [
    {"id": "story_writer", "name": "Story Writer Agent", "stage": "preproduction", "order": 1, "description": "Creates original family-friendly Hindi story hook, premise, outline, and moral."},
    {"id": "character_designer", "name": "Character Design Agent", "stage": "preproduction", "order": 2, "description": "Builds consistent character bibles, master prompts, voice casting, and negative continuity prompts."},
    {"id": "script_planner", "name": "Script & Scene Planner Agent", "stage": "preproduction", "order": 3, "description": "Splits story into timed shots with camera moves, lighting, Hindi dialogue, and self-contained prompts."},
    {"id": "youtube_publisher", "name": "YouTube Publishing Agent", "stage": "preproduction", "order": 4, "description": "Prepares 3 title options, description, tags, hashtags, thumbnail prompt, and AI disclosure note."},
    {"id": "video_generator", "name": "Video Generation Agent", "stage": "production", "order": 5, "description": "Calls real video APIs (Gemini Omni / Runway / Replicate) and saves individual MP4 clips."},
    {"id": "hindi_voice", "name": "Hindi Voice Generation Agent", "stage": "production", "order": 6, "description": "Generates distinct Hindi character voices and narration synchronized to scene durations."},
    {"id": "music_sfx", "name": "Music & Sound Effects Agent", "stage": "production", "order": 7, "description": "Produces background music bed matching mood and per-scene sound effects."},
    {"id": "video_editor", "name": "Video Editing Agent", "stage": "production", "order": 8, "description": "Assembles clips via FFmpeg at 9:16/16:9 @ 24fps with ducked BGM and Devanagari subtitles."},
    {"id": "quality_control", "name": "Quality Control Agent", "stage": "production", "order": 9, "description": "Validates playable MP4 via ffprobe, scans black frames & silence, checks continuity."},
]

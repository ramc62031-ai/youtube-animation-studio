# Autonomous YouTube 3D Animation AI Studio — Architecture

## 1. System Overview

This studio converts a plain text story idea into a verified, playable YouTube MP4 video (9:16 Shorts or 16:9 Long-form) in **Hindi** (default) with Pixar-inspired original 3D cartoon aesthetics, character continuity, synchronized dialogue, background music, subtitles, quality control checks, and YouTube publishing metadata.

**Strict Integrity Principle:** No video clip or MP4 is ever faked or simulated. Actual video generation requires a configured, real video-generation API credential (`GEMINI_API_KEY`, `RUNWAY_API_KEY`, or `REPLICATE_API_TOKEN`). When credentials are missing, the studio surfaces a clear configuration screen and returns HTTP `428 Precondition Required` from the render endpoint.

```text
+-------------------------------------------------------------------------+
|                    Studio Dashboard (Vanilla ES + CSS)                  |
|  Projects | Story & Script | Characters | Storyboard | Preview | Keys   |
+------------------------------------+------------------------------------+
                                     | REST JSON + File Streams + Polling
+------------------------------------v------------------------------------+
|                     FastAPI Backend (backend/app)                       |
|  - Security Vault (Fernet encryption, 0600 key, masked responses)       |
|  - SQLite Persistence (projects, characters, scenes, jobs, events)      |
|  - Background Orchestrator (async task tracking, retry, resume)         |
+------------------------------------+------------------------------------+
                                     |
+------------------------------------v------------------------------------+
|                        9-Agent Production Team                          |
|  1. StoryWriterAgent        -> Hindi hook, outline, moral, synopsis     |
|  2. ScriptPlannerAgent      -> Scene/shot list, camera, transitions     |
|  3. CharacterDesignAgent    -> Character bible, master/negative prompts |
|  4. VideoGenerationAgent    -> Real API clip gen (Gemini Omni / Runway  |
|                                / Replicate) + local clip storage        |
|  5. HindiVoiceAgent         -> ElevenLabs / OpenAI TTS / Edge Neural    |
|  6. MusicSfxAgent           -> ElevenLabs SFX / procedural WAV score    |
|  7. VideoEditingAgent       -> FFmpeg normalize, concat, duck, ASS subs |
|  8. YouTubePublisherAgent   -> Titles, description, tags, thumb prompt  |
|  9. QualityControlAgent     -> ffprobe, black/silence check, continuity |
+------------------------------------+------------------------------------+
                                     |
+------------------------------------v------------------------------------+
|                 External Real APIs & Local Media Engine                 |
|  - Gemini Interactions API (gemini-3.8-flash text, gemini-omni-1.2-flash|
|    video with native audio & up to 6 reference images)                  |
|  - Runway Dev API (gen4.5 / gen4_turbo / kling_4_flash)                 |
|  - Replicate API (minimax/video-01, wan-video/*, configurable slug)     |
|  - OpenAI API (gpt-4o-mini LLM, gpt-4o-mini-tts Hindi, gpt-image-1)     |
|  - ElevenLabs API (eleven_multilingual_v2 TTS, eleven_text_to_sound_v2) |
|  - FFmpeg 6.1 + FFprobe + Noto Sans Devanagari (local assembly & QC)    |
+-------------------------------------------------------------------------+
```

## 2. Directory Structure

```text
youtube-animation-studio/
├── ARCHITECTURE.md
├── README.md
├── .env.example
├── start.sh
├── backend/
│   ├── requirements.txt
│   ├── pytest.ini
│   ├── app/
│   │   ├── main.py                  # FastAPI routes & static frontend serving
│   │   ├── config.py                # Paths, constants, provider catalog
│   │   ├── security.py              # Fernet secret vault + masking + env merge
│   │   ├── database.py              # SQLite schema & repositories
│   │   ├── schemas.py               # Pydantic request/response contracts
│   │   ├── providers/
│   │   │   ├── llm.py               # Gemini Interactions + OpenAI Chat
│   │   │   ├── video.py             # Gemini Omni 1.2 Flash, Runway, Replicate
│   │   │   ├── tts.py               # ElevenLabs, OpenAI TTS, Edge Neural TTS
│   │   │   ├── audio.py             # ElevenLabs SFX + procedural WAV music bed
│   │   │   └── image.py             # OpenAI Images + Gemini Image (optional refs)
│   │   ├── agents/
│   │   │   ├── base.py              # BaseAgent contract, retries, status events
│   │   │   ├── story_writer.py
│   │   │   ├── script_planner.py
│   │   │   ├── character_designer.py
│   │   │   ├── video_generator.py
│   │   │   ├── hindi_voice.py
│   │   │   ├── music_sfx.py
│   │   │   ├── video_editor.py
│   │   │   ├── youtube_publisher.py
│   │   │   ├── quality_control.py
│   │   │   └── orchestrator.py      # Full pre-prod & full render coordinator
│   │   └── utils/
│   │       ├── ffmpeg.py            # ffprobe, normalize, concat, mix, ASS subs
│   │       ├── exporter.py          # ZIP project bundle (no secrets included)
│   │       └── templates.py         # Explicit offline draft pre-production builder
│   └── tests/
│       ├── test_security.py
│       ├── test_database.py
│       ├── test_agents_pipeline.py
│       ├── test_video_editor_ffmpeg.py
│       └── test_api.py
├── frontend/
│   ├── index.html
│   └── src/
│       ├── styles.css
│       ├── api.js
│       └── app.js
└── data/                            # Runtime data (gitignored)
    ├── .secret.key                  # 0600 Fernet key
    ├── secrets.enc.json             # Encrypted API keys & provider selection
    ├── studio.db                    # SQLite database
    └── projects/<project_id>/       # Clips, voice, music, subs, exports, manifest
```

## 3. Data & Asset Flow

1. **Project Creation:** User enters story idea, format (`shorts` 9:16 or `long` 16:9), target duration (seconds), language (`hi` default), and selects starter or custom characters.
2. **Pre-Production Pipeline (`POST /api/projects/{id}/preproduce`):**
   - Runs Agents 1 → 3 → 2 → 8 (Story → Character Bible → Script & Scene/Shot Plan → YouTube Package).
   - Uses live LLM API (`GEMINI_API_KEY` or `OPENAI_API_KEY`) when configured; if not configured, explicitly flags output as `template_draft` unless the user opts out or adds a key.
   - Persists story, world bible, character links, scenes with self-contained video prompts, negative continuity prompts, dialogue, and SFX cues.
3. **Production & Render Pipeline (`POST /api/projects/{id}/render`):**
   - **Hard Gate:** Checks for a valid video-generation API key. If absent, returns HTTP `428` with missing credential instructions.
   - Runs Agent 4 (Video clips saved individually to `data/projects/<id>/assets/video/scene_XX.mp4`), Agent 5 (Hindi voiceovers per scene), Agent 6 (Background score + SFX cues), Agent 7 (FFmpeg normalization to 1080×1920 or 1920×1080 @ 24 fps, ducked BGM mix, Noto Sans Devanagari ASS subtitles, final `exports/final.mp4`), Agent 9 (Quality Control via `ffprobe`, black-frame & silence scan, continuity audit).
   - Every agent records progress percentages, timestamps, attempts, and error messages into SQLite so the UI shows live progress and supports **single-scene or full-stage retry**.
4. **Honest Preview & Export:**
   - `/api/projects/{id}/video` only streams `exports/final.mp4` if the file exists on disk and passed `ffprobe` validation with video stream + non-zero duration.
   - `/api/projects/{id}/export/zip` bundles scripts, bibles, shot manifest CSV, prompts, subtitles, generated clips/audio, and final MP4 (if present) — strictly excluding any secrets or `.env` files.

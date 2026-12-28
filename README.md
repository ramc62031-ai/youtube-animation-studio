# Autonomous YouTube 3D Animation AI Studio (Katha3D Studio)

A complete, modular 9-agent AI animation studio that turns a plain text story idea into a verified, playable **Hindi 3D animated YouTube MP4** (9:16 Shorts or 16:9 Long-form).

## Core Integrity Guarantee

This application **never creates fake video clips, simulated renders, or placeholder MP4s**.
- Actual video clip generation calls real external APIs (**Google Gemini Omni 1.2 Flash**, **Runway Dev API**, or **Replicate Video API**).
- If video-generation API credentials are missing, the backend strictly returns HTTP `428 Precondition Required` and the dashboard opens the **API Settings** screen explaining exactly what key is needed.
- Final MP4 preview and export are unlocked **only** after `ffprobe` confirms a playable H.264/AAC MP4 file exists on disk.
- Without an LLM API key (`GEMINI_API_KEY` or `OPENAI_API_KEY`), pre-production can run in an explicitly labeled `template_draft` mode so you can explore the full studio workflow before adding live keys.

## Agent Team

1. **Story Writer Agent** — Original family-friendly Hindi story hook, outline, synopsis, and moral.
2. **Character Design Agent** — Locks reusable character bibles, master prompts, negative continuity prompts, and world locations.
3. **Script & Scene Planner Agent** — Breaks the story into timed, single-action shots with camera movement, lighting, Hindi dialogue, SFX cues, and self-contained generation prompts.
4. **YouTube Publishing Agent** — Prepares 3 title options, description, keywords, hashtags, thumbnail prompt, pinned comment, and AI-disclosure reminder.
5. **Video Generation Agent** — Dispatches real clip requests (with uploaded character reference images when available), tracks attempts, retries transient errors, and saves individual MP4 clips.
6. **Hindi Voice Generation Agent** — Synthesizes Hindi character voices (`ElevenLabs`, `OpenAI gpt-4o-mini-tts`, or `Edge Neural Hindi TTS`) and measures actual clip duration via `ffprobe`.
7. **Music & Sound Effects Agent** — Synthesizes an original royalty-free WAV background music bed matched to scene mood, plus optional AI sound effects via ElevenLabs.
8. **Video Editing Agent** — Uses FFmpeg to normalize clips to `1080×1920` (9:16 Shorts) or `1920×1080` (16:9 Long) at `24 fps`, synchronize Hindi voiceovers, mix ducked background music, burn crisp **Noto Sans Devanagari** ASS subtitles, and export `final.mp4`.
9. **Quality Control Agent** — Runs `ffprobe` stream validation, aspect-ratio verification, audio track checks, `blackdetect`, `silencedetect`, voice coverage, and prompt continuity checks.

## Prerequisites

- Python 3.11+
- `ffmpeg` and `ffprobe` installed on `PATH`
- Devanagari font for Hindi subtitles (`sudo apt-get install -y fonts-noto-core`)

## Quick Start

### macOS / Linux / WSL / Git Bash

```bash
cd youtube-animation-studio
pip install -r backend/requirements.txt
chmod +x start.sh
./start.sh
```

### Windows PowerShell

```powershell
cd youtube-animation-studio\backend
pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Then open **http://127.0.0.1:8000** in your browser.  
If port `8000` is already in use, run `STUDIO_PORT=8080 ./start.sh` (or pass `--port 8080` on Windows).

## API Key Configuration (Secure Vault)

Configure keys either inside the dashboard under **API Settings** (encrypted at rest using Fernet with a `0600` local key file in `data/.secret.key`, masked in all API responses, and excluded from ZIP exports) **or** via `.env` (see `.env.example`):

| Key | Purpose | Required For |
| --- | --- | --- |
| `GEMINI_API_KEY` | Google Gemini (`gemini-flash-lite-latest` default LLM; switchable in API Settings) + **Gemini Omni 1.2 Flash** (real video with native audio & up to 6 reference images) | Live Story Agents & Gemini Omni video |
| `RUNWAY_API_KEY` | Runway Dev API (`gen4.5`, `gen4_turbo`, `kling_4_flash`) | Runway video generation |
| `REPLICATE_API_TOKEN` | Replicate Video API (`minimax/video-01`, `wan-video/wan-2.6-i2v`, etc.) | Replicate video generation |
| `OPENAI_API_KEY` | `gpt-4o-mini` (LLM), `gpt-4o-mini-tts` (Hindi voice), `gpt-image-1` (optional character reference sheets) | Optional LLM / TTS / Reference Images |
| `ELEVENLABS_API_KEY` | `eleven_multilingual_v2` Hindi voiceover + `eleven_text_to_sound_v2` sound effects | Optional studio Hindi TTS & AI SFX |

> **Note:** At least **one** video-generation key (`GEMINI_API_KEY`, `RUNWAY_API_KEY`, or `REPLICATE_API_TOKEN`) is required to run **Generate Video**. Gemini Omni 1.2 Flash requires a paid Gemini API tier.

## Running Tests

```bash
cd youtube-animation-studio/backend
python3 -m pytest -v
```

Tests verify:
- Fernet secret encryption, `0600` permissions, masking, and secret-free ZIP exports
- SQLite CRUD and starter character seeding (`Aarav`, `Chikoo`, `Dadi`)
- 9-agent orchestrator, exponential-backoff retries, and strict `MissingCredentialsError` gating
- Real FFmpeg `9:16` Shorts and `16:9` Long-form assembly with Devanagari ASS subtitles, procedural WAV score, `ffprobe` inspection, and QC scans (using temporary pytest fixtures only)
- FastAPI REST contract including HTTP `428` render blocking and `404` unverified video protection

## Hosting Options

- **GitHub Pages (Static Preview Only):** `docs/index.html` is deployed via `.github/workflows/pages.yml` (`Settings → Pages → Source: GitHub Actions`). GitHub Pages cannot run Python/FastAPI, SQLite, encrypted key storage, or FFmpeg MP4 rendering.
- **Full Working Studio (Docker / Render / Cloud Run / Railway):** Use the included [Dockerfile](Dockerfile) or [render.yaml](render.yaml) to host the complete backend, dashboard, and FFmpeg assembly engine:
  ```bash
  docker build -t katha3d-studio .
  docker run -p 8000:8000 -v $(pwd)/data:/app/data katha3d-studio
  ```

## Project Architecture

See [ARCHITECTURE.md](ARCHITECTURE.md) for the complete module diagram and data flow.

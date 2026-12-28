"""FastAPI application entrypoint for Autonomous YouTube 3D Animation AI Studio."""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.agents.orchestrator import orchestrator
from app.config import (
    AGENT_DEFINITIONS,
    CHARACTER_UPLOADS_DIR,
    FORMAT_SPECS,
    FRONTEND_DIR,
    PROJECTS_DIR,
)
from app.database import db
from app.providers.image import ReferenceImageProvider
from app.providers.llm import LLMProvider, MissingCredentialsError, ProviderError
from app.providers.tts import HindiTTSProvider
from app.providers.video import VideoGenerationProvider
from app.schemas import (
    CharacterCreate,
    CharacterUpdate,
    ConnectionTestRequest,
    PreproduceRequest,
    ProjectCreate,
    ProjectUpdate,
    RenderRequest,
    RetrySceneRequest,
    SceneUpdate,
    SettingsUpdate,
)
from app.security import vault
from app.utils.exporter import export_project_zip

app = FastAPI(
    title="Autonomous YouTube 3D Animation AI Studio",
    version="1.0.0",
    description="Modular 9-agent AI animation production backend with real video API integrations and FFmpeg MP4 assembly.",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(MissingCredentialsError)
async def missing_credentials_handler(_request: Any, exc: MissingCredentialsError) -> JSONResponse:
    return JSONResponse(
        status_code=428,
        content={
            "error": "missing_api_credentials",
            "key_name": exc.key_name,
            "provider": exc.provider,
            "message": str(exc),
            "readiness": vault.get_public_status()["readiness"],
        },
    )


@app.exception_handler(ProviderError)
async def provider_error_handler(_request: Any, exc: ProviderError) -> JSONResponse:
    return JSONResponse(
        status_code=502,
        content={
            "error": "provider_error",
            "provider": exc.provider,
            "status_code": exc.status_code,
            "message": str(exc),
        },
    )


# ---------------- Health & Metadata ----------------
@app.get("/api/health")
def health() -> Dict[str, Any]:
    return {
        "ok": True,
        "ffmpeg_available": bool(shutil.which("ffmpeg")),
        "ffprobe_available": bool(shutil.which("ffprobe")),
        "formats": FORMAT_SPECS,
        "agents": AGENT_DEFINITIONS,
        "readiness": vault.get_public_status()["readiness"],
    }


# ---------------- Secure Settings & API Key Vault ----------------
@app.get("/api/settings")
def get_settings() -> Dict[str, Any]:
    return vault.get_public_status()


@app.put("/api/settings")
def update_settings(payload: SettingsUpdate) -> Dict[str, Any]:
    if payload.secrets:
        vault.set_secrets(payload.secrets)
    if payload.config:
        vault.set_config(payload.config)
    return vault.get_public_status()


@app.post("/api/settings/test")
def test_provider_connection(payload: ConnectionTestRequest) -> Dict[str, Any]:
    provider = payload.provider.strip()
    if provider in ("gemini_omni", "runway", "replicate"):
        return VideoGenerationProvider(vault).test_connection(provider)
    if provider in ("gemini", "openai"):
        return LLMProvider(vault).test_connection(provider)
    if provider in ("elevenlabs", "edge_tts"):
        return HindiTTSProvider(vault).test_connection(provider)
    raise HTTPException(status_code=400, detail=f"Unknown provider '{provider}'.")


# ---------------- Character Library ----------------
@app.get("/api/characters")
def list_characters() -> Dict[str, Any]:
    return {"characters": db.list_characters()}


@app.post("/api/characters", status_code=201)
def create_character(payload: CharacterCreate) -> Dict[str, Any]:
    created = db.upsert_character(payload.model_dump())
    return {"character": created}


@app.put("/api/characters/{char_id}")
def update_character(char_id: str, payload: CharacterUpdate) -> Dict[str, Any]:
    existing = db.get_character(char_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Character not found.")
    merged = {**existing, **{k: v for k, v in payload.model_dump().items() if v is not None}}
    return {"character": db.upsert_character(merged)}


@app.delete("/api/characters/{char_id}")
def delete_character(char_id: str) -> Dict[str, Any]:
    if not db.delete_character(char_id):
        raise HTTPException(status_code=404, detail="Character not found.")
    return {"deleted": True}


@app.post("/api/characters/{char_id}/reference-image")
async def upload_character_reference(char_id: str, file: UploadFile = File(...)) -> Dict[str, Any]:
    existing = db.get_character(char_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Character not found.")
    ext = Path(file.filename or "ref.png").suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(status_code=400, detail="Only PNG, JPG, or WEBP reference images are supported.")
    data = await file.read()
    if len(data) > 10 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="Image exceeds 10 MB limit.")
    dest = CHARACTER_UPLOADS_DIR / f"{char_id}_ref{ext}"
    dest.write_bytes(data)
    updated = db.set_character_reference_image(char_id, str(dest))
    return {"character": updated}


@app.post("/api/characters/{char_id}/generate-image")
def generate_character_reference(char_id: str) -> Dict[str, Any]:
    existing = db.get_character(char_id)
    if not existing:
        raise HTTPException(status_code=404, detail="Character not found.")
    dest = CHARACTER_UPLOADS_DIR / f"{char_id}_ref.png"
    prompt = (
        f"Clean character reference portrait on neutral soft slate background, centered head and shoulders, "
        f"no text, no watermark. {existing.get('master_prompt', existing['name'])}"
    )
    res = ReferenceImageProvider(vault).generate_reference_image(prompt, dest)
    updated = db.set_character_reference_image(char_id, str(dest))
    return {"character": updated, "provider": res["provider"]}


@app.get("/api/characters/{char_id}/reference-image")
def get_character_reference(char_id: str) -> FileResponse:
    existing = db.get_character(char_id)
    if not existing or not existing.get("reference_image_path"):
        raise HTTPException(status_code=404, detail="No reference image uploaded.")
    p = Path(existing["reference_image_path"])
    if not p.is_file():
        raise HTTPException(status_code=404, detail="Reference image missing on disk.")
    return FileResponse(str(p))


# ---------------- Projects ----------------
@app.get("/api/projects")
def list_projects() -> Dict[str, Any]:
    return {"projects": db.list_projects()}


@app.post("/api/projects", status_code=201)
def create_project(payload: ProjectCreate) -> Dict[str, Any]:
    proj = db.create_project(payload.model_dump())
    return {"project": proj}


@app.get("/api/projects/{project_id}")
def get_project(project_id: str) -> Dict[str, Any]:
    proj = db.get_project(project_id, include_scenes=True)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    proj["latest_job"] = db.get_latest_job_for_project(project_id)
    return {"project": proj}


@app.put("/api/projects/{project_id}")
def update_project(project_id: str, payload: ProjectUpdate) -> Dict[str, Any]:
    if not db.get_project(project_id, include_scenes=False):
        raise HTTPException(status_code=404, detail="Project not found.")
    fields = {k: v for k, v in payload.model_dump().items() if v is not None}
    return {"project": db.update_project(project_id, fields)}


@app.delete("/api/projects/{project_id}")
def delete_project(project_id: str) -> Dict[str, Any]:
    if not db.delete_project(project_id):
        raise HTTPException(status_code=404, detail="Project not found.")
    proj_dir = PROJECTS_DIR / project_id
    if proj_dir.is_dir():
        shutil.rmtree(proj_dir, ignore_errors=True)
    return {"deleted": True}


# ---------------- Scenes ----------------
@app.put("/api/scenes/{scene_id}")
def update_scene(scene_id: str, payload: SceneUpdate) -> Dict[str, Any]:
    if not db.get_scene(scene_id):
        raise HTTPException(status_code=404, detail="Scene not found.")
    fields = {k: v for k, v in payload.model_dump().items() if v is not None}
    return {"scene": db.update_scene(scene_id, fields)}


@app.get("/api/scenes/{scene_id}/clip")
def stream_scene_clip(scene_id: str) -> FileResponse:
    sc = db.get_scene(scene_id)
    if not sc or not sc.get("video_path") or not Path(sc["video_path"]).is_file():
        raise HTTPException(status_code=404, detail="Scene video clip has not been generated yet.")
    return FileResponse(sc["video_path"], media_type="video/mp4")


@app.get("/api/scenes/{scene_id}/voice")
def stream_scene_voice(scene_id: str) -> FileResponse:
    sc = db.get_scene(scene_id)
    if not sc or not sc.get("voice_path") or not Path(sc["voice_path"]).is_file():
        raise HTTPException(status_code=404, detail="Scene Hindi voiceover has not been generated yet.")
    return FileResponse(sc["voice_path"], media_type="audio/mpeg")


# ---------------- Autonomous Agent Pipelines ----------------
@app.post("/api/projects/{project_id}/preproduce", status_code=202)
def run_preproduction(project_id: str, payload: Optional[PreproduceRequest] = None) -> Dict[str, Any]:
    if not db.get_project(project_id, include_scenes=False):
        raise HTTPException(status_code=404, detail="Project not found.")
    req = payload or PreproduceRequest()
    job = orchestrator.start_preproduction(
        project_id=project_id,
        allow_template_draft=req.allow_template_draft,
        background=True,
    )
    return {"job": job}


@app.post("/api/projects/{project_id}/render", status_code=202)
def run_render(project_id: str, payload: Optional[RenderRequest] = None) -> Dict[str, Any]:
    proj = db.get_project(project_id, include_scenes=True)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    if not proj.get("scenes"):
        raise HTTPException(
            status_code=400,
            detail="No scenes planned yet. Run Pre-Production first to create your script & shot plan.",
        )
    req = payload or RenderRequest()
    # Raises MissingCredentialsError -> HTTP 428 if video API key is missing!
    job = orchestrator.start_render(
        project_id=project_id,
        options=req.model_dump(),
        background=True,
    )
    return {"job": job}


@app.post("/api/projects/{project_id}/scenes/{scene_id}/retry", status_code=202)
def retry_scene(project_id: str, scene_id: str, payload: Optional[RetrySceneRequest] = None) -> Dict[str, Any]:
    sc = db.get_scene(scene_id)
    if not sc or sc["project_id"] != project_id:
        raise HTTPException(status_code=404, detail="Scene not found in project.")
    req = payload or RetrySceneRequest()
    job = orchestrator.start_scene_retry(
        project_id=project_id,
        scene_id=scene_id,
        target=req.target,
        max_retries=req.max_retries,
        background=True,
    )
    return {"job": job}


@app.get("/api/projects/{project_id}/jobs")
def list_project_jobs(project_id: str) -> Dict[str, Any]:
    if not db.get_project(project_id, include_scenes=False):
        raise HTTPException(status_code=404, detail="Project not found.")
    return {"jobs": db.list_jobs(project_id)}


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> Dict[str, Any]:
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job not found.")
    return {"job": job}


# ---------------- Verified Video Preview & Export ----------------
@app.get("/api/projects/{project_id}/video")
def get_final_video(project_id: str, download: bool = False) -> FileResponse:
    proj = db.get_project(project_id, include_scenes=False)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    if not proj.get("final_video_verified") or not proj.get("final_video_path"):
        raise HTTPException(
            status_code=404,
            detail="No verified playable MP4 exists for this project yet. Configure a real video API key and render the project.",
        )
    fp = Path(proj["final_video_path"])
    if not fp.is_file():
        raise HTTPException(status_code=404, detail="Rendered MP4 file missing on disk.")
    headers = {}
    if download:
        safe_name = f"{project_id}_{proj['video_format']}.mp4"
        headers["Content-Disposition"] = f'attachment; filename="{safe_name}"'
    return FileResponse(str(fp), media_type="video/mp4", headers=headers)


@app.get("/api/projects/{project_id}/subtitles")
def get_project_subtitles(project_id: str) -> FileResponse:
    proj = db.get_project(project_id, include_scenes=False)
    if not proj or not proj.get("subtitle_path"):
        raise HTTPException(status_code=404, detail="No subtitles generated yet.")
    sp = Path(proj["subtitle_path"])
    if not sp.is_file():
        raise HTTPException(status_code=404, detail="Subtitle file missing on disk.")
    return FileResponse(str(sp), media_type="text/plain; charset=utf-8", filename="captions_hi.srt")


@app.get("/api/projects/{project_id}/export/zip")
def download_project_zip(project_id: str) -> FileResponse:
    proj = db.get_project(project_id, include_scenes=True)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found.")
    chars = [c for cid in proj.get("character_ids", []) if (c := db.get_character(cid))]
    zip_path = export_project_zip(proj, proj.get("scenes", []), chars)
    return FileResponse(
        str(zip_path),
        media_type="application/zip",
        filename=f"{project_id}_animation_studio_package.zip",
    )


# ---------------- Serve Frontend Studio Dashboard ----------------
if (FRONTEND_DIR / "src").is_dir():
    app.mount("/src", StaticFiles(directory=str(FRONTEND_DIR / "src")), name="src")


@app.get("/")
def serve_index() -> FileResponse:
    index_file = FRONTEND_DIR / "index.html"
    if not index_file.is_file():
        raise HTTPException(status_code=404, detail="Frontend index.html not found.")
    return FileResponse(str(index_file))

"""Autonomous pipeline orchestrator coordinating all 9 studio agents with live progress."""

from __future__ import annotations

import threading
from typing import Any, Callable, Dict, List, Optional

from app.agents.base import AgentContext, BaseAgent
from app.agents.character_designer import CharacterDesignAgent
from app.agents.hindi_voice import HindiVoiceAgent
from app.agents.music_sfx import MusicSfxAgent
from app.agents.quality_control import QualityControlAgent
from app.agents.script_planner import ScriptPlannerAgent
from app.agents.story_writer import StoryWriterAgent
from app.agents.video_editor import VideoEditingAgent
from app.agents.video_generator import VideoGenerationAgent
from app.agents.youtube_publisher import YouTubePublisherAgent
from app.config import AGENT_DEFINITIONS
from app.database import StudioDatabase, db as default_db, utc_now
from app.providers.audio import AudioSfxProvider
from app.providers.llm import LLMProvider, MissingCredentialsError
from app.providers.tts import HindiTTSProvider
from app.providers.video import VideoGenerationProvider
from app.security import SecretVault, vault as default_vault


class StudioOrchestrator:
    """Runs modular agent pipelines either synchronously (tests) or in background threads."""

    def __init__(
        self,
        database: StudioDatabase = default_db,
        secret_vault: SecretVault = default_vault,
    ) -> None:
        self.db = database
        self.vault = secret_vault
        self.agents: Dict[str, BaseAgent] = {
            "story_writer": StoryWriterAgent(),
            "character_designer": CharacterDesignAgent(),
            "script_planner": ScriptPlannerAgent(),
            "youtube_publisher": YouTubePublisherAgent(),
            "video_generator": VideoGenerationAgent(),
            "hindi_voice": HindiVoiceAgent(),
            "music_sfx": MusicSfxAgent(),
            "video_editor": VideoEditingAgent(),
            "quality_control": QualityControlAgent(),
        }

    def _build_context(
        self,
        project_id: str,
        job_id: Optional[str] = None,
        allow_template_draft: bool = True,
        max_retries: int = 2,
        options: Optional[Dict[str, Any]] = None,
    ) -> AgentContext:
        return AgentContext(
            project_id=project_id,
            db=self.db,
            vault=self.vault,
            llm=LLMProvider(self.vault),
            video=VideoGenerationProvider(self.vault),
            tts=HindiTTSProvider(self.vault),
            audio=AudioSfxProvider(self.vault),
            job_id=job_id,
            allow_template_draft=allow_template_draft,
            max_retries=max_retries,
            options=options or {},
        )

    def _initial_agent_states(self, agent_ids: List[str]) -> Dict[str, Any]:
        states: Dict[str, Any] = {}
        for meta in AGENT_DEFINITIONS:
            aid = meta["id"]
            states[aid] = {
                "name": meta["name"],
                "stage": meta["stage"],
                "status": "pending" if aid in agent_ids else "idle",
                "error": None,
            }
        return states

    def _run_sequence(
        self,
        project_id: str,
        job_id: str,
        agent_ids: List[str],
        success_status: str,
        ctx_factory: Callable[[], AgentContext],
    ) -> Dict[str, Any]:
        states = self._initial_agent_states(agent_ids)
        self.db.update_job(
            job_id,
            {"agent_states": states, "status": "running", "progress": 2, "error_message": None},
        )
        ctx = ctx_factory()
        total = max(1, len(agent_ids))

        try:
            for idx, aid in enumerate(agent_ids):
                agent = self.agents[aid]
                states[aid]["status"] = "running"
                states[aid]["error"] = None
                pct = int((idx / total) * 100)
                self.db.update_job(
                    job_id,
                    {
                        "progress": max(3, pct),
                        "current_agent": aid,
                        "current_message": f"Running {agent.display_name}…",
                        "agent_states": states,
                    },
                )
                ctx.emit(aid, f"Starting {agent.display_name}…")
                agent.run(ctx)
                states[aid]["status"] = "completed"
                pct_done = int(((idx + 1) / total) * 100)
                self.db.update_job(
                    job_id,
                    {
                        "progress": min(99, pct_done),
                        "agent_states": states,
                    },
                )

            self.db.update_job(
                job_id,
                {
                    "status": "completed",
                    "progress": 100,
                    "current_agent": None,
                    "current_message": "Pipeline completed.",
                    "agent_states": states,
                    "finished_at": utc_now(),
                },
            )
            self.db.update_project(project_id, {"status": success_status, "error_message": None})
            return self.db.get_job(job_id) or {}
        except MissingCredentialsError as exc:
            curr = self.db.get_job(job_id) or {}
            failed_aid = curr.get("current_agent") or agent_ids[0]
            states[failed_aid]["status"] = "blocked"
            states[failed_aid]["error"] = str(exc)
            self.db.update_job(
                job_id,
                {
                    "status": "blocked_missing_key",
                    "error_message": str(exc),
                    "current_message": str(exc),
                    "agent_states": states,
                    "finished_at": utc_now(),
                },
            )
            self.db.update_project(project_id, {"status": "needs_api_key", "error_message": str(exc)})
            ctx.emit(failed_aid, str(exc), level="error")
            return self.db.get_job(job_id) or {}
        except Exception as exc:
            curr = self.db.get_job(job_id) or {}
            failed_aid = curr.get("current_agent") or agent_ids[0]
            states[failed_aid]["status"] = "failed"
            states[failed_aid]["error"] = str(exc)[:600]
            self.db.update_job(
                job_id,
                {
                    "status": "failed",
                    "error_message": str(exc)[:800],
                    "current_message": f"Failed in {failed_aid}: {exc}",
                    "agent_states": states,
                    "finished_at": utc_now(),
                },
            )
            self.db.update_project(project_id, {"status": "failed", "error_message": str(exc)[:800]})
            ctx.emit(failed_aid, f"Pipeline error: {exc}", level="error")
            return self.db.get_job(job_id) or {}

    def start_preproduction(
        self,
        project_id: str,
        allow_template_draft: bool = True,
        background: bool = True,
    ) -> Dict[str, Any]:
        agent_ids = ["story_writer", "character_designer", "script_planner", "youtube_publisher"]
        job = self.db.create_job(project_id, "preproduction", self._initial_agent_states(agent_ids))
        self.db.update_project(project_id, {"status": "planning", "error_message": None})

        def _exec() -> Dict[str, Any]:
            return self._run_sequence(
                project_id=project_id,
                job_id=job["id"],
                agent_ids=agent_ids,
                success_status="ready_to_render",
                ctx_factory=lambda: self._build_context(
                    project_id=project_id,
                    job_id=job["id"],
                    allow_template_draft=allow_template_draft,
                ),
            )

        if background:
            t = threading.Thread(target=_exec, daemon=True, name=f"preprod-{project_id}")
            t.start()
            return job
        return _exec()

    def start_render(
        self,
        project_id: str,
        options: Optional[Dict[str, Any]] = None,
        background: bool = True,
    ) -> Dict[str, Any]:
        opts = dict(options or {})
        # Fail fast before queuing a job if the video API credential is missing!
        VideoGenerationProvider(self.vault).resolve_provider(override=opts.get("video_provider_override"))

        agent_ids = ["video_generator", "hindi_voice", "music_sfx", "video_editor", "quality_control"]
        job = self.db.create_job(project_id, "render", self._initial_agent_states(agent_ids))
        self.db.update_project(project_id, {"status": "rendering", "error_message": None})

        def _exec() -> Dict[str, Any]:
            return self._run_sequence(
                project_id=project_id,
                job_id=job["id"],
                agent_ids=agent_ids,
                success_status="completed",
                ctx_factory=lambda: self._build_context(
                    project_id=project_id,
                    job_id=job["id"],
                    max_retries=int(opts.get("max_retries", 2)),
                    options=opts,
                ),
            )

        if background:
            t = threading.Thread(target=_exec, daemon=True, name=f"render-{project_id}")
            t.start()
            return job
        return _exec()

    def start_scene_retry(
        self,
        project_id: str,
        scene_id: str,
        target: str = "video",
        max_retries: int = 2,
        background: bool = True,
    ) -> Dict[str, Any]:
        if target in ("video", "both"):
            VideoGenerationProvider(self.vault).resolve_provider()
        agent_ids: List[str] = []
        if target in ("video", "both"):
            agent_ids.append("video_generator")
        if target in ("voice", "both"):
            agent_ids.append("hindi_voice")

        job = self.db.create_job(project_id, f"retry_scene:{scene_id}", self._initial_agent_states(agent_ids))

        def _exec() -> Dict[str, Any]:
            return self._run_sequence(
                project_id=project_id,
                job_id=job["id"],
                agent_ids=agent_ids,
                success_status="ready_to_render",
                ctx_factory=lambda: self._build_context(
                    project_id=project_id,
                    job_id=job["id"],
                    max_retries=max_retries,
                    options={"only_scene_id": scene_id, "regenerate_existing": True},
                ),
            )

        if background:
            t = threading.Thread(target=_exec, daemon=True, name=f"retry-{scene_id}")
            t.start()
            return job
        return _exec()


orchestrator = StudioOrchestrator()

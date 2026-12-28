"""Agent 5: Hindi Voice Generation Agent — produces distinct character Hindi voiceovers."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from app.agents.base import AgentContext, BaseAgent, run_with_retry
from app.utils.ffmpeg import ffprobe_inspect


class HindiVoiceAgent(BaseAgent):
    agent_id = "hindi_voice"
    display_name = "Hindi Voice Generation Agent"

    def _resolve_character_voice(self, ctx: AgentContext, project_char_ids: List[str], speaker: str) -> Dict[str, str]:
        sp_low = (speaker or "").lower()
        for cid in project_char_ids:
            ch = ctx.db.get_character(cid)
            if not ch:
                continue
            name_low = ch["name"].lower()
            if sp_low and (sp_low in name_low or name_low.split(" (")[0] in sp_low):
                return {
                    "voice": ch.get("tts_voice") or "hi-IN-MadhurNeural",
                    "style": ch.get("voice_style") or "",
                }
        return {
            "voice": ctx.vault.get_config().get("edge_tts_default_voice", "hi-IN-MadhurNeural"),
            "style": "Warm, clear Hindi animated film narrator.",
        }

    def run(self, ctx: AgentContext) -> Dict[str, Any]:
        project = ctx.db.get_project(ctx.project_id, include_scenes=True)
        if not project:
            raise ValueError(f"Project {ctx.project_id} not found.")
        scenes = project.get("scenes") or []
        only_scene_id = ctx.options.get("only_scene_id")
        regenerate = bool(ctx.options.get("regenerate_existing", False))
        if only_scene_id:
            scenes = [s for s in scenes if s["id"] == only_scene_id]

        generated = 0
        warnings: List[str] = []

        for sc in scenes:
            text_hi = (sc.get("dialogue_hi") or sc.get("narration_hi") or "").strip()
            if not text_hi:
                ctx.db.update_scene(sc["id"], {"voice_status": "skipped", "voice_error": None})
                continue

            if not regenerate and not only_scene_id and sc.get("voice_status") == "completed" and sc.get("has_voice_audio"):
                continue

            dest = ctx.project_dir / "assets" / "audio" / "voice" / f"scene_{sc['scene_number']:02d}.mp3"
            casting = self._resolve_character_voice(ctx, project["character_ids"], sc.get("speaker", ""))
            ctx.db.update_scene(sc["id"], {"voice_status": "running", "voice_error": None})

            try:
                result = run_with_retry(
                    lambda: ctx.tts.synthesize(
                        text_hi=text_hi,
                        output_path=dest,
                        voice_hint=casting["voice"],
                        style_instructions=casting["style"],
                    ),
                    max_retries=min(2, ctx.max_retries),
                    base_delay=1.2,
                )
                meta = ffprobe_inspect(Path(result["path"]))
                ctx.db.update_scene(
                    sc["id"],
                    {
                        "voice_path": result["path"],
                        "voice_provider": result["provider"],
                        "voice_status": "completed",
                        "voice_duration_sec": meta["duration_sec"],
                        "voice_error": None,
                    },
                )
                generated += 1
                ctx.emit(
                    self.agent_id,
                    f"Scene {sc['scene_number']} Hindi voice ready ({meta['duration_sec']}s via {result['provider']}).",
                )
            except Exception as exc:
                msg = str(exc)[:500]
                ctx.db.update_scene(sc["id"], {"voice_status": "failed", "voice_error": msg})
                warnings.append(f"Scene {sc['scene_number']}: {msg}")
                ctx.emit(self.agent_id, f"Scene {sc['scene_number']} voice error: {msg}", "warning")

        return {"generated": generated, "warnings": warnings}

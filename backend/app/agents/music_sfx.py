"""Agent 6: Music & Sound Effects Agent — builds background music bed and optional SFX cues."""

from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List

from app.agents.base import AgentContext, BaseAgent


class MusicSfxAgent(BaseAgent):
    agent_id = "music_sfx"
    display_name = "Music & Sound Effects Agent"

    def run(self, ctx: AgentContext) -> Dict[str, Any]:
        project = ctx.db.get_project(ctx.project_id, include_scenes=True)
        if not project:
            raise ValueError(f"Project {ctx.project_id} not found.")
        scenes = project.get("scenes") or []
        if not scenes:
            raise ValueError("No scenes available for music scoring.")

        # Estimate total soundtrack length with generous safety margin.
        total_dur = 0.0
        moods: List[str] = []
        for sc in scenes:
            base = float(sc.get("duration_sec") or 6.0)
            v_dur = float(sc.get("voice_duration_sec") or 0.0)
            total_dur += max(base, v_dur + 0.35)
            moods.append(sc.get("music_mood") or "warm_wonder")
        dominant_mood = Counter(moods).most_common(1)[0][0] if moods else "warm_wonder"

        music_dest = ctx.project_dir / "assets" / "audio" / "music" / f"score_{dominant_mood}.wav"
        ctx.emit(self.agent_id, f"Generating original royalty-free '{dominant_mood}' score ({total_dur + 2.0:.1f}s)…")
        score = ctx.audio.generate_music_bed(
            output_path=music_dest,
            duration_sec=total_dur + 2.0,
            mood=dominant_mood,
        )
        ctx.db.update_project(
            ctx.project_id,
            {"music_path": score["path"], "music_source": score["provider"]},
        )

        # Optional per-scene AI sound effects when ElevenLabs SFX is selected.
        sfx_generated = 0
        sfx_provider = ctx.vault.get_config().get("sfx_provider", "procedural")
        if sfx_provider == "elevenlabs" and ctx.vault.get_secret("ELEVENLABS_API_KEY"):
            for sc in scenes:
                cue = (sc.get("sfx_cue") or "").strip()
                if not cue:
                    ctx.db.update_scene(sc["id"], {"sfx_status": "skipped"})
                    continue
                sfx_dest = ctx.project_dir / "assets" / "audio" / "sfx" / f"scene_{sc['scene_number']:02d}.mp3"
                try:
                    res = ctx.audio.generate_sfx(cue, sfx_dest, duration_sec=min(5.0, float(sc["duration_sec"])))
                    if res.get("path"):
                        ctx.db.update_scene(sc["id"], {"sfx_path": res["path"], "sfx_status": "completed"})
                        sfx_generated += 1
                except Exception as exc:
                    ctx.db.update_scene(sc["id"], {"sfx_status": "failed"})
                    ctx.emit(self.agent_id, f"Scene {sc['scene_number']} SFX warning: {exc}", "warning")
        else:
            for sc in scenes:
                ctx.db.update_scene(sc["id"], {"sfx_status": "skipped"})

        ctx.emit(self.agent_id, f"Music bed ready ({score['provider']}); {sfx_generated} AI SFX cue(s) generated.")
        return {"music_path": score["path"], "mood": dominant_mood, "sfx_generated": sfx_generated}

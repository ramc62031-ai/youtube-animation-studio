"""Agent 2: Script & Scene Planner Agent — converts story into timed, prompt-ready shots."""

from __future__ import annotations

from typing import Any, Dict, List

from app.agents.base import AgentContext, BaseAgent, run_with_retry
from app.config import DEFAULT_NEGATIVE_CONTINUITY, FORMAT_SPECS
from app.providers.llm import MissingCredentialsError
from app.utils.templates import build_template_scenes


class ScriptPlannerAgent(BaseAgent):
    agent_id = "script_planner"
    display_name = "Script & Scene Planner Agent"

    def run(self, ctx: AgentContext) -> Dict[str, Any]:
        project = ctx.db.get_project(ctx.project_id, include_scenes=False)
        if not project:
            raise ValueError(f"Project {ctx.project_id} not found.")
        chars = [c for cid in project["character_ids"] if (c := ctx.db.get_character(cid))]
        world = project.get("world_bible") or []
        spec = FORMAT_SPECS.get(project["video_format"], FORMAT_SPECS["shorts"])
        target = int(project["target_duration"])
        recommended_count = max(
            3,
            min(12 if project["video_format"] == "shorts" else 18, round(target / spec["recommended_clip_seconds"])),
        )

        if not ctx.llm.is_configured():
            if not ctx.allow_template_draft:
                raise MissingCredentialsError("GEMINI_API_KEY", "Script & Scene Planner Agent")
            scenes = build_template_scenes(project, chars, world)
            saved = ctx.db.replace_scenes(ctx.project_id, scenes)
            ctx.emit(
                self.agent_id,
                f"Prepared {len(saved)} structured scene shots (offline draft template — edit freely before rendering).",
                level="warning",
            )
            return {"mode": "template_draft", "scene_count": len(saved)}

        story = project.get("story") or {}
        char_bible_txt = "\n".join(
            f"- id={c['id']} | name={c['name']} | master_prompt={c['master_prompt']}"
            for c in chars
        )
        world_txt = "\n".join(
            f"- {loc.get('name','')}: {loc.get('master_prompt', loc.get('description',''))}"
            for loc in world
        )
        system_prompt = (
            "You are a senior 3D animation director and shot planner. "
            "Break the story into timed, single-action shots suitable for AI video generation "
            f"(3–10s per shot, total ~{target}s, {recommended_count} scenes). "
            "Every shot's video_prompt MUST be self-contained in English with aspect ratio, Pixar-inspired 3D CGI style, "
            "EXACT character master_prompt descriptions for continuity, location details, camera framing & movement, "
            "lighting, and one clear action. Keep spoken Hindi dialogue (Devanagari script) natural and punchy. "
            "Return JSON: {\"scenes\": [{\"scene_number\": 1, \"title\": \"...\", \"duration_sec\": 6, "
            "\"location\": \"...\", \"framing\": \"...\", \"camera_movement\": \"...\", \"action\": \"...\", "
            "\"lighting_mood\": \"...\", \"speaker\": \"character name or Narrator\", \"dialogue_hi\": \"...\", "
            "\"narration_hi\": \"...\", \"sfx_cue\": \"...\", \"music_mood\": \"warm_wonder|playful|adventure|mystery|heartwarming\", "
            "\"transition\": \"cut|fade_out\", \"character_ids\": [\"...\"], \"video_prompt\": \"...\", \"negative_prompt\": \"...\"}]}"
        )
        user_prompt = (
            f"Format: {project['video_format']} ({spec['aspect_ratio']}, 24fps)\n"
            f"Story Hook: {story.get('hook', project['story_idea'])}\n"
            f"Synopsis: {story.get('synopsis', project['story_idea'])}\n"
            f"Visual Style: {project['visual_style']}\n"
            f"Characters (reuse exact descriptions!):\n{char_bible_txt}\n"
            f"World Locations:\n{world_txt}"
        )

        ctx.emit(self.agent_id, f"Planning {recommended_count} timed 3D animation shots with {ctx.llm.active_provider_name()}…")
        res = run_with_retry(
            lambda: ctx.llm.generate_json(system_prompt, user_prompt, timeout=120.0),
            max_retries=ctx.max_retries,
            on_retry=lambda n, e: ctx.emit(self.agent_id, f"Retrying scene plan ({n}): {e}", "warning"),
        )
        raw_scenes: List[Dict[str, Any]] = res.get("scenes") or []
        if not raw_scenes:
            raise ValueError("LLM returned no scenes in script plan.")

        valid_char_ids = {c["id"] for c in chars}
        normalized: List[Dict[str, Any]] = []
        for idx, sc in enumerate(raw_scenes, start=1):
            sc_chars = [cid for cid in sc.get("character_ids", []) if cid in valid_char_ids]
            if not sc_chars and chars:
                sc_chars = [chars[0]["id"]]
            dur = float(sc.get("duration_sec", spec["recommended_clip_seconds"]))
            dur = max(3.0, min(15.0, dur))
            normalized.append(
                {
                    "scene_number": idx,
                    "title": str(sc.get("title") or f"Scene {idx}"),
                    "duration_sec": round(dur, 1),
                    "location": str(sc.get("location") or ""),
                    "framing": str(sc.get("framing") or "medium shot"),
                    "camera_movement": str(sc.get("camera_movement") or "gentle dolly in"),
                    "action": str(sc.get("action") or ""),
                    "lighting_mood": str(sc.get("lighting_mood") or "warm golden hour"),
                    "speaker": str(sc.get("speaker") or "Narrator"),
                    "dialogue_hi": str(sc.get("dialogue_hi") or ""),
                    "narration_hi": str(sc.get("narration_hi") or ""),
                    "sfx_cue": str(sc.get("sfx_cue") or ""),
                    "music_mood": str(sc.get("music_mood") or "warm_wonder"),
                    "transition": str(sc.get("transition") or ("fade_out" if idx == len(raw_scenes) else "cut")),
                    "character_ids": sc_chars,
                    "video_prompt": str(sc.get("video_prompt") or ""),
                    "negative_prompt": str(sc.get("negative_prompt") or DEFAULT_NEGATIVE_CONTINUITY),
                }
            )

        saved = ctx.db.replace_scenes(ctx.project_id, normalized)
        total_est = sum(s["duration_sec"] for s in saved)
        ctx.emit(self.agent_id, f"Planned {len(saved)} shots totaling ~{total_est:.1f}s.")
        return {"mode": "live_llm", "scene_count": len(saved), "estimated_duration_sec": round(total_est, 1)}

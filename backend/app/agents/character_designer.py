"""Agent 3 (Pre-production step 2): Character Design Agent — continuity bible & prompts."""

from __future__ import annotations

from typing import Any, Dict, List

from app.agents.base import AgentContext, BaseAgent
from app.config import DEFAULT_NEGATIVE_CONTINUITY
from app.utils.templates import build_template_world_bible


class CharacterDesignAgent(BaseAgent):
    agent_id = "character_designer"
    display_name = "Character Design Agent"

    def run(self, ctx: AgentContext) -> Dict[str, Any]:
        project = ctx.db.get_project(ctx.project_id, include_scenes=False)
        if not project:
            raise ValueError(f"Project {ctx.project_id} not found.")

        chars: List[Dict[str, Any]] = []
        for cid in project["character_ids"]:
            ch = ctx.db.get_character(cid)
            if ch:
                chars.append(ch)
        if not chars:
            # Ensure at least the first starter character is attached for continuity.
            all_chars = ctx.db.list_characters()
            if all_chars:
                chars = all_chars[:2]
                ctx.db.update_project(ctx.project_id, {"character_ids": [c["id"] for c in chars]})

        # Ensure every character has crisp master & negative continuity prompts.
        for ch in chars:
            updates: Dict[str, Any] = {}
            if not ch.get("master_prompt"):
                updates["master_prompt"] = (
                    f"{ch['name']}, original stylized 3D animated character. "
                    f"Appearance: {ch.get('appearance','')}. Outfit: {ch.get('outfit','')}. "
                    f"Palette: {ch.get('color_palette','')}."
                ).strip()
            if not ch.get("negative_prompt"):
                updates["negative_prompt"] = DEFAULT_NEGATIVE_CONTINUITY
            if updates:
                ctx.db.upsert_character({**ch, **updates})

        # Build World Bible (locations + lighting continuity).
        if ctx.llm.is_configured():
            story = project.get("story") or {}
            system_prompt = (
                "You are a 3D animation art director building a concise World Bible for visual continuity. "
                "Return JSON: {\"locations\": [{\"id\": \"loc_...\", \"name\": \"...\", "
                "\"description\": \"...\", \"lighting\": \"...\", \"master_prompt\": \"...\"}]} "
                "with 2 to 3 recurring original stylized Indian/universal family-friendly locations."
            )
            user_prompt = (
                f"Story: {story.get('synopsis', project['story_idea'])}\n"
                f"Tone: {project['tone']} | Visual Style: {project['visual_style']}"
            )
            try:
                res = ctx.llm.generate_json(system_prompt, user_prompt)
                locations = res.get("locations") or build_template_world_bible(project)
            except Exception as exc:
                ctx.emit(self.agent_id, f"World Bible LLM fallback to template ({exc})", "warning")
                locations = build_template_world_bible(project)
        else:
            locations = build_template_world_bible(project)

        ctx.db.update_project(ctx.project_id, {"world_bible": locations})
        ref_count = sum(1 for c in chars if c.get("has_reference_image"))
        ctx.emit(
            self.agent_id,
            f"Locked {len(chars)} character bible(s) ({ref_count} with uploaded reference images) and {len(locations)} world location(s).",
        )
        return {"characters": len(chars), "reference_images": ref_count, "locations": len(locations)}

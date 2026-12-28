"""Agent 1: Story Writer Agent — crafts original Hindi hook, outline, and moral."""

from __future__ import annotations

from typing import Any, Dict

from app.agents.base import AgentContext, BaseAgent, run_with_retry
from app.providers.llm import MissingCredentialsError
from app.utils.templates import build_template_story


class StoryWriterAgent(BaseAgent):
    agent_id = "story_writer"
    display_name = "Story Writer Agent"

    def run(self, ctx: AgentContext) -> Dict[str, Any]:
        project = ctx.db.get_project(ctx.project_id, include_scenes=False)
        if not project:
            raise ValueError(f"Project {ctx.project_id} not found.")
        chars = [c for cid in project["character_ids"] if (c := ctx.db.get_character(cid))]

        if not ctx.llm.is_configured():
            if not ctx.allow_template_draft:
                raise MissingCredentialsError("GEMINI_API_KEY", "Story Writer Agent")
            story = build_template_story(project, chars)
            ctx.db.update_project(ctx.project_id, {"story": story, "generation_mode": "template_draft"})
            ctx.emit(
                self.agent_id,
                "No LLM API key set — created clearly labeled offline Hindi story draft template.",
                level="warning",
            )
            return {"mode": "template_draft", "story": story}

        char_list = "\n".join(
            f"- {c['name']} ({c['role']}): {c['personality']}" for c in chars
        ) or "- Original family-friendly protagonist"
        system_prompt = (
            "You are a senior Pixar-inspired 3D animation story writer creating original, "
            "family-friendly YouTube stories in natural spoken Hindi (Devanagari script). "
            "Return JSON with keys: title_hi, hook, synopsis, outline (array of {act, summary}), "
            "moral, format_note. Keep everything 100% original and safe for all ages."
        )
        user_prompt = (
            f"Story Idea: {project['story_idea']}\n"
            f"Format: {project['video_format']} ({'9:16 vertical Short, instant <3s hook' if project['video_format']=='shorts' else '16:9 landscape long-form'})\n"
            f"Target Duration: {project['target_duration']} seconds\n"
            f"Tone: {project['tone']} | Audience: {project['audience']}\n"
            f"Language: {project['language']} (Hindi default)\n"
            f"Characters:\n{char_list}"
        )

        ctx.emit(self.agent_id, f"Calling {ctx.llm.active_provider_name()} to write original Hindi story…")
        story = run_with_retry(
            lambda: ctx.llm.generate_json(system_prompt, user_prompt),
            max_retries=ctx.max_retries,
            on_retry=lambda n, e: ctx.emit(self.agent_id, f"Retrying story generation ({n}): {e}", "warning"),
        )
        story["source"] = ctx.llm.active_provider_name() or "live_llm"
        updates: Dict[str, Any] = {"story": story, "generation_mode": "live_llm"}
        if story.get("title_hi") and project["title"].endswith("…"):
            updates["title"] = str(story["title_hi"])[:120]
        ctx.db.update_project(ctx.project_id, updates)
        ctx.emit(self.agent_id, f"Story complete: '{story.get('title_hi', project['title'])}'")
        return {"mode": "live_llm", "story": story}

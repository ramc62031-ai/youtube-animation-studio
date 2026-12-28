"""Agent 8: YouTube Publishing Preparation Agent — titles, SEO description, tags, thumbnail prompt."""

from __future__ import annotations

from typing import Any, Dict

from app.agents.base import AgentContext, BaseAgent
from app.utils.templates import build_template_youtube_package


class YouTubePublisherAgent(BaseAgent):
    agent_id = "youtube_publisher"
    display_name = "YouTube Publishing Agent"

    def run(self, ctx: AgentContext) -> Dict[str, Any]:
        project = ctx.db.get_project(ctx.project_id, include_scenes=False)
        if not project:
            raise ValueError(f"Project {ctx.project_id} not found.")
        story = project.get("story") or {}

        if not ctx.llm.is_configured():
            pkg = build_template_youtube_package(project, story)
            ctx.db.update_project(ctx.project_id, {"youtube": pkg})
            ctx.emit(self.agent_id, "Prepared YouTube publishing package (draft template).", "warning")
            return {"mode": "template_draft", "youtube": pkg}

        system_prompt = (
            "You are a YouTube growth strategist for a family-friendly Hindi 3D animation channel. "
            "Prepare accurate, engaging, non-clickbait metadata. Return JSON with keys: "
            "titles (array of 3 Hindi/Hinglish options), description, keywords (array of 6-10), "
            "hashtags (array of 3-5), thumbnail_prompt (English 3D CGI thumbnail prompt with clear focal subject), "
            "pinned_comment (Hindi), ai_disclosure_note."
        )
        user_prompt = (
            f"Format: {project['video_format']} ({'9:16 Shorts' if project['video_format']=='shorts' else '16:9 Long'})\n"
            f"Title Idea: {story.get('title_hi', project['title'])}\n"
            f"Synopsis: {story.get('synopsis', project['story_idea'])}\n"
            f"Moral: {story.get('moral', '')}"
        )
        try:
            pkg = ctx.llm.generate_json(system_prompt, user_prompt)
            pkg["source"] = ctx.llm.active_provider_name() or "live_llm"
        except Exception as exc:
            ctx.emit(self.agent_id, f"YouTube metadata LLM fallback ({exc})", "warning")
            pkg = build_template_youtube_package(project, story)

        ctx.db.update_project(ctx.project_id, {"youtube": pkg})
        ctx.emit(self.agent_id, f"Prepared {len(pkg.get('titles', []))} title options, description, tags & thumbnail prompt.")
        return {"mode": pkg.get("source", "live_llm"), "youtube": pkg}

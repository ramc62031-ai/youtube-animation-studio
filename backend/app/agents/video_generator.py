"""Agent 4: Video Generation Agent — calls real AI video APIs per scene clip."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from app.agents.base import AgentContext, BaseAgent, run_with_retry
from app.providers.llm import MissingCredentialsError
from app.utils.ffmpeg import ffprobe_inspect


class VideoGenerationAgent(BaseAgent):
    agent_id = "video_generator"
    display_name = "Video Generation Agent"

    def run(self, ctx: AgentContext) -> Dict[str, Any]:
        project = ctx.db.get_project(ctx.project_id, include_scenes=True)
        if not project:
            raise ValueError(f"Project {ctx.project_id} not found.")
        scenes = project.get("scenes") or []
        if not scenes:
            raise ValueError("No scenes planned yet. Run Pre-Production first.")

        override = ctx.options.get("video_provider_override")
        # Hard gate before processing any clip: raises MissingCredentialsError (428).
        ctx.video.resolve_provider(override=override)

        regenerate = bool(ctx.options.get("regenerate_existing", False))
        only_scene_id = ctx.options.get("only_scene_id")
        if only_scene_id:
            scenes = [s for s in scenes if s["id"] == only_scene_id]
            if not scenes:
                raise ValueError(f"Scene {only_scene_id} not found.")

        generated = 0
        skipped = 0
        failed: List[Dict[str, str]] = []

        for sc in scenes:
            if not regenerate and not only_scene_id and sc.get("video_status") == "completed" and sc.get("has_video_clip"):
                skipped += 1
                ctx.emit(self.agent_id, f"Scene {sc['scene_number']}: reusing verified existing clip.")
                continue

            dest = ctx.project_dir / "assets" / "video" / f"scene_{sc['scene_number']:02d}.mp4"
            refs: List[Path] = []
            for cid in sc.get("character_ids", []):
                ch = ctx.db.get_character(cid)
                if ch and ch.get("reference_image_path"):
                    rp = Path(ch["reference_image_path"])
                    if rp.is_file():
                        refs.append(rp)

            ctx.db.update_scene(
                sc["id"],
                {
                    "video_status": "running",
                    "video_error": None,
                    "attempts": int(sc.get("attempts") or 0) + 1,
                },
            )
            prompt = sc.get("video_prompt") or f"Stylized 3D animated scene: {sc.get('action','')}"
            if sc.get("negative_prompt"):
                prompt = f"{prompt}\nAvoid: {sc['negative_prompt']}"

            try:
                def _call() -> Dict[str, Any]:
                    return ctx.video.generate_clip(
                        prompt=prompt,
                        output_path=dest,
                        video_format=project["video_format"],
                        duration_sec=float(sc["duration_sec"]),
                        reference_images=refs,
                        provider_override=override,
                        on_status=lambda msg, sn=sc["scene_number"]: ctx.emit(self.agent_id, f"Scene {sn}: {msg}"),
                    )

                result = run_with_retry(
                    _call,
                    max_retries=ctx.max_retries,
                    base_delay=2.0,
                    on_retry=lambda n, e, sn=sc["scene_number"]: ctx.emit(
                        self.agent_id, f"Scene {sn}: retry {n} after error: {e}", "warning"
                    ),
                )
                # Confirm the downloaded file is genuinely a valid playable video clip.
                meta = ffprobe_inspect(dest)
                if not meta["has_video"]:
                    raise RuntimeError(f"Generated file for scene {sc['scene_number']} has no video stream.")

                ctx.db.update_scene(
                    sc["id"],
                    {
                        "video_path": str(dest),
                        "video_provider": result["provider"],
                        "video_status": "completed",
                        "video_error": None,
                    },
                )
                generated += 1
                ctx.emit(
                    self.agent_id,
                    f"Scene {sc['scene_number']} clip saved ({meta['width']}x{meta['height']}, {meta['duration_sec']}s via {result['provider']}).",
                )
            except MissingCredentialsError:
                ctx.db.update_scene(sc["id"], {"video_status": "failed", "video_error": "Missing video API key."})
                raise
            except Exception as exc:
                ctx.db.update_scene(
                    sc["id"],
                    {"video_status": "failed", "video_error": str(exc)[:600]},
                )
                failed.append({"scene_id": sc["id"], "scene_number": str(sc["scene_number"]), "error": str(exc)})
                ctx.emit(self.agent_id, f"Scene {sc['scene_number']} failed: {exc}", "error")

        if failed:
            raise RuntimeError(
                f"{len(failed)} scene clip(s) failed during real video generation. "
                f"First error (Scene {failed[0]['scene_number']}): {failed[0]['error']}"
            )
        return {"generated": generated, "skipped": skipped, "failed": 0}

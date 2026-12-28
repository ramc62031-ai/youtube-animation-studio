"""Agent 7: Video Editing Agent — FFmpeg assembly, sync, ducked BGM, and Devanagari subtitles."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from app.agents.base import AgentContext, BaseAgent
from app.config import FORMAT_SPECS
from app.utils.ffmpeg import assemble_final_mp4, normalize_scene_clip, write_subtitles


class VideoEditingAgent(BaseAgent):
    agent_id = "video_editor"
    display_name = "Video Editing Agent"

    def run(self, ctx: AgentContext) -> Dict[str, Any]:
        project = ctx.db.get_project(ctx.project_id, include_scenes=True)
        if not project:
            raise ValueError(f"Project {ctx.project_id} not found.")
        scenes = project.get("scenes") or []
        spec = FORMAT_SPECS.get(project["video_format"], FORMAT_SPECS["shorts"])
        include_subs = bool(ctx.options.get("include_subtitles", True))
        music_volume = float(ctx.options.get("music_volume", 0.18))

        missing = [sc["scene_number"] for sc in scenes if not sc.get("has_video_clip")]
        if missing:
            raise RuntimeError(
                f"Cannot assemble final MP4: missing video clip(s) for scene(s) {missing}."
            )

        norm_clips: List[Path] = []
        sub_timings: List[Dict[str, Any]] = []
        cursor = 0.0

        for sc in scenes:
            src_video = Path(sc["video_path"])
            voice_p = Path(sc["voice_path"]) if sc.get("has_voice_audio") else None
            sfx_p = Path(sc["sfx_path"]) if sc.get("has_sfx_audio") else None
            norm_dest = ctx.project_dir / "assets" / "video_norm" / f"scene_{sc['scene_number']:02d}_norm.mp4"

            ctx.emit(
                self.agent_id,
                f"Normalizing Scene {sc['scene_number']} to {spec['width']}x{spec['height']} @ {spec['fps']}fps…",
            )
            meta = normalize_scene_clip(
                video_path=src_video,
                output_path=norm_dest,
                target_width=spec["width"],
                target_height=spec["height"],
                fps=spec["fps"],
                target_duration=float(sc["duration_sec"]),
                voice_path=voice_p,
                sfx_path=sfx_p,
                keep_original_audio_gain=0.22 if voice_p else 0.75,
            )
            norm_clips.append(norm_dest)

            text_hi = (sc.get("dialogue_hi") or sc.get("narration_hi") or "").strip()
            dur = float(meta["duration_sec"])
            if text_hi:
                sub_timings.append(
                    {
                        "start": round(cursor + 0.12, 3),
                        "end": round(max(cursor + 0.5, cursor + dur - 0.12), 3),
                        "speaker": sc.get("speaker", ""),
                        "text": text_hi,
                    }
                )
            cursor += dur

        srt_path = ctx.project_dir / "subtitles" / "captions_hi.srt"
        ass_path = ctx.project_dir / "subtitles" / "captions_hi.ass"
        subs = write_subtitles(sub_timings, srt_path, ass_path, spec["width"], spec["height"])
        ctx.db.update_project(ctx.project_id, {"subtitle_path": subs["srt_path"]})

        music_p = Path(project["music_path"]) if (project.get("music_path") and Path(project["music_path"]).is_file()) else None
        final_mp4 = ctx.project_dir / "exports" / "final.mp4"
        ctx.emit(self.agent_id, "Concatenating clips, mixing background music, and burning Hindi subtitles…")
        final_meta = assemble_final_mp4(
            normalized_clips=norm_clips,
            output_mp4=final_mp4,
            music_path=music_p,
            music_volume=music_volume,
            ass_subtitle_path=Path(subs["ass_path"]) if (include_subs and sub_timings) else None,
        )

        # Save metadata; verified flag is finalized by QualityControlAgent after inspection.
        ctx.db.update_project(
            ctx.project_id,
            {
                "final_video_path": str(final_mp4),
                "final_video_meta": final_meta,
                "final_video_verified": False,
            },
        )
        ctx.emit(
            self.agent_id,
            f"Final MP4 assembled: {final_meta['width']}x{final_meta['height']}, {final_meta['duration_sec']}s, {final_meta['size_bytes']} bytes.",
        )
        return {"final_video_path": str(final_mp4), "meta": final_meta, "subtitles": subs}

"""Agent 9: Quality Control Agent — verifies real playable MP4, audio, framing, and continuity."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from app.agents.base import AgentContext, BaseAgent
from app.config import FORMAT_SPECS
from app.utils.ffmpeg import ffprobe_inspect, scan_black_and_silence


class QualityControlAgent(BaseAgent):
    agent_id = "quality_control"
    display_name = "Quality Control Agent"

    def run(self, ctx: AgentContext) -> Dict[str, Any]:
        project = ctx.db.get_project(ctx.project_id, include_scenes=True)
        if not project:
            raise ValueError(f"Project {ctx.project_id} not found.")

        spec = FORMAT_SPECS.get(project["video_format"], FORMAT_SPECS["shorts"])
        scenes = project.get("scenes") or []
        checks: List[Dict[str, Any]] = []
        passed_all = True

        # 1. Continuity check on scene prompts & characters.
        missing_prompts = [s["scene_number"] for s in scenes if not (s.get("video_prompt") or "").strip()]
        checks.append(
            {
                "name": "Scene prompt completeness",
                "status": "pass" if (scenes and not missing_prompts) else "fail",
                "detail": (
                    f"All {len(scenes)} scene prompts present."
                    if (scenes and not missing_prompts)
                    else f"Missing video prompts in scenes: {missing_prompts or 'none planned'}"
                ),
            }
        )
        if missing_prompts or not scenes:
            passed_all = False

        # 2. Final MP4 file existence and real ffprobe stream validation.
        final_path_str = project.get("final_video_path")
        final_path = Path(final_path_str) if final_path_str else None
        verified = False
        meta: Dict[str, Any] = {}
        scan: Dict[str, Any] = {}

        if not final_path or not final_path.is_file():
            checks.append(
                {
                    "name": "Playable MP4 exists",
                    "status": "fail",
                    "detail": "No rendered final.mp4 exists on disk yet.",
                }
            )
            passed_all = False
        else:
            meta = ffprobe_inspect(final_path)
            is_valid_mp4 = bool(meta["has_video"] and meta["duration_sec"] > 0.5 and meta["size_bytes"] > 1024)
            checks.append(
                {
                    "name": "Playable MP4 stream check",
                    "status": "pass" if is_valid_mp4 else "fail",
                    "detail": (
                        f"{meta['video_codec']} {meta['width']}x{meta['height']} @ {meta['fps']}fps, "
                        f"{meta['duration_sec']}s, {meta['size_bytes']} bytes."
                    ),
                }
            )
            # Aspect ratio / resolution check.
            res_ok = meta["width"] == spec["width"] and meta["height"] == spec["height"]
            checks.append(
                {
                    "name": f"YouTube resolution ({spec['aspect_ratio']})",
                    "status": "pass" if res_ok else "warn",
                    "detail": f"Expected {spec['width']}x{spec['height']}, got {meta['width']}x{meta['height']}.",
                }
            )
            # Audio stream check.
            checks.append(
                {
                    "name": "Audio track present",
                    "status": "pass" if meta["has_audio"] else "warn",
                    "detail": f"Audio codec: {meta.get('audio_codec') or 'none'}",
                }
            )
            # Black-frame and silence scan.
            try:
                scan = scan_black_and_silence(final_path)
                black_ok = scan["black_total_sec"] < max(1.0, meta["duration_sec"] * 0.1)
                checks.append(
                    {
                        "name": "Black-frame scan",
                        "status": "pass" if black_ok else "warn",
                        "detail": f"{scan['black_segments_count']} segment(s), {scan['black_total_sec']}s black.",
                    }
                )
                checks.append(
                    {
                        "name": "Silence scan",
                        "status": "pass" if scan["silence_segments_count"] <= 2 else "warn",
                        "detail": f"{scan['silence_segments_count']} silence gap(s), {scan['silence_total_sec']}s total.",
                    }
                )
            except Exception as exc:
                checks.append({"name": "Black/silence scan", "status": "warn", "detail": str(exc)})

            verified = is_valid_mp4
            if not is_valid_mp4:
                passed_all = False

        # 3. Voiceover coverage.
        dialogue_scenes = [s for s in scenes if (s.get("dialogue_hi") or s.get("narration_hi") or "").strip()]
        voiced_scenes = [s for s in dialogue_scenes if s.get("has_voice_audio")]
        checks.append(
            {
                "name": "Hindi voiceover coverage",
                "status": "pass" if (not dialogue_scenes or len(voiced_scenes) == len(dialogue_scenes)) else "warn",
                "detail": f"{len(voiced_scenes)}/{len(dialogue_scenes)} dialogue scenes have generated voice files.",
            }
        )

        # 4. YouTube package check.
        yt = project.get("youtube") or {}
        checks.append(
            {
                "name": "YouTube publishing metadata",
                "status": "pass" if (yt.get("titles") and yt.get("description")) else "warn",
                "detail": f"{len(yt.get('titles', []))} title options prepared.",
            }
        )

        report = {
            "overall": "pass" if (verified and passed_all) else ("verified_with_warnings" if verified else "incomplete"),
            "verified_mp4": verified,
            "checks": checks,
            "media_meta": meta,
            "signal_scan": scan,
        }
        ctx.db.update_project(
            ctx.project_id,
            {
                "qc": report,
                "final_video_verified": verified,
                "final_video_meta": meta if meta else project.get("final_video_meta", {}),
            },
        )
        ctx.emit(self.agent_id, f"QC complete: {report['overall']} (verified_mp4={verified}).")
        return report

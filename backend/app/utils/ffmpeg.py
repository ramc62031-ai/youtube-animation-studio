"""Safe FFmpeg & FFprobe media processing utilities for 9:16 and 16:9 YouTube MP4 assembly."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


class FFmpegError(RuntimeError):
    """Raised when an FFmpeg or FFprobe command fails."""


def ensure_ffmpeg_available() -> Tuple[str, str]:
    ffmpeg_bin = shutil.which("ffmpeg")
    ffprobe_bin = shutil.which("ffprobe")
    if not ffmpeg_bin or not ffprobe_bin:
        raise FFmpegError("FFmpeg / FFprobe not found on PATH. Install ffmpeg to assemble videos.")
    return ffmpeg_bin, ffprobe_bin


def _run(cmd: List[str], timeout: int = 300) -> subprocess.CompletedProcess[str]:
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise FFmpegError(f"FFmpeg timed out after {timeout}s.") from exc
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "")[-900:]
        raise FFmpegError(f"Command failed ({proc.returncode}): {' '.join(cmd[:6])} …\n{tail}")
    return proc


def ffprobe_inspect(media_path: Path) -> Dict[str, Any]:
    """Return structured technical metadata for a real media file on disk."""
    _, ffprobe_bin = ensure_ffmpeg_available()
    path = Path(media_path)
    if not path.is_file():
        raise FFmpegError(f"Media file does not exist: {path}")

    cmd = [
        ffprobe_bin,
        "-v",
        "quiet",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    proc = _run(cmd, timeout=30)
    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError as exc:
        raise FFmpegError(f"Could not parse ffprobe JSON for {path.name}") from exc

    fmt = data.get("format", {})
    streams = data.get("streams", [])
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)

    fps = 0.0
    if v_stream and v_stream.get("r_frame_rate"):
        raw_fps = str(v_stream["r_frame_rate"])
        if "/" in raw_fps:
            num, den = raw_fps.split("/", 1)
            fps = round(float(num) / max(1.0, float(den)), 2)
        else:
            fps = round(float(raw_fps), 2)

    duration = float(fmt.get("duration") or (v_stream or {}).get("duration") or (a_stream or {}).get("duration") or 0.0)
    return {
        "path": str(path),
        "filename": path.name,
        "size_bytes": path.stat().st_size,
        "duration_sec": round(duration, 3),
        "has_video": v_stream is not None,
        "has_audio": a_stream is not None,
        "width": int(v_stream.get("width", 0)) if v_stream else 0,
        "height": int(v_stream.get("height", 0)) if v_stream else 0,
        "fps": fps,
        "video_codec": v_stream.get("codec_name") if v_stream else None,
        "audio_codec": a_stream.get("codec_name") if a_stream else None,
        "pixel_format": v_stream.get("pix_fmt") if v_stream else None,
    }


def scan_black_and_silence(media_path: Path) -> Dict[str, Any]:
    """Run real FFmpeg blackdetect and silencedetect passes for QC."""
    ffmpeg_bin, _ = ensure_ffmpeg_available()
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-i",
        str(media_path),
        "-vf",
        "blackdetect=d=0.4:pix_th=0.10",
        "-af",
        "silencedetect=n=-45dB:d=1.2",
        "-f",
        "null",
        "-",
    ]
    proc = _run(cmd, timeout=180)
    stderr = proc.stderr or ""
    black_hits = re.findall(r"black_duration:([0-9.]+)", stderr)
    silence_hits = re.findall(r"silence_duration:\s*([0-9.]+)", stderr)
    return {
        "black_segments_count": len(black_hits),
        "black_total_sec": round(sum(float(x) for x in black_hits), 2),
        "silence_segments_count": len(silence_hits),
        "silence_total_sec": round(sum(float(x) for x in silence_hits), 2),
    }


def _fmt_srt_time(seconds: float) -> str:
    ms_total = max(0, int(round(seconds * 1000)))
    h = ms_total // 3_600_000
    m = (ms_total % 3_600_000) // 60_000
    s = (ms_total % 60_000) // 1000
    ms = ms_total % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def _fmt_ass_time(seconds: float) -> str:
    cs_total = max(0, int(round(seconds * 100)))
    h = cs_total // 360_000
    m = (cs_total % 360_000) // 6_000
    s = (cs_total % 6_000) // 100
    cs = cs_total % 100
    return f"{h:d}:{m:02d}:{s:02d}.{cs:02d}"


def write_subtitles(
    timings: List[Dict[str, Any]],
    srt_path: Path,
    ass_path: Path,
    width: int,
    height: int,
) -> Dict[str, str]:
    """Write SRT and styled Devanagari ASS subtitles using Noto Sans Devanagari."""
    srt_path.parent.mkdir(parents=True, exist_ok=True)
    is_vertical = height > width
    font_size = 54 if is_vertical else 44
    margin_v = 190 if is_vertical else 68
    margin_lr = 64 if is_vertical else 90

    srt_lines: List[str] = []
    ass_events: List[str] = []
    idx = 1
    for item in timings:
        text = (item.get("text") or "").strip()
        if not text:
            continue
        start = float(item["start"])
        end = float(item["end"])
        if end <= start:
            continue
        safe_ass = text.replace("\n", "\\N").replace("{", "(").replace("}", ")")
        speaker = (item.get("speaker") or "").strip()
        display_line = f"{speaker}: {safe_ass}" if speaker and speaker.lower() != "narrator" else safe_ass

        srt_lines.append(f"{idx}\n{_fmt_srt_time(start)} --> {_fmt_srt_time(end)}\n{text}\n")
        ass_events.append(
            f"Dialogue: 0,{_fmt_ass_time(start)},{_fmt_ass_time(end)},Default,,0,0,0,,{display_line}"
        )
        idx += 1

    srt_path.write_text("\n".join(srt_lines), encoding="utf-8")
    ass_content = f"""[Script Info]
Title: YouTube 3D Animation Studio Subtitles
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Noto Sans Devanagari,{font_size},&H00F5F2EA,&H0000FFFF,&H00141518,&H80000000,1,0,0,0,100,100,0,0,1,3.5,1.5,2,{margin_lr},{margin_lr},{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
""" + "\n".join(ass_events) + "\n"
    ass_path.write_text(ass_content, encoding="utf-8")
    return {"srt_path": str(srt_path), "ass_path": str(ass_path)}


def normalize_scene_clip(
    video_path: Path,
    output_path: Path,
    target_width: int,
    target_height: int,
    fps: int = 24,
    target_duration: Optional[float] = None,
    voice_path: Optional[Path] = None,
    sfx_path: Optional[Path] = None,
    keep_original_audio_gain: float = 0.25,
) -> Dict[str, Any]:
    """Normalize a scene clip to exact resolution/fps and sync its voiceover audio."""
    ffmpeg_bin, _ = ensure_ffmpeg_available()
    v_meta = ffprobe_inspect(video_path)
    if not v_meta["has_video"] or v_meta["duration_sec"] <= 0.1:
        raise FFmpegError(f"Scene clip {video_path.name} has no playable video stream.")

    voice_dur = 0.0
    has_voice = bool(voice_path and Path(voice_path).is_file())
    if has_voice:
        voice_meta = ffprobe_inspect(Path(voice_path))  # type: ignore[arg-type]
        if voice_meta["has_audio"]:
            voice_dur = voice_meta["duration_sec"]
        else:
            has_voice = False

    # Decide final clip duration so Hindi dialogue is never cut off mid-sentence.
    clip_dur = target_duration if (target_duration and target_duration > 1.0) else v_meta["duration_sec"]
    if has_voice and voice_dur > clip_dur:
        clip_dur = min(voice_dur + 0.35, 30.0)
    clip_dur = round(max(1.5, clip_dur), 3)

    output_path.parent.mkdir(parents=True, exist_ok=True)

    # Scale-to-cover + center crop to exact aspect ratio (no ugly black letterbox bars).
    vf_parts = [
        f"scale={target_width}:{target_height}:force_original_aspect_ratio=increase",
        f"crop={target_width}:{target_height}",
        f"fps={fps}",
        "format=yuv420p",
    ]
    if v_meta["duration_sec"] < clip_dur - 0.1:
        pad_tail = round(clip_dur - v_meta["duration_sec"], 3)
        vf_parts.append(f"tpad=stop_mode=clone:stop_duration={pad_tail}")
    vf_parts.append(f"trim=duration={clip_dur},setpts=PTS-STARTPTS")
    vf_chain = ",".join(vf_parts)

    inputs: List[str] = ["-i", str(video_path)]
    audio_mix_inputs: List[str] = []
    filter_parts: List[str] = [f"[0:v]{vf_chain}[vout]"]
    next_idx = 1

    if v_meta["has_audio"] and keep_original_audio_gain > 0.01:
        filter_parts.append(
            f"[0:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume={keep_original_audio_gain:.2f},apad,atrim=duration={clip_dur}[orig_a]"
        )
        audio_mix_inputs.append("[orig_a]")

    if has_voice:
        inputs.extend(["-i", str(voice_path)])
        v_idx = next_idx
        next_idx += 1
        filter_parts.append(
            f"[{v_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume=1.05,adelay=120|120,apad,atrim=duration={clip_dur}[voice_a]"
        )
        audio_mix_inputs.append("[voice_a]")

    if sfx_path and Path(sfx_path).is_file():
        s_meta = ffprobe_inspect(Path(sfx_path))
        if s_meta["has_audio"]:
            inputs.extend(["-i", str(sfx_path)])
            s_idx = next_idx
            next_idx += 1
            filter_parts.append(
                f"[{s_idx}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                f"volume=0.45,apad,atrim=duration={clip_dur}[sfx_a]"
            )
            audio_mix_inputs.append("[sfx_a]")

    if not audio_mix_inputs:
        filter_parts.append(
            f"anullsrc=r=48000:cl=stereo,atrim=duration={clip_dur}[aout]"
        )
    elif len(audio_mix_inputs) == 1:
        filter_parts.append(f"{audio_mix_inputs[0]}anull[aout]")
    else:
        n_in = len(audio_mix_inputs)
        filter_parts.append(
            f"{''.join(audio_mix_inputs)}amix=inputs={n_in}:duration=first:normalize=0,"
            f"alimiter=limit=0.95[aout]"
        )

    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        *inputs,
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        "[vout]",
        "-map",
        "[aout]",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "21",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-ar",
        "48000",
        "-ac",
        "2",
        "-movflags",
        "+faststart",
        str(output_path),
    ]
    _run(cmd, timeout=240)
    return ffprobe_inspect(output_path)


def assemble_final_mp4(
    normalized_clips: List[Path],
    output_mp4: Path,
    music_path: Optional[Path] = None,
    music_volume: float = 0.18,
    ass_subtitle_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Concatenate normalized clips, mix ducked BGM, burn Devanagari ASS subs."""
    ffmpeg_bin, _ = ensure_ffmpeg_available()
    if not normalized_clips:
        raise FFmpegError("No normalized clips available for final assembly.")

    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    concat_file = output_mp4.parent / "concat_list.txt"
    lines = []
    for clip in normalized_clips:
        escaped = str(clip.resolve()).replace("'", "'\\''")
        lines.append(f"file '{escaped}'")
    concat_file.write_text("\n".join(lines) + "\n", encoding="utf-8")

    # Step 1: Concatenate normalized streams cleanly.
    merged_tmp = output_mp4.parent / "merged_raw.mp4"
    _run(
        [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-f",
            "concat",
            "-safe",
            "0",
            "-i",
            str(concat_file),
            "-c",
            "copy",
            str(merged_tmp),
        ],
        timeout=180,
    )
    merged_meta = ffprobe_inspect(merged_tmp)
    total_dur = max(0.5, merged_meta["duration_sec"])

    # Step 2: Optional BGM ducked mix + burned-in Devanagari ASS subtitles.
    has_music = bool(music_path and Path(music_path).is_file())
    has_subs = bool(ass_subtitle_path and Path(ass_subtitle_path).is_file())

    if not has_music and not has_subs:
        merged_tmp.replace(output_mp4)
        return ffprobe_inspect(output_mp4)

    inputs = ["-i", str(merged_tmp)]
    filter_parts: List[str] = []
    v_map = "0:v"
    a_map = "0:a"

    if has_subs:
        # Escape path for FFmpeg libass filter.
        sub_escaped = (
            str(Path(ass_subtitle_path).resolve())  # type: ignore[arg-type]
            .replace("\\", "\\\\")
            .replace(":", "\\:")
            .replace("'", "\\'")
        )
        filter_parts.append(f"[0:v]ass='{sub_escaped}'[vsub]")
        v_map = "[vsub]"

    if has_music:
        inputs.extend(["-stream_loop", "-1", "-i", str(music_path)])
        fade_out_start = max(0.0, total_dur - 1.5)
        filter_parts.append(
            f"[1:a]aformat=sample_rates=48000:channel_layouts=stereo,"
            f"volume={music_volume:.2f},"
            f"atrim=duration={total_dur:.3f},"
            f"afade=t=in:st=0:d=0.6,afade=t=out:st={fade_out_start:.3f}:d=1.5[bgm]"
        )
        filter_parts.append(
            "[0:a]aformat=sample_rates=48000:channel_layouts=stereo[dlg]"
        )
        filter_parts.append(
            "[dlg][bgm]amix=inputs=2:duration=first:normalize=0,"
            "alimiter=limit=0.95[afinal]"
        )
        a_map = "[afinal]"

    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        *inputs,
        "-filter_complex",
        ";".join(filter_parts),
        "-map",
        v_map,
        "-map",
        a_map,
        "-c:v",
        "libx264" if has_subs else "copy",
        *(["-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p"] if has_subs else []),
        "-c:a",
        "aac" if has_music else "copy",
        *(["-b:a", "192k", "-ar", "48000", "-ac", "2"] if has_music else []),
        "-movflags",
        "+faststart",
        str(output_mp4),
    ]
    _run(cmd, timeout=360)
    try:
        merged_tmp.unlink(missing_ok=True)
    except OSError:
        pass
    return ffprobe_inspect(output_mp4)

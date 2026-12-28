"""Music & Sound Effects provider adapter.

Supports:
- ElevenLabs Sound Effects API (POST /v1/sound-generation) when ELEVENLABS_API_KEY is set
- Original local procedural royalty-free WAV background music synthesizer
  (pure Python math + wave module — creates warm cinematic chords & gentle
  marimba-style melodic plucks matched to the scene mood).
"""

from __future__ import annotations

import math
import struct
import wave
from pathlib import Path
from typing import Any, Dict, List

import httpx

from app.providers.llm import MissingCredentialsError, ProviderError
from app.security import SecretVault, vault as default_vault

# Mood -> chord progression (frequencies in Hz) + tempo (beats per second)
MOOD_PALETTES: Dict[str, Dict[str, Any]] = {
    "warm_wonder": {
        "chords": [
            [261.63, 329.63, 392.00, 493.88],  # Cmaj7
            [220.00, 261.63, 329.63, 392.00],  # Am7
            [174.61, 220.00, 261.63, 329.63],  # Fmaj7
            [196.00, 246.94, 293.66, 392.00],  # G6
        ],
        "bar_seconds": 3.2,
    },
    "playful": {
        "chords": [
            [293.66, 369.99, 440.00, 587.33],  # D major
            [246.94, 293.66, 369.99, 493.88],  # Bm
            [196.00, 246.94, 293.66, 392.00],  # G major
            [220.00, 277.18, 329.63, 440.00],  # A major
        ],
        "bar_seconds": 2.4,
    },
    "adventure": {
        "chords": [
            [220.00, 261.63, 329.63, 440.00],  # Am
            [174.61, 220.00, 261.63, 349.23],  # F
            [261.63, 329.63, 392.00, 523.25],  # C
            [196.00, 246.94, 293.66, 392.00],  # G
        ],
        "bar_seconds": 2.2,
    },
    "mystery": {
        "chords": [
            [196.00, 233.08, 293.66, 349.23],  # Gm7
            [155.56, 196.00, 233.08, 293.66],  # Ebmaj7
            [174.61, 207.65, 261.63, 311.13],  # Fm7
            [146.83, 185.00, 220.00, 261.63],  # D7
        ],
        "bar_seconds": 3.6,
    },
    "heartwarming": {
        "chords": [
            [174.61, 220.00, 261.63, 329.63],  # Fmaj7
            [196.00, 246.94, 293.66, 349.23],  # G7sus
            [261.63, 329.63, 392.00, 493.88],  # Cmaj7
            [220.00, 261.63, 329.63, 392.00],  # Am7
        ],
        "bar_seconds": 3.8,
    },
}


def synthesize_procedural_score_wav(
    output_path: Path,
    duration_sec: float,
    mood: str = "warm_wonder",
    sample_rate: int = 44100,
) -> Path:
    """Create a genuine royalty-free ambient animated-film score WAV locally."""
    dur = max(2.0, min(600.0, float(duration_sec)))
    palette = MOOD_PALETTES.get(mood, MOOD_PALETTES["warm_wonder"])
    chords: List[List[float]] = palette["chords"]
    bar_sec: float = palette["bar_seconds"]
    total_samples = int(dur * sample_rate)
    fade_samples = min(int(1.2 * sample_rate), total_samples // 6)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)

        chunk_size = 4096
        buf = bytearray()
        for start in range(0, total_samples, chunk_size):
            end = min(total_samples, start + chunk_size)
            for i in range(start, end):
                t = i / sample_rate
                bar_idx = int(t / bar_sec) % len(chords)
                bar_t = t % bar_sec
                chord = chords[bar_idx]

                # Soft pad envelope per chord bar.
                bar_env = math.sin(math.pi * min(1.0, bar_t / bar_sec)) ** 0.55
                pad = 0.0
                for n_idx, freq in enumerate(chord):
                    pad += math.sin(2.0 * math.pi * (freq * 0.5) * t + n_idx * 0.3) * 0.12
                    pad += math.sin(2.0 * math.pi * freq * t) * 0.06
                pad *= bar_env

                # Gentle marimba/kalimba arpeggio pluck every quarter bar.
                step_sec = bar_sec / 4.0
                step_idx = int(bar_t / step_sec) % len(chord)
                step_t = bar_t % step_sec
                pluck_freq = chord[step_idx] * 2.0
                pluck_env = math.exp(-step_t * 6.5) * min(1.0, step_t / 0.008)
                pluck = (
                    math.sin(2.0 * math.pi * pluck_freq * t)
                    + 0.25 * math.sin(4.0 * math.pi * pluck_freq * t)
                ) * pluck_env * 0.10

                # Subtle stereo spread.
                left = (pad * 0.96 + pluck * 1.1)
                right = (pad * 1.04 + pluck * 0.85)

                # Global fade-in / fade-out.
                if i < fade_samples:
                    g = i / max(1, fade_samples)
                elif i > total_samples - fade_samples:
                    g = (total_samples - i) / max(1, fade_samples)
                else:
                    g = 1.0

                l_val = max(-32767, min(32767, int(left * g * 28000)))
                r_val = max(-32767, min(32767, int(right * g * 28000)))
                buf.extend(struct.pack("<hh", l_val, r_val))
            wf.writeframes(buf)
            buf.clear()

    return output_path


class AudioSfxProvider:
    """Produces background music beds and optional ElevenLabs sound effects."""

    def __init__(self, secret_vault: SecretVault = default_vault) -> None:
        self.vault = secret_vault

    def generate_music_bed(
        self,
        output_path: Path,
        duration_sec: float,
        mood: str = "warm_wonder",
    ) -> Dict[str, Any]:
        """Generate original royalty-free WAV background music."""
        wav_path = output_path.with_suffix(".wav")
        synthesize_procedural_score_wav(wav_path, duration_sec=duration_sec, mood=mood)
        return {
            "provider": "procedural_synth_wav",
            "mood": mood,
            "path": str(wav_path),
            "duration_sec": round(duration_sec, 2),
        }

    def generate_sfx(
        self,
        cue_prompt: str,
        output_path: Path,
        duration_sec: float = 3.0,
    ) -> Dict[str, Any]:
        cfg = self.vault.get_config()
        if cfg["sfx_provider"] == "elevenlabs":
            api_key = self.vault.get_secret("ELEVENLABS_API_KEY")
            if not api_key:
                raise MissingCredentialsError("ELEVENLABS_API_KEY", "ElevenLabs Sound Effects")
            return self._call_elevenlabs_sfx(api_key, cue_prompt, output_path, duration_sec)
        # Procedural mode skips external SFX API calls cleanly without faking AI SFX.
        return {
            "provider": "skipped_procedural_mode",
            "path": None,
            "note": "Using procedural background music bed; enable ElevenLabs SFX for AI foley.",
        }

    def _call_elevenlabs_sfx(
        self,
        api_key: str,
        prompt: str,
        output_path: Path,
        duration_sec: float,
    ) -> Dict[str, Any]:
        clamped = max(0.5, min(30.0, float(duration_sec)))
        url = "https://api.elevenlabs.io/v1/sound-generation"
        headers = {
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        }
        payload = {
            "text": prompt[:440],
            "duration_seconds": clamped,
            "prompt_influence": 0.4,
            "model_id": "eleven_text_to_sound_v2",
        }
        try:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(f"ElevenLabs SFX network error: {exc}", provider="elevenlabs_sfx") from exc

        if resp.status_code >= 400:
            raise ProviderError(
                f"ElevenLabs SFX error ({resp.status_code}): {resp.text[:300]}",
                provider="elevenlabs_sfx",
                status_code=resp.status_code,
            )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(resp.content)
        return {"provider": "elevenlabs:eleven_text_to_sound_v2", "path": str(output_path)}

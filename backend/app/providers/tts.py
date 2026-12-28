"""Hindi Voice Generation (TTS) provider adapters.

Supports:
- ElevenLabs (eleven_multilingual_v2 / eleven_v4) — native Hindi voices
- OpenAI TTS (gpt-4o-mini-tts) — expressive Hindi voice direction
- Microsoft Edge Neural TTS (hi-IN-MadhurNeural, hi-IN-SwaraNeural)
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, Optional

import httpx

from app.providers.llm import MissingCredentialsError, ProviderError
from app.security import SecretVault, vault as default_vault


class HindiTTSProvider:
    """Synthesizes natural spoken Hindi dialogue and narration to MP3 files."""

    def __init__(self, secret_vault: SecretVault = default_vault) -> None:
        self.vault = secret_vault

    def synthesize(
        self,
        text_hi: str,
        output_path: Path,
        voice_hint: Optional[str] = None,
        style_instructions: Optional[str] = None,
        provider_override: Optional[str] = None,
    ) -> Dict[str, Any]:
        cleaned = (text_hi or "").strip()
        if not cleaned:
            raise ProviderError("Cannot synthesize empty Hindi dialogue.", provider="tts")

        cfg = self.vault.get_config()
        provider = (provider_override or cfg["tts_provider"]).strip()
        output_path.parent.mkdir(parents=True, exist_ok=True)

        if provider == "elevenlabs":
            api_key = self.vault.get_secret("ELEVENLABS_API_KEY")
            if not api_key:
                raise MissingCredentialsError("ELEVENLABS_API_KEY", "ElevenLabs Hindi TTS")
            voice_id = (
                voice_hint
                if voice_hint and not voice_hint.startswith("hi-IN-")
                else cfg["elevenlabs_voice_id"]
            )
            return self._call_elevenlabs(
                api_key=api_key,
                voice_id=voice_id,
                model_id=cfg["elevenlabs_tts_model"],
                text=cleaned,
                output_path=output_path,
            )

        if provider == "openai":
            api_key = self.vault.get_secret("OPENAI_API_KEY")
            if not api_key:
                raise MissingCredentialsError("OPENAI_API_KEY", "OpenAI Hindi TTS")
            voice = (
                voice_hint
                if voice_hint in {"alloy", "ash", "ballad", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer", "verse"}
                else cfg["openai_tts_voice"]
            )
            return self._call_openai_tts(
                api_key=api_key,
                voice=voice,
                text=cleaned,
                instructions=style_instructions or "Speak natural, warm, expressive Hindi suitable for a family-friendly 3D animated film.",
                output_path=output_path,
            )

        if provider == "edge_tts":
            voice = (
                voice_hint
                if voice_hint and voice_hint.startswith("hi-IN-")
                else cfg["edge_tts_default_voice"]
            )
            return self._call_edge_tts(voice=voice, text=cleaned, output_path=output_path)

        raise ProviderError(f"Unsupported TTS provider '{provider}'.", provider=provider)

    def _call_elevenlabs(
        self,
        api_key: str,
        voice_id: str,
        model_id: str,
        text: str,
        output_path: Path,
    ) -> Dict[str, Any]:
        url = f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
        headers = {
            "xi-api-key": api_key,
            "Content-Type": "application/json",
            "Accept": "audio/mpeg",
        }
        payload = {
            "text": text,
            "model_id": model_id,
            "voice_settings": {
                "stability": 0.45,
                "similarity_boost": 0.78,
                "style": 0.35,
            },
        }
        try:
            with httpx.Client(timeout=90.0) as client:
                resp = client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(f"ElevenLabs network error: {exc}", provider="elevenlabs") from exc

        if resp.status_code >= 400:
            raise ProviderError(
                f"ElevenLabs TTS error ({resp.status_code}): {resp.text[:300]}",
                provider="elevenlabs",
                status_code=resp.status_code,
            )
        output_path.write_bytes(resp.content)
        return {"provider": f"elevenlabs:{model_id}", "voice": voice_id, "path": str(output_path)}

    def _call_openai_tts(
        self,
        api_key: str,
        voice: str,
        text: str,
        instructions: str,
        output_path: Path,
    ) -> Dict[str, Any]:
        url = "https://api.openai.com/v1/audio/speech"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": "gpt-4o-mini-tts",
            "voice": voice,
            "input": text,
            "instructions": instructions,
            "response_format": "mp3",
        }
        try:
            with httpx.Client(timeout=90.0) as client:
                resp = client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(f"OpenAI TTS network error: {exc}", provider="openai_tts") from exc

        if resp.status_code >= 400:
            raise ProviderError(
                f"OpenAI TTS error ({resp.status_code}): {resp.text[:300]}",
                provider="openai_tts",
                status_code=resp.status_code,
            )
        output_path.write_bytes(resp.content)
        return {"provider": "openai:gpt-4o-mini-tts", "voice": voice, "path": str(output_path)}

    def _call_edge_tts(self, voice: str, text: str, output_path: Path) -> Dict[str, Any]:
        try:
            import edge_tts  # type: ignore[import-untyped]
        except ImportError as exc:
            raise ProviderError("edge-tts package is not installed.", provider="edge_tts") from exc

        async def _run() -> None:
            communicate = edge_tts.Communicate(text=text, voice=voice)
            await communicate.save(str(output_path))

        try:
            asyncio.run(_run())
        except Exception as exc:
            raise ProviderError(
                f"Edge Neural Hindi TTS failed ({exc}). Configure ElevenLabs or OpenAI TTS in API Settings if network access is restricted.",
                provider="edge_tts",
            ) from exc

        if not output_path.is_file() or output_path.stat().st_size < 256:
            raise ProviderError("Edge Neural TTS returned an empty audio file.", provider="edge_tts")
        return {"provider": "edge_tts", "voice": voice, "path": str(output_path)}

    def test_connection(self, provider: str) -> Dict[str, Any]:
        if provider == "elevenlabs":
            key = self.vault.get_secret("ELEVENLABS_API_KEY")
            if not key:
                raise MissingCredentialsError("ELEVENLABS_API_KEY", "ElevenLabs")
            with httpx.Client(timeout=15.0) as client:
                resp = client.get("https://api.elevenlabs.io/v1/user", headers={"xi-api-key": key})
            if resp.status_code >= 400:
                raise ProviderError(f"ElevenLabs key check failed ({resp.status_code})", "elevenlabs", resp.status_code)
            return {"ok": True, "provider": "elevenlabs", "message": "ElevenLabs API key verified."}
        if provider == "edge_tts":
            return {"ok": True, "provider": "edge_tts", "message": "Edge Neural TTS selected (no API key required; requires internet access at render time)."}
        raise ProviderError(f"Unsupported TTS test provider: {provider}", provider)

"""Real AI video-generation API adapters.

Supported providers (all verified live API endpoints):
- Google Gemini Omni 1.2 Flash (POST /v1beta/interactions)
- Runway Dev API (POST /v1/text_to_video or /v1/image_to_video)
- Replicate Video API (POST /v1/models/{owner}/{name}/predictions)

Never simulates video clips or creates placeholder MP4s. Missing credentials
strictly raise MissingCredentialsError (HTTP 428).
"""

from __future__ import annotations

import base64
import mimetypes
import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import httpx

from app.config import FORMAT_SPECS, PROVIDER_CATALOG
from app.providers.llm import MissingCredentialsError, ProviderError
from app.security import SecretVault, vault as default_vault


def _image_to_inline(path: Path) -> Dict[str, str]:
    mime, _ = mimetypes.guess_type(str(path))
    if mime not in ("image/png", "image/jpeg", "image/webp"):
        mime = "image/png"
    return {
        "mime_type": mime,
        "data": base64.b64encode(path.read_bytes()).decode("ascii"),
    }


def _image_to_data_uri(path: Path) -> str:
    info = _image_to_inline(path)
    return f"data:{info['mime_type']};base64,{info['data']}"


def _write_validated_mp4(dest: Path, raw_bytes: bytes, provider: str) -> Path:
    if len(raw_bytes) < 1024:
        raise ProviderError(
            f"{provider} returned unexpectedly small output ({len(raw_bytes)} bytes).",
            provider=provider,
        )
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    tmp.write_bytes(raw_bytes)
    tmp.replace(dest)
    return dest


class VideoGenerationProvider:
    """Dispatches real video clip requests to the configured external provider."""

    def __init__(self, secret_vault: SecretVault = default_vault) -> None:
        self.vault = secret_vault

    def resolve_provider(self, override: Optional[str] = None) -> Dict[str, Any]:
        cfg = self.vault.get_config()
        provider_id = (override or cfg["video_provider"]).strip()
        meta = next((p for p in PROVIDER_CATALOG["video"] if p["id"] == provider_id), None)
        if not meta:
            raise ProviderError(f"Unknown video provider '{provider_id}'.", provider=provider_id)
        api_key = self.vault.get_secret(meta["required_key"])
        if not api_key:
            raise MissingCredentialsError(
                key_name=meta["required_key"],
                provider=meta["name"],
                message=(
                    f"Cannot generate video: {meta['required_key']} is missing. "
                    f"Open API Settings to configure {meta['name']} ({meta['docs_url']})."
                ),
            )
        return {"meta": meta, "api_key": api_key, "config": cfg}

    def generate_clip(
        self,
        prompt: str,
        output_path: Path,
        video_format: str = "shorts",
        duration_sec: float = 6.0,
        reference_images: Optional[List[Path]] = None,
        provider_override: Optional[str] = None,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        resolved = self.resolve_provider(override=provider_override)
        provider_id = resolved["meta"]["id"]
        api_key = resolved["api_key"]
        cfg = resolved["config"]
        refs = [p for p in (reference_images or []) if p and p.is_file()][:6]

        if provider_id == "gemini_omni":
            return self._generate_gemini_omni(
                api_key=api_key,
                model=cfg["gemini_video_model"],
                resolution=cfg["gemini_video_resolution"],
                prompt=prompt,
                output_path=output_path,
                video_format=video_format,
                duration_sec=duration_sec,
                refs=refs,
                on_status=on_status,
            )
        if provider_id == "runway":
            return self._generate_runway(
                api_key=api_key,
                model=cfg["runway_video_model"],
                prompt=prompt,
                output_path=output_path,
                video_format=video_format,
                duration_sec=duration_sec,
                refs=refs,
                on_status=on_status,
            )
        if provider_id == "replicate":
            return self._generate_replicate(
                api_key=api_key,
                model_slug=cfg["replicate_video_model"],
                prompt=prompt,
                output_path=output_path,
                video_format=video_format,
                duration_sec=duration_sec,
                refs=refs,
                on_status=on_status,
            )
        raise ProviderError(f"Unsupported video provider: {provider_id}", provider=provider_id)

    def _generate_gemini_omni(
        self,
        api_key: str,
        model: str,
        resolution: str,
        prompt: str,
        output_path: Path,
        video_format: str,
        duration_sec: float,
        refs: List[Path],
        on_status: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        spec = FORMAT_SPECS.get(video_format, FORMAT_SPECS["shorts"])
        clamped = max(3, min(15, int(round(duration_sec))))
        headers = {
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        }
        if refs:
            content_input: Any = []
            for img in refs[:6]:
                inline = _image_to_inline(img)
                content_input.append({"type": "image", "mime_type": inline["mime_type"], "data": inline["data"]})
            content_input.append(
                {
                    "type": "text",
                    "text": (
                        "Use the provided reference image(s) strictly for consistent character "
                        "design, face, colors, and clothing. " + prompt
                    ),
                }
            )
        else:
            content_input = prompt

        payload: Dict[str, Any] = {
            "model": model,
            "input": content_input,
            "response_format": {
                "type": "video",
                "aspect_ratio": spec["aspect_ratio"],
                "duration": f"{clamped}s",
                "resolution": resolution if resolution in ("360p", "720p", "1080p", "4k") else "720p",
                "delivery": "uri",
            },
            "background": True,
            "store": True,
        }
        if on_status:
            on_status(f"Submitting shot to Gemini Omni ({model}, {spec['aspect_ratio']}, {clamped}s)…")

        url = "https://generativelanguage.googleapis.com/v1beta/interactions"
        try:
            with httpx.Client(timeout=180.0) as client:
                resp = client.post(url, headers=headers, json=payload)
                if resp.status_code >= 400:
                    raise ProviderError(
                        f"Gemini Omni error ({resp.status_code}): {resp.text[:500]}",
                        provider="gemini_omni",
                        status_code=resp.status_code,
                    )
                data = resp.json()
                interaction_id = data.get("id")
                status = data.get("status", "completed")

                # Poll background interaction if not immediately completed.
                deadline = time.monotonic() + 420.0
                while status not in ("completed", "failed", "cancelled") and interaction_id:
                    if time.monotonic() > deadline:
                        raise ProviderError("Gemini Omni generation timed out after 7 minutes.", "gemini_omni")
                    if on_status:
                        on_status(f"Gemini Omni rendering ({status})…")
                    time.sleep(6.0)
                    poll = client.get(f"{url}/{interaction_id}", headers={"x-goog-api-key": api_key})
                    if poll.status_code >= 400:
                        raise ProviderError(
                            f"Gemini Omni polling error ({poll.status_code}): {poll.text[:300]}",
                            provider="gemini_omni",
                            status_code=poll.status_code,
                        )
                    data = poll.json()
                    status = data.get("status", "unknown")

                if status in ("failed", "cancelled"):
                    raise ProviderError(
                        f"Gemini Omni task {status}: {data.get('error', data)}",
                        provider="gemini_omni",
                    )

                # Extract video from steps[].content[] (either uri or inline base64 data).
                video_item = None
                for step in data.get("steps", []):
                    if step.get("type") == "model_output":
                        for item in step.get("content", []):
                            if item.get("type") == "video":
                                video_item = item
                                break
                if not video_item:
                    raise ProviderError(
                        "Gemini Omni completed without returning a video content block.",
                        provider="gemini_omni",
                    )

                if video_item.get("uri"):
                    dl_uri = video_item["uri"]
                    # If URI refers to Files API, wait briefly until ACTIVE if needed.
                    if "/files/" in dl_uri:
                        file_id = dl_uri.split("/files/")[1].split(":")[0].split("?")[0]
                        for _ in range(24):
                            meta_resp = client.get(
                                f"https://generativelanguage.googleapis.com/v1beta/files/{file_id}",
                                headers={"x-goog-api-key": api_key},
                            )
                            if meta_resp.status_code == 200:
                                fstate = meta_resp.json().get("state")
                                if fstate == "ACTIVE":
                                    break
                                if fstate == "FAILED":
                                    raise ProviderError("Gemini Files API processing failed.", "gemini_omni")
                            time.sleep(4.0)
                    dl = client.get(dl_uri, headers={"x-goog-api-key": api_key}, follow_redirects=True)
                    if dl.status_code >= 400:
                        raise ProviderError(
                            f"Failed downloading Gemini Omni clip ({dl.status_code}).",
                            provider="gemini_omni",
                            status_code=dl.status_code,
                        )
                    raw_bytes = dl.content
                elif video_item.get("data"):
                    raw_bytes = base64.b64decode(video_item["data"])
                else:
                    raise ProviderError("Gemini Omni video block missing both uri and data.", "gemini_omni")

        except httpx.HTTPError as exc:
            raise ProviderError(f"Gemini Omni network error: {exc}", provider="gemini_omni") from exc

        _write_validated_mp4(output_path, raw_bytes, "gemini_omni")
        return {
            "provider": f"gemini_omni:{model}",
            "path": str(output_path),
            "bytes": len(raw_bytes),
            "interaction_id": interaction_id,
            "has_native_audio": True,
        }

    def _generate_runway(
        self,
        api_key: str,
        model: str,
        prompt: str,
        output_path: Path,
        video_format: str,
        duration_sec: float,
        refs: List[Path],
        on_status: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        spec = FORMAT_SPECS.get(video_format, FORMAT_SPECS["shorts"])
        clamped = max(5, min(10, int(round(duration_sec))))
        headers = {
            "Authorization": f"Bearer {api_key}",
            "X-Runway-Version": "2024-11-06",
            "Content-Type": "application/json",
        }
        base_url = "https://api.dev.runwayml.com/v1"
        if refs:
            endpoint = f"{base_url}/image_to_video"
            body: Dict[str, Any] = {
                "model": model,
                "promptImage": _image_to_data_uri(refs[0]),
                "promptText": prompt[:1000],
                "ratio": spec["runway_ratio"],
                "duration": clamped,
            }
        else:
            endpoint = f"{base_url}/text_to_video"
            body = {
                "model": model,
                "promptText": prompt[:1000],
                "ratio": spec["runway_ratio"],
                "duration": clamped,
            }

        if on_status:
            on_status(f"Submitting shot to Runway ({model}, {spec['runway_ratio']}, {clamped}s)…")

        try:
            with httpx.Client(timeout=120.0) as client:
                resp = client.post(endpoint, headers=headers, json=body)
                if resp.status_code >= 400:
                    raise ProviderError(
                        f"Runway API error ({resp.status_code}): {resp.text[:400]}",
                        provider="runway",
                        status_code=resp.status_code,
                    )
                task_id = resp.json().get("id")
                if not task_id:
                    raise ProviderError("Runway response missing task id.", "runway")

                deadline = time.monotonic() + 480.0
                while True:
                    if time.monotonic() > deadline:
                        raise ProviderError("Runway task timed out after 8 minutes.", "runway")
                    time.sleep(6.0)
                    poll = client.get(f"{base_url}/tasks/{task_id}", headers=headers)
                    if poll.status_code >= 400:
                        raise ProviderError(
                            f"Runway task poll error ({poll.status_code}): {poll.text[:300]}",
                            provider="runway",
                            status_code=poll.status_code,
                        )
                    pdata = poll.json()
                    status = pdata.get("status", "UNKNOWN")
                    if on_status:
                        on_status(f"Runway rendering ({status})…")
                    if status == "SUCCEEDED":
                        outputs = pdata.get("output") or []
                        if not outputs:
                            raise ProviderError("Runway succeeded without output URL.", "runway")
                        dl = client.get(outputs[0], follow_redirects=True)
                        dl.raise_for_status()
                        raw_bytes = dl.content
                        break
                    if status in ("FAILED", "CANCELLED", "CANCELED"):
                        raise ProviderError(
                            f"Runway task {status}: {pdata.get('failure') or pdata.get('failureCode')}",
                            provider="runway",
                        )
        except httpx.HTTPError as exc:
            raise ProviderError(f"Runway network error: {exc}", provider="runway") from exc

        _write_validated_mp4(output_path, raw_bytes, "runway")
        return {
            "provider": f"runway:{model}",
            "path": str(output_path),
            "bytes": len(raw_bytes),
            "task_id": task_id,
            "has_native_audio": False,
        }

    def _generate_replicate(
        self,
        api_key: str,
        model_slug: str,
        prompt: str,
        output_path: Path,
        video_format: str,
        duration_sec: float,
        refs: List[Path],
        on_status: Optional[Callable[[str], None]] = None,
    ) -> Dict[str, Any]:
        slug = model_slug.strip().strip("/")
        if "/" not in slug:
            raise ProviderError(
                f"Invalid Replicate model slug '{slug}'. Expected format 'owner/model'.",
                provider="replicate",
            )
        owner, name = slug.split("/", 1)
        spec = FORMAT_SPECS.get(video_format, FORMAT_SPECS["shorts"])
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        model_input: Dict[str, Any] = {"prompt": prompt}
        if "wan" in name.lower():
            model_input["aspect_ratio"] = spec["aspect_ratio"]
        if refs:
            if "minimax" in owner.lower():
                model_input["first_frame_image"] = _image_to_data_uri(refs[0])
            else:
                model_input["image"] = _image_to_data_uri(refs[0])

        if on_status:
            on_status(f"Submitting shot to Replicate ({slug})…")

        endpoint = f"https://api.replicate.com/v1/models/{owner}/{name}/predictions"
        try:
            with httpx.Client(timeout=120.0) as client:
                resp = client.post(endpoint, headers=headers, json={"input": model_input})
                if resp.status_code >= 400:
                    raise ProviderError(
                        f"Replicate API error ({resp.status_code}): {resp.text[:400]}",
                        provider="replicate",
                        status_code=resp.status_code,
                    )
                pdata = resp.json()
                get_url = pdata.get("urls", {}).get("get") or (
                    f"https://api.replicate.com/v1/predictions/{pdata.get('id')}"
                )
                deadline = time.monotonic() + 480.0
                while pdata.get("status") not in ("succeeded", "failed", "canceled"):
                    if time.monotonic() > deadline:
                        raise ProviderError("Replicate prediction timed out after 8 minutes.", "replicate")
                    time.sleep(5.0)
                    poll = client.get(get_url, headers=headers)
                    if poll.status_code >= 400:
                        raise ProviderError(
                            f"Replicate poll error ({poll.status_code}): {poll.text[:300]}",
                            provider="replicate",
                            status_code=poll.status_code,
                        )
                    pdata = poll.json()
                    if on_status:
                        on_status(f"Replicate rendering ({pdata.get('status')})…")

                if pdata.get("status") != "succeeded":
                    raise ProviderError(
                        f"Replicate prediction {pdata.get('status')}: {pdata.get('error')}",
                        provider="replicate",
                    )
                output = pdata.get("output")
                video_url = output[0] if isinstance(output, list) and output else output
                if not isinstance(video_url, str) or not video_url.startswith("http"):
                    raise ProviderError("Replicate succeeded without a downloadable video URL.", "replicate")
                dl = client.get(video_url, follow_redirects=True)
                dl.raise_for_status()
                raw_bytes = dl.content
        except httpx.HTTPError as exc:
            raise ProviderError(f"Replicate network error: {exc}", provider="replicate") from exc

        _write_validated_mp4(output_path, raw_bytes, "replicate")
        return {
            "provider": f"replicate:{slug}",
            "path": str(output_path),
            "bytes": len(raw_bytes),
            "prediction_id": pdata.get("id"),
            "has_native_audio": False,
        }

    def test_connection(self, provider: str) -> Dict[str, Any]:
        resolved = self.resolve_provider(override=provider)
        api_key = resolved["api_key"]
        with httpx.Client(timeout=15.0) as client:
            if provider == "gemini_omni":
                resp = client.get(
                    "https://generativelanguage.googleapis.com/v1beta/models",
                    headers={"x-goog-api-key": api_key},
                )
            elif provider == "runway":
                resp = client.get(
                    "https://api.dev.runwayml.com/v1/organization",
                    headers={"Authorization": f"Bearer {api_key}", "X-Runway-Version": "2024-11-06"},
                )
            elif provider == "replicate":
                resp = client.get(
                    "https://api.replicate.com/v1/account",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
            else:
                raise ProviderError(f"Unknown video provider: {provider}", provider)

        if resp.status_code >= 400:
            raise ProviderError(
                f"{provider} credential check failed ({resp.status_code}): {resp.text[:250]}",
                provider=provider,
                status_code=resp.status_code,
            )
        return {"ok": True, "provider": provider, "message": f"{resolved['meta']['name']} API credentials verified."}

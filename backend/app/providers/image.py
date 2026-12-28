"""Optional character reference image generator via OpenAI Images API."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Dict

import httpx

from app.providers.llm import MissingCredentialsError, ProviderError
from app.security import SecretVault, vault as default_vault


class ReferenceImageProvider:
    """Generates character reference sheets when OPENAI_API_KEY is configured."""

    def __init__(self, secret_vault: SecretVault = default_vault) -> None:
        self.vault = secret_vault

    def generate_reference_image(self, prompt: str, output_path: Path) -> Dict[str, Any]:
        api_key = self.vault.get_secret("OPENAI_API_KEY")
        if not api_key:
            raise MissingCredentialsError(
                "OPENAI_API_KEY",
                "OpenAI Image Generation",
                "Configure OPENAI_API_KEY to generate character reference sheets, or upload a PNG/JPG manually.",
            )
        url = "https://api.openai.com/v1/images/generations"
        headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
        payload = {
            "model": "gpt-image-1",
            "prompt": prompt,
            "size": "1024x1024",
            "quality": "medium",
        }
        try:
            with httpx.Client(timeout=120.0) as client:
                resp = client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(f"OpenAI Images network error: {exc}", "openai_images") from exc
        if resp.status_code >= 400:
            raise ProviderError(
                f"OpenAI Images error ({resp.status_code}): {resp.text[:300]}",
                "openai_images",
                resp.status_code,
            )
        item = (resp.json().get("data") or [{}])[0]
        if item.get("b64_json"):
            raw = base64.b64decode(item["b64_json"])
        elif item.get("url"):
            with httpx.Client(timeout=60.0) as client:
                dl = client.get(item["url"], follow_redirects=True)
                dl.raise_for_status()
                raw = dl.content
        else:
            raise ProviderError("OpenAI Images response contained no image data.", "openai_images")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(raw)
        return {"provider": "openai:gpt-image-1", "path": str(output_path)}

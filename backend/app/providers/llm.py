"""LLM provider adapter supporting Google Gemini (Interactions API) and OpenAI."""

from __future__ import annotations

import json
import re
from typing import Any, Dict, Optional

import httpx

from app.security import SecretVault, vault as default_vault


class ProviderError(RuntimeError):
    """Structured error raised when an external provider call fails."""

    def __init__(self, message: str, provider: str = "", status_code: Optional[int] = None) -> None:
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code


class MissingCredentialsError(ProviderError):
    """Raised when a required API key is absent (never silently simulated)."""

    def __init__(self, key_name: str, provider: str, message: Optional[str] = None) -> None:
        super().__init__(
            message or f"Missing API key {key_name} required for {provider}.",
            provider=provider,
            status_code=428,
        )
        self.key_name = key_name


def extract_json_object(raw_text: str) -> Dict[str, Any]:
    """Extract a JSON object from LLM text output (handles fenced code blocks)."""
    text = raw_text.strip()
    if not text:
        raise ValueError("LLM returned empty response.")
    # Direct parse first.
    try:
        parsed = json.loads(text)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    # Fenced ```json ... ``` block.
    match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    if match:
        parsed = json.loads(match.group(1))
        if isinstance(parsed, dict):
            return parsed
    # Outermost {...} slice.
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(text[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("Could not parse JSON object from LLM response.")


class LLMProvider:
    """Unified JSON-mode LLM client over Gemini Interactions API and OpenAI."""

    def __init__(self, secret_vault: SecretVault = default_vault) -> None:
        self.vault = secret_vault

    def is_configured(self) -> bool:
        cfg = self.vault.get_config()
        pref = cfg["llm_provider"]
        if pref == "gemini" and self.vault.get_secret("GEMINI_API_KEY"):
            return True
        if pref == "openai" and self.vault.get_secret("OPENAI_API_KEY"):
            return True
        return bool(self.vault.get_secret("GEMINI_API_KEY") or self.vault.get_secret("OPENAI_API_KEY"))

    def active_provider_name(self) -> Optional[str]:
        cfg = self.vault.get_config()
        pref = cfg["llm_provider"]
        if pref == "gemini" and self.vault.get_secret("GEMINI_API_KEY"):
            return f"gemini:{cfg['gemini_llm_model']}"
        if pref == "openai" and self.vault.get_secret("OPENAI_API_KEY"):
            return f"openai:{cfg['openai_llm_model']}"
        if self.vault.get_secret("GEMINI_API_KEY"):
            return f"gemini:{cfg['gemini_llm_model']}"
        if self.vault.get_secret("OPENAI_API_KEY"):
            return f"openai:{cfg['openai_llm_model']}"
        return None

    def generate_json(self, system_prompt: str, user_prompt: str, timeout: float = 90.0) -> Dict[str, Any]:
        cfg = self.vault.get_config()
        pref = cfg["llm_provider"]
        gemini_key = self.vault.get_secret("GEMINI_API_KEY")
        openai_key = self.vault.get_secret("OPENAI_API_KEY")

        if pref == "gemini" and gemini_key:
            return self._call_gemini(gemini_key, cfg["gemini_llm_model"], system_prompt, user_prompt, timeout)
        if pref == "openai" and openai_key:
            return self._call_openai(openai_key, cfg["openai_llm_model"], system_prompt, user_prompt, timeout)
        if gemini_key:
            return self._call_gemini(gemini_key, cfg["gemini_llm_model"], system_prompt, user_prompt, timeout)
        if openai_key:
            return self._call_openai(openai_key, cfg["openai_llm_model"], system_prompt, user_prompt, timeout)

        raise MissingCredentialsError(
            key_name="GEMINI_API_KEY",
            provider="LLM Creative Agents",
            message="Configure GEMINI_API_KEY or OPENAI_API_KEY in API Settings to run live AI agents.",
        )

    def _call_gemini(
        self,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        timeout: float,
    ) -> Dict[str, Any]:
        url = "https://generativelanguage.googleapis.com/v1beta/interactions"
        headers = {
            "x-goog-api-key": api_key,
            "Content-Type": "application/json",
        }
        # Note: Do NOT send deprecated temperature/top_p/top_k on Gemini 3.5+/4 models.
        payload: Dict[str, Any] = {
            "model": model,
            "system_instruction": (
                system_prompt
                + "\nRespond with ONLY a valid JSON object. Do not include markdown commentary."
            ),
            "input": user_prompt,
            "store": False,
        }
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(f"Gemini network error: {exc}", provider="gemini") from exc

        if resp.status_code >= 400:
            raise ProviderError(
                f"Gemini API error ({resp.status_code}): {resp.text[:400]}",
                provider="gemini",
                status_code=resp.status_code,
            )

        data = resp.json()
        # Extract last text block from steps[].content[] per Interactions REST schema.
        text_parts = []
        for step in data.get("steps", []):
            if step.get("type") == "model_output":
                for item in step.get("content", []):
                    if item.get("type") == "text" and item.get("text"):
                        text_parts.append(item["text"])
        raw_text = "\n".join(text_parts).strip()
        try:
            return extract_json_object(raw_text)
        except (ValueError, json.JSONDecodeError) as exc:
            raise ProviderError(
                f"Gemini returned invalid JSON: {exc}. Preview: {raw_text[:200]}",
                provider="gemini",
            ) from exc

    def _call_openai(
        self,
        api_key: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        timeout: float,
    ) -> Dict[str, Any]:
        url = "https://api.openai.com/v1/chat/completions"
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        payload: Dict[str, Any] = {
            "model": model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "response_format": {"type": "json_object"},
        }
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            raise ProviderError(f"OpenAI network error: {exc}", provider="openai") from exc

        if resp.status_code >= 400:
            raise ProviderError(
                f"OpenAI API error ({resp.status_code}): {resp.text[:400]}",
                provider="openai",
                status_code=resp.status_code,
            )
        data = resp.json()
        raw_text = data["choices"][0]["message"]["content"]
        try:
            return extract_json_object(raw_text)
        except (ValueError, json.JSONDecodeError) as exc:
            raise ProviderError(f"OpenAI returned invalid JSON: {exc}", provider="openai") from exc

    def test_connection(self, provider: str) -> Dict[str, Any]:
        if provider == "gemini":
            key = self.vault.get_secret("GEMINI_API_KEY")
            if not key:
                raise MissingCredentialsError("GEMINI_API_KEY", "Google Gemini")
            url = "https://generativelanguage.googleapis.com/v1beta/models"
            with httpx.Client(timeout=15.0) as client:
                resp = client.get(url, headers={"x-goog-api-key": key})
            if resp.status_code >= 400:
                raise ProviderError(f"Gemini key check failed ({resp.status_code})", "gemini", resp.status_code)
            models = [m.get("name", "").split("/")[-1] for m in resp.json().get("models", [])][:8]
            return {"ok": True, "provider": "gemini", "sample_models": models}

        if provider == "openai":
            key = self.vault.get_secret("OPENAI_API_KEY")
            if not key:
                raise MissingCredentialsError("OPENAI_API_KEY", "OpenAI")
            with httpx.Client(timeout=15.0) as client:
                resp = client.get(
                    "https://api.openai.com/v1/models",
                    headers={"Authorization": f"Bearer {key}"},
                )
            if resp.status_code >= 400:
                raise ProviderError(f"OpenAI key check failed ({resp.status_code})", "openai", resp.status_code)
            return {"ok": True, "provider": "openai", "message": "OpenAI API key verified."}

        raise ProviderError(f"Unsupported LLM test provider: {provider}", provider)

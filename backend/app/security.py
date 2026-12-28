"""Encrypted local secret vault for secure API key management.

Keys are encrypted at rest with Fernet symmetric encryption using a local
key file restricted to mode 0600. Secrets are NEVER returned in full by the
API, NEVER logged, and NEVER bundled into exported project ZIPs.
"""

from __future__ import annotations

import json
import os
import stat
import threading
from pathlib import Path
from typing import Dict, Any, Optional

from cryptography.fernet import Fernet, InvalidToken

from app.config import (
    MANAGED_CONFIG_DEFAULTS,
    MANAGED_SECRET_KEYS,
    PROVIDER_CATALOG,
    SECRET_KEY_PATH,
    SECRETS_FILE_PATH,
)

_LOCK = threading.Lock()


def mask_secret(value: Optional[str]) -> str:
    """Return a non-sensitive masked preview of a secret."""
    if not value:
        return ""
    stripped = value.strip()
    if len(stripped) <= 8:
        return "•" * len(stripped)
    return f"{stripped[:4]}••••{stripped[-4:]}"


class SecretVault:
    """Thread-safe encrypted API key and provider config store."""

    def __init__(
        self,
        key_path: Path = SECRET_KEY_PATH,
        vault_path: Path = SECRETS_FILE_PATH,
    ) -> None:
        self.key_path = Path(key_path)
        self.vault_path = Path(vault_path)
        self.key_path.parent.mkdir(parents=True, exist_ok=True)
        self._fernet = self._load_or_create_fernet()

    def _load_or_create_fernet(self) -> Fernet:
        if not self.key_path.exists():
            key = Fernet.generate_key()
            fd = os.open(
                str(self.key_path),
                os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                stat.S_IRUSR | stat.S_IWUSR,
            )
            with os.fdopen(fd, "wb") as f:
                f.write(key)
        else:
            try:
                os.chmod(self.key_path, stat.S_IRUSR | stat.S_IWUSR)
            except OSError:
                pass
            key = self.key_path.read_bytes().strip()
        return Fernet(key)

    def _read_raw(self) -> Dict[str, Any]:
        if not self.vault_path.exists():
            return {"secrets": {}, "config": {}}
        try:
            data = json.loads(self.vault_path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                return {"secrets": {}, "config": {}}
            return {
                "secrets": data.get("secrets", {}) if isinstance(data.get("secrets"), dict) else {},
                "config": data.get("config", {}) if isinstance(data.get("config"), dict) else {},
            }
        except (OSError, json.JSONDecodeError):
            return {"secrets": {}, "config": {}}

    def _write_raw(self, payload: Dict[str, Any]) -> None:
        tmp = self.vault_path.with_suffix(".tmp")
        encoded = json.dumps(payload, indent=2).encode("utf-8")
        fd = os.open(
            str(tmp),
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
            stat.S_IRUSR | stat.S_IWUSR,
        )
        with os.fdopen(fd, "wb") as f:
            f.write(encoded)
        os.replace(tmp, self.vault_path)

    def get_secret(self, name: str) -> str:
        """Return decrypted secret from vault or fall back to environment variable."""
        with _LOCK:
            raw = self._read_raw()
            encrypted = raw["secrets"].get(name)
            if encrypted:
                try:
                    return self._fernet.decrypt(encrypted.encode("utf-8")).decode("utf-8").strip()
                except (InvalidToken, ValueError):
                    pass
        return os.environ.get(name, "").strip()

    def get_secret_source(self, name: str) -> str:
        """Return 'vault', 'env', or 'missing' without exposing secret content."""
        with _LOCK:
            raw = self._read_raw()
            encrypted = raw["secrets"].get(name)
            if encrypted:
                try:
                    val = self._fernet.decrypt(encrypted.encode("utf-8")).decode("utf-8").strip()
                    if val:
                        return "vault"
                except (InvalidToken, ValueError):
                    pass
        if os.environ.get(name, "").strip():
            return "env"
        return "missing"

    def set_secrets(self, updates: Dict[str, Optional[str]]) -> None:
        """Encrypt and save updated secrets. Empty string clears the vault entry."""
        with _LOCK:
            raw = self._read_raw()
            secrets = raw["secrets"]
            for key, value in updates.items():
                if key not in MANAGED_SECRET_KEYS or value is None:
                    continue
                cleaned = value.strip()
                if cleaned == "":
                    secrets.pop(key, None)
                else:
                    secrets[key] = self._fernet.encrypt(cleaned.encode("utf-8")).decode("utf-8")
            raw["secrets"] = secrets
            self._write_raw(raw)

    def get_config(self) -> Dict[str, str]:
        with _LOCK:
            raw = self._read_raw()
            merged = dict(MANAGED_CONFIG_DEFAULTS)
            for k, v in raw["config"].items():
                if k in MANAGED_CONFIG_DEFAULTS and isinstance(v, str) and v.strip():
                    merged[k] = v.strip()
            return merged

    def set_config(self, updates: Dict[str, str]) -> Dict[str, str]:
        with _LOCK:
            raw = self._read_raw()
            cfg = raw["config"]
            for key, value in updates.items():
                if key in MANAGED_CONFIG_DEFAULTS and isinstance(value, str):
                    cleaned = value.strip()
                    if cleaned:
                        cfg[key] = cleaned
            raw["config"] = cfg
            self._write_raw(raw)
        return self.get_config()

    def get_public_status(self) -> Dict[str, Any]:
        """Return safe, masked status summary suitable for frontend API responses."""
        cfg = self.get_config()
        keys_status: Dict[str, Dict[str, Any]] = {}
        for k in MANAGED_SECRET_KEYS:
            val = self.get_secret(k)
            keys_status[k] = {
                "configured": bool(val),
                "source": self.get_secret_source(k),
                "masked": mask_secret(val),
            }

        video_provider = cfg["video_provider"]
        video_meta = next(
            (p for p in PROVIDER_CATALOG["video"] if p["id"] == video_provider),
            PROVIDER_CATALOG["video"][0],
        )
        llm_provider = cfg["llm_provider"]
        llm_meta = next(
            (p for p in PROVIDER_CATALOG["llm"] if p["id"] == llm_provider),
            PROVIDER_CATALOG["llm"][0],
        )
        tts_provider = cfg["tts_provider"]
        tts_meta = next(
            (p for p in PROVIDER_CATALOG["tts"] if p["id"] == tts_provider),
            PROVIDER_CATALOG["tts"][0],
        )

        # Check if ANY video key exists even if default provider is unconfigured.
        any_video_key = any(keys_status[p["required_key"]]["configured"] for p in PROVIDER_CATALOG["video"])
        active_video_ready = keys_status[video_meta["required_key"]]["configured"]
        active_llm_ready = keys_status[llm_meta["required_key"]]["configured"]
        any_llm_key = any(keys_status[p["required_key"]]["configured"] for p in PROVIDER_CATALOG["llm"])
        active_tts_ready = (
            True
            if tts_meta["required_key"] is None
            else keys_status[tts_meta["required_key"]]["configured"]
        )

        missing_for_video = []
        if not active_video_ready:
            missing_for_video.append(
                {
                    "key": video_meta["required_key"],
                    "provider": video_meta["name"],
                    "docs_url": video_meta["docs_url"],
                    "reason": f"Required for real video clip generation via {video_meta['name']}.",
                }
            )

        return {
            "keys": keys_status,
            "config": cfg,
            "catalog": PROVIDER_CATALOG,
            "readiness": {
                "video_ready": active_video_ready,
                "any_video_key": any_video_key,
                "active_video_provider": video_meta["name"],
                "active_video_required_key": video_meta["required_key"],
                "llm_ready": active_llm_ready,
                "any_llm_key": any_llm_key,
                "active_llm_provider": llm_meta["name"],
                "tts_ready": active_tts_ready,
                "active_tts_provider": tts_meta["name"],
                "missing_for_video": missing_for_video,
            },
        }


# Singleton vault used by the application (tests construct isolated instances).
vault = SecretVault()

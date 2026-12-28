"""Base contract for modular animation studio agents."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, TypeVar

from app.config import PROJECTS_DIR
from app.database import StudioDatabase
from app.providers.audio import AudioSfxProvider
from app.providers.llm import LLMProvider, MissingCredentialsError
from app.providers.tts import HindiTTSProvider
from app.providers.video import VideoGenerationProvider
from app.security import SecretVault

T = TypeVar("T")


@dataclass
class AgentContext:
    """Shared execution context passed to every agent."""

    project_id: str
    db: StudioDatabase
    vault: SecretVault
    llm: LLMProvider
    video: VideoGenerationProvider
    tts: HindiTTSProvider
    audio: AudioSfxProvider
    job_id: Optional[str] = None
    allow_template_draft: bool = True
    max_retries: int = 2
    options: Dict[str, Any] = field(default_factory=dict)

    @property
    def project_dir(self) -> Path:
        path = PROJECTS_DIR / self.project_id
        for sub in ("assets/video", "assets/video_norm", "assets/audio/voice", "assets/audio/sfx", "assets/audio/music", "subtitles", "exports"):
            (path / sub).mkdir(parents=True, exist_ok=True)
        return path

    def emit(self, agent_id: str, message: str, level: str = "info") -> None:
        if self.job_id:
            self.db.log_job_event(self.job_id, self.project_id, message, agent_id=agent_id, level=level)


def run_with_retry(
    fn: Callable[[], T],
    max_retries: int = 2,
    base_delay: float = 1.5,
    on_retry: Optional[Callable[[int, Exception], None]] = None,
) -> T:
    """Execute fn with exponential backoff; never retry missing API credentials."""
    attempt = 0
    while True:
        try:
            return fn()
        except MissingCredentialsError:
            raise
        except Exception as exc:
            if attempt >= max_retries:
                raise
            attempt += 1
            if on_retry:
                on_retry(attempt, exc)
            time.sleep(base_delay * (2 ** (attempt - 1)))


class BaseAgent(ABC):
    """Abstract base class implemented by each of the 9 studio agents."""

    agent_id: str
    display_name: str

    @abstractmethod
    def run(self, ctx: AgentContext) -> Dict[str, Any]:
        """Execute agent responsibility and return structured summary."""

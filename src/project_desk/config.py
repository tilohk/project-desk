"""Application settings, read from environment variables and an optional .env file."""

import ipaddress
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from project_desk.llm.client import require_loopback_url


class Settings(BaseSettings):
    """Runtime settings. Every variable uses the ``PROJECT_DESK_`` prefix."""

    model_config = SettingsConfigDict(
        env_prefix="PROJECT_DESK_",
        env_file=".env",
        extra="ignore",
    )

    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1024, le=65535)
    log_level: Literal["debug", "info", "warning", "error"] = "info"

    #: Folders that contain Live Sets, e.g. ``["/Users/me/Music/Projects"]`` (a JSON list in the
    #: environment). Only sets inside these folders are registered.
    roots: list[Path] = Field(default_factory=list)
    #: Where the database lives. Never inside the repository.
    data_dir: Path = Path.home() / "Library" / "Application Support" / "project-desk"
    #: Scan the roots on start and watch them for changes.
    watch: bool = True

    #: audio_monitor's inbox for recorded takes (ADR 0010). Watched when it exists.
    inbox: Path = Path.home() / "Music" / "audio_monitor" / "Inbox"
    #: A take is matched to the project saved most recently before it, within this many hours.
    recording_match_hours: float = Field(default=3.0, gt=0, le=48)

    #: The local model for AI features (ADR 0007). No feature uses it: the report and the
    #: recommendations did not beat code in their evals (ADR 0012, 0013).
    llm_model: str = "qwen3:8b"
    #: The local Ollama server. Must be a loopback address: nothing leaves this machine.
    ollama_url: str = "http://127.0.0.1:11434"

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.data_dir / 'project-desk.db'}"

    @field_validator("host")
    @classmethod
    def host_must_be_loopback(cls, value: str) -> str:
        """The platform is local-only (see docs/adr/0002-local-first-single-user.md).

        Binding to anything but a loopback address would expose unreleased project data
        to the network, so it is rejected instead of being a silent configuration risk.
        """
        if value == "localhost":
            return value
        try:
            address = ipaddress.ip_address(value)
        except ValueError as error:
            msg = f"host must be 'localhost' or a loopback IP address, got {value!r}"
            raise ValueError(msg) from error
        if not address.is_loopback:
            msg = f"host must be a loopback address, got {value!r}"
            raise ValueError(msg)
        return value

    @field_validator("ollama_url")
    @classmethod
    def ollama_must_be_local(cls, value: str) -> str:
        return require_loopback_url(value)

    @field_validator("inbox")
    @classmethod
    def inbox_must_be_absolute(cls, value: Path) -> Path:
        expanded = value.expanduser()
        if not expanded.is_absolute():
            msg = f"inbox must be an absolute path, got {str(value)!r}"
            raise ValueError(msg)
        return expanded

    @field_validator("roots")
    @classmethod
    def roots_must_be_absolute(cls, value: list[Path]) -> list[Path]:
        expanded = [root.expanduser() for root in value]
        for root in expanded:
            if not root.is_absolute():
                msg = f"root folders must be absolute paths, got {str(root)!r}"
                raise ValueError(msg)
        return expanded

"""Application settings, read from environment variables and an optional .env file."""

import ipaddress
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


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

    #: LLM change summaries (ADR 0006). Off until explicitly enabled.
    llm_enabled: bool = False
    llm_model: str = "claude-opus-5-5"
    llm_effort: Literal["low", "medium", "high"] = "low"
    #: Spend limit per local day in USD; templates are used once it is reached.
    llm_daily_budget_usd: float = Field(default=1.0, ge=0)
    #: Optional. Without it the SDK uses ANTHROPIC_API_KEY or an ``ant auth login`` profile.
    anthropic_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("PROJECT_DESK_ANTHROPIC_API_KEY", "ANTHROPIC_API_KEY"),
    )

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

    @field_validator("roots")
    @classmethod
    def roots_must_be_absolute(cls, value: list[Path]) -> list[Path]:
        expanded = [root.expanduser() for root in value]
        for root in expanded:
            if not root.is_absolute():
                msg = f"root folders must be absolute paths, got {str(root)!r}"
                raise ValueError(msg)
        return expanded

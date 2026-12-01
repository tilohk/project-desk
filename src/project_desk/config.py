"""Application settings, read from environment variables and an optional .env file."""

import ipaddress
from typing import Literal

from pydantic import Field, field_validator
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

    @field_validator("host")
    @classmethod
    def host_must_be_loopback(cls, value: str) -> str:
        """The platform is local-only (see docs/adr/0002-local-first.md).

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

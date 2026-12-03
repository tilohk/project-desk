"""The sidecar JSON that audio_monitor writes next to each recorded take (contract v1, ADR 0010).

The inbox is untrusted: any local process can write files there. The sidecar is read with a
size limit and validated strictly. Unknown fields, unknown schema versions, paths in the file
name and non-finite numbers are rejected. The JSON Schema in ``schemas/`` is generated from this
model; ``tests/test_takes.py`` fails when the two differ.
"""

import json
import math
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

SCHEMA_VERSION = 1
#: Sidecars are small (at most a few hundred clip events); anything larger is rejected unread.
MAX_SIDECAR_BYTES = 64 * 1024
#: audio_monitor stops a take after 30 minutes; a little slack for rounding.
MAX_DURATION_S = 30 * 60 + 1
MAX_CLIP_EVENTS = 256
#: ``take-2026-12-01T143210Z.wav``, optionally ``-2`` when two takes start in the same second.
AUDIO_FILE_PATTERN = r"^take-\d{4}-\d{2}-\d{2}T\d{6}Z(-\d{1,3})?\.wav$"
#: How far ``duration_s`` may differ from ``frames / sample_rate``.
DURATION_TOLERANCE_S = 0.01


class SidecarError(ValueError):
    """The sidecar is missing, too large, not JSON, or breaks the contract."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, allow_inf_nan=False)


class ClipEvent(_Strict):
    """A run of samples at or above 0 dBFS, as measured live while recording."""

    t_s: float = Field(ge=0, description="Start of the clip run, seconds from the take start")
    peak_db: float = Field(ge=0, le=60, description="Highest sample in the run, dBFS")


class LiveMetrics(_Strict):
    """Numbers audio_monitor measured while recording. Display only: the platform's own analysis
    produces the official values (PLAN §6.5)."""

    integrated_lufs: float | None = Field(
        ge=-200, le=30, description="Gated integrated loudness of the take; null when silent"
    )
    max_sample_peak_db: float | None = Field(
        ge=-400, le=60, description="Highest absolute sample, dBFS; null when silent"
    )
    clip_events: Annotated[list[ClipEvent], Field(max_length=MAX_CLIP_EVENTS)]


class TakeSidecar(_Strict):
    """Contract v1 for ``take-*.json``."""

    schema_version: Literal[1]
    take_id: UUID
    source: Literal["ableton", "system"]
    started_at: AwareDatetime
    duration_s: float = Field(ge=0, le=MAX_DURATION_S)
    sample_rate: int = Field(ge=8_000, le=384_000)
    channels: Literal[2]
    format: Literal["wav-f32"]
    audio_file: str = Field(pattern=AUDIO_FILE_PATTERN, max_length=64)
    frames: int = Field(ge=0, description="Frames in the WAV data chunk")
    dropped_frames: int = Field(
        ge=0, description="Frames lost because the writer fell behind; the take has gaps if > 0"
    )
    live_metrics: LiveMetrics
    app_version: str = Field(pattern=r"^[0-9A-Za-z.+-]{1,32}$")

    @field_validator("started_at")
    @classmethod
    def started_at_is_utc(cls, value: datetime) -> datetime:
        return value.astimezone(UTC)

    @model_validator(mode="after")
    def numbers_agree(self) -> "TakeSidecar":
        expected = self.frames / self.sample_rate
        if not math.isclose(self.duration_s, expected, abs_tol=DURATION_TOLERANCE_S):
            msg = (
                f"duration_s {self.duration_s} does not match frames / sample_rate ({expected:.3f})"
            )
            raise ValueError(msg)
        late = [e.t_s for e in self.live_metrics.clip_events if e.t_s > self.duration_s]
        if late:
            msg = f"clip event at {late[0]} s is after the end of the take"
            raise ValueError(msg)
        return self


def parse_sidecar(data: bytes) -> TakeSidecar:
    """Validate sidecar bytes. Raises ``SidecarError`` with a short reason on any problem."""
    if len(data) > MAX_SIDECAR_BYTES:
        msg = f"sidecar is larger than {MAX_SIDECAR_BYTES} bytes"
        raise SidecarError(msg)
    try:
        raw = json.loads(data)
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        msg = "sidecar is not valid JSON"
        raise SidecarError(msg) from error
    if not isinstance(raw, dict):
        msg = "sidecar must be a JSON object"
        raise SidecarError(msg)
    version = raw.get("schema_version")
    if version != SCHEMA_VERSION:
        msg = f"unsupported schema_version {version!r} (this platform reads {SCHEMA_VERSION})"
        raise SidecarError(msg)
    try:
        return TakeSidecar.model_validate_json(data)
    except ValidationError as error:
        first = error.errors()[0]
        where = ".".join(str(part) for part in first["loc"]) or "sidecar"
        msg = f"{where}: {first['msg']}"
        raise SidecarError(msg) from error


def sidecar_json_schema() -> dict[str, object]:
    """The published JSON Schema for contract v1 (``schemas/take-sidecar.v1.json``)."""
    schema = TakeSidecar.model_json_schema()
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": "https://github.com/tilohk/project-desk/schemas/take-sidecar.v1.json",
        "title": "audio_monitor take sidecar, contract v1",
        **{key: value for key, value in schema.items() if key != "title"},
    }


if __name__ == "__main__":  # pragma: no cover - regenerates the committed schema file
    print(json.dumps(sidecar_json_schema(), indent=2))

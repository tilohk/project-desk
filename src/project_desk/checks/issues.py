"""The Issue model, shared by project checks (phase 3) and audio analysis (phase 5)."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, computed_field


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


SEVERITY_ORDER = {Severity.ERROR: 0, Severity.WARNING: 1, Severity.INFO: 2}


class TimeRange(BaseModel):
    """Where in a recording an issue happens, in seconds from the start of the take."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    start_s: float
    end_s: float


class Issue(BaseModel):
    """One finding. Messages are written in code from measured or parsed values."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    rule: str
    severity: Severity
    message: str
    #: What the issue is about, as shown ("'Kick'", "main", a sample file name).
    target: str | None = None
    #: Stable identity of the target across saves: a track id, a sample path, "main".
    target_id: str | None = None
    #: The measured value and the threshold it crossed, when there are numbers.
    value: float | None = None
    threshold: float | None = None
    unit: str | None = None
    #: Audio issues only: where in the take (empty when the issue is about the whole take).
    time_ranges: tuple[TimeRange, ...] = ()

    @computed_field  # type: ignore[prop-decorator]
    @property
    def fingerprint(self) -> str:
        """Identifies "the same issue" in later versions, for suppression rules (phase 6)."""
        return f"{self.rule}:{self.target_id or ''}"

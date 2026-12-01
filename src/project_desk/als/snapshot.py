"""Normalized, versioned snapshot of a Live Set.

Snapshots are what the platform stores per version (see docs/adr/0005). They contain only the
data later phases need, never the raw XML. Bump ``SNAPSHOT_SCHEMA_VERSION`` on any breaking
change to these models and add a migration for stored snapshots.
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

SNAPSHOT_SCHEMA_VERSION = 1


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TrackKind(StrEnum):
    MIDI = "midi"
    AUDIO = "audio"
    GROUP = "group"
    RETURN = "return"


class DeviceKind(StrEnum):
    NATIVE = "native"
    PLUGIN = "plugin"
    MAX_FOR_LIVE = "max_for_live"
    RACK = "rack"


class Device(_Model):
    kind: DeviceKind
    #: Native devices: Ableton's internal type (e.g. ``Eq8``). Plugins: the plugin name.
    #: Max for Live: the ``.amxd`` file name without extension.
    name: str
    #: Plugin format (``vst3``, ``vst``, ``au``) for plugins, otherwise ``None``.
    plugin_format: str | None = None
    enabled: bool | None = None
    #: Devices inside a rack's chains, in order.
    children: tuple["Device", ...] = ()


class Clip(_Model):
    name: str
    #: Position in the arrangement, in beats.
    start_beats: float
    end_beats: float


class Track(_Model):
    #: Ableton's track id, stable across saves of the same set.
    id: str
    kind: TrackKind
    name: str
    #: Id of the containing group track, or ``None`` at the top level.
    group_id: str | None = None
    enabled: bool = True
    #: Fader level in dB; ``None`` means silent (fader fully down) or unknown.
    volume_db: float | None = None
    frozen: bool = False
    devices: tuple[Device, ...] = ()
    arrangement_clips: tuple[Clip, ...] = ()
    session_clip_count: int = 0


class MainTrack(_Model):
    volume_db: float | None = None
    devices: tuple[Device, ...] = ()


class TimeSignature(_Model):
    numerator: int = Field(ge=1, le=99)
    denominator: int = Field(ge=1, le=128)


class Sample(_Model):
    path: str
    relative_path: str | None = None
    original_size_bytes: int | None = None


class Locator(_Model):
    name: str
    time_beats: float


class LiveSetSnapshot(_Model):
    schema_version: int = SNAPSHOT_SCHEMA_VERSION
    #: The application that saved the set, e.g. ``Ableton Live 12.4.6``.
    creator: str | None = None
    tempo_bpm: float | None = None
    time_signature: TimeSignature | None = None
    #: Scale root as a pitch class (0 = C … 11 = B).
    scale_root: int | None = Field(default=None, ge=0, le=11)
    #: Newer sets store the scale as an index (mapped to a name in the UI) ...
    scale_index: int | None = None
    #: ... older sets store its name, e.g. ``Minor``.
    scale_name: str | None = None
    in_key: bool | None = None
    tracks: tuple[Track, ...] = ()
    main: MainTrack = MainTrack()
    samples: tuple[Sample, ...] = ()
    locators: tuple[Locator, ...] = ()
    #: Non-fatal problems found while parsing, e.g. a track with an unexpected structure.
    warnings: tuple[str, ...] = ()

    @property
    def arrangement_end_beats(self) -> float:
        """End of the last arrangement clip, in beats (0 if the arrangement is empty)."""
        ends = [clip.end_beats for track in self.tracks for clip in track.arrangement_clips]
        return max(ends, default=0.0)

    @property
    def arrangement_length_seconds(self) -> float | None:
        """Arrangement length in seconds at the set's tempo (``None`` without a tempo)."""
        if not self.tempo_bpm:
            return None
        return self.arrangement_end_beats * 60.0 / self.tempo_bpm

    def track_counts(self) -> dict[TrackKind, int]:
        counts = dict.fromkeys(TrackKind, 0)
        for track in self.tracks:
            counts[track.kind] += 1
        return counts

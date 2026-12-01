"""Reading Ableton Live Set (``.als``) files safely into normalized snapshots."""

from project_desk.als.parser import (
    MAX_COMPRESSED_BYTES,
    MAX_DECOMPRESSED_BYTES,
    AlsParseError,
    ParsedSet,
    parse_als_bytes,
    parse_als_file,
)
from project_desk.als.snapshot import (
    SNAPSHOT_SCHEMA_VERSION,
    Clip,
    Device,
    DeviceKind,
    LiveSetSnapshot,
    Locator,
    MainTrack,
    Sample,
    TimeSignature,
    Track,
    TrackKind,
)

__all__ = [
    "MAX_COMPRESSED_BYTES",
    "MAX_DECOMPRESSED_BYTES",
    "SNAPSHOT_SCHEMA_VERSION",
    "AlsParseError",
    "Clip",
    "Device",
    "DeviceKind",
    "LiveSetSnapshot",
    "Locator",
    "MainTrack",
    "ParsedSet",
    "Sample",
    "TimeSignature",
    "Track",
    "TrackKind",
    "parse_als_bytes",
    "parse_als_file",
]

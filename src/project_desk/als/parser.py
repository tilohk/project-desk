"""Safe parser for Ableton Live Set files.

``.als`` files are untrusted input (docs/threat-model.md, T2). This module:

* limits the compressed and the decompressed size, checked while decompressing,
* parses XML with ``defusedxml`` (no DTDs, entities or external references),
* cleans and shortens every free-text value,
* turns unexpected structure into warnings instead of failing the whole set.

The XML paths used here are documented in docs/adr/0005-sets-parsing-and-versions.md.
"""

import gzip
import hashlib
import io
import math
import unicodedata
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from project_desk.als.snapshot import (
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

MAX_COMPRESSED_BYTES = 64 * 1024 * 1024
MAX_DECOMPRESSED_BYTES = 256 * 1024 * 1024
MAX_TEXT_LENGTH = 256
#: Racks can contain racks. Real sets rarely go deeper than 3; this bounds recursion.
MAX_RACK_DEPTH = 8
_READ_CHUNK = 1024 * 1024

_TRACK_KINDS = {
    "MidiTrack": TrackKind.MIDI,
    "AudioTrack": TrackKind.AUDIO,
    "GroupTrack": TrackKind.GROUP,
    "ReturnTrack": TrackKind.RETURN,
}
_RACKS = {
    "AudioEffectGroupDevice",
    "InstrumentGroupDevice",
    "DrumGroupDevice",
    "MidiEffectGroupDevice",
}
_MAX_FOR_LIVE = {"MxDeviceAudioEffect", "MxDeviceInstrument", "MxDeviceMidiEffect"}
_PLUGIN_INFOS = {"Vst3PluginInfo": "vst3", "VstPluginInfo": "vst", "AuPluginInfo": "au"}
_CLIP_TAGS = ("AudioClip", "MidiClip")


class AlsParseError(Exception):
    """The file cannot be read as a Live Set at all (as opposed to a parse warning)."""


@dataclass(frozen=True)
class ParsedSet:
    snapshot: LiveSetSnapshot
    #: SHA-256 of the file as stored on disk (compressed), used to identify versions.
    content_hash: str
    file_size_bytes: int


def parse_als_file(path: Path) -> ParsedSet:
    """Read and parse a ``.als`` file from disk."""
    try:
        size = path.stat().st_size
        if size > MAX_COMPRESSED_BYTES:
            msg = f"file is {size} bytes, limit is {MAX_COMPRESSED_BYTES}"
            raise AlsParseError(msg)
        data = path.read_bytes()
    except OSError as error:
        msg = f"cannot read file: {error.strerror or error}"
        raise AlsParseError(msg) from error
    return ParsedSet(
        snapshot=parse_als_bytes(data),
        content_hash=hashlib.sha256(data).hexdigest(),
        file_size_bytes=len(data),
    )


def parse_als_bytes(data: bytes) -> LiveSetSnapshot:
    """Parse the compressed content of a ``.als`` file."""
    if len(data) > MAX_COMPRESSED_BYTES:
        msg = f"file is {len(data)} bytes, limit is {MAX_COMPRESSED_BYTES}"
        raise AlsParseError(msg)
    xml = _decompress(data)
    try:
        root = fromstring(xml, forbid_dtd=True)
    except (ParseError, DefusedXmlException, LookupError, UnicodeError) as error:
        # LookupError: the XML declaration names an unknown encoding (found by fuzzing).
        msg = f"invalid XML: {error}"
        raise AlsParseError(msg) from error
    if root.tag != "Ableton":
        msg = f"root element is {_clean(root.tag)!r}, expected 'Ableton'"
        raise AlsParseError(msg)
    live_set = root.find("LiveSet")
    if live_set is None:
        msg = "no LiveSet element"
        raise AlsParseError(msg)
    return _SetReader(root, live_set).read()


def _decompress(data: bytes) -> bytes:
    """Decompress gzip data, stopping as soon as the output exceeds the limit (zip bombs)."""
    output = bytearray()
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data)) as stream:
            while chunk := stream.read(_READ_CHUNK):
                output += chunk
                if len(output) > MAX_DECOMPRESSED_BYTES:
                    msg = f"decompressed content exceeds {MAX_DECOMPRESSED_BYTES} bytes"
                    raise AlsParseError(msg)
    except (OSError, EOFError, zlib.error) as error:
        msg = f"not a valid gzip file: {error}"
        raise AlsParseError(msg) from error
    return bytes(output)


def _clean(text: str | None) -> str:
    """Remove control characters and limit length. Used for every free-text value."""
    if not text:
        return ""
    cleaned = "".join(ch for ch in text if unicodedata.category(ch) != "Cc").strip()
    return cleaned[:MAX_TEXT_LENGTH]


def _gain_to_db(gain: float) -> float | None:
    if gain <= 0 or not math.isfinite(gain):
        return None
    return round(20 * math.log10(gain), 2)


def _decode_time_signature(encoded: int) -> TimeSignature | None:
    """Ableton stores ``(numerator - 1) + 99 * log2(denominator)``; 201 means 4/4."""
    exponent, numerator_minus_one = divmod(encoded, 99)
    if encoded < 0 or exponent > 7:
        return None
    return TimeSignature(numerator=numerator_minus_one + 1, denominator=2**exponent)


@dataclass
class _SetReader:
    root: Element
    live_set: Element
    warnings: list[str] = field(default_factory=list)

    def read(self) -> LiveSetSnapshot:
        main_element = self.live_set.find("MainTrack")
        if main_element is None:
            main_element = self.live_set.find("MasterTrack")  # Live 11 and older
        if main_element is None:
            self.warnings.append("no main track found")

        tracks = self._tracks()
        scale_root, scale_index, scale_name = self._scale()
        return LiveSetSnapshot(
            creator=_clean(self.root.get("Creator")) or None,
            tempo_bpm=self._tempo(main_element),
            time_signature=self._time_signature(main_element),
            scale_root=scale_root,
            scale_index=scale_index,
            scale_name=scale_name,
            in_key=self._bool(self.live_set, "InKey"),
            tracks=tracks,
            main=self._main(main_element),
            samples=self._samples(),
            locators=self._locators(),
            warnings=tuple(self.warnings),
        )

    # Value helpers. Ableton stores most values as <Tag Value="..."/>.

    def _value(self, parent: Element | None, path: str) -> str | None:
        if parent is None:
            return None
        element = parent.find(path)
        return None if element is None else element.get("Value")

    def _float(self, parent: Element | None, path: str) -> float | None:
        raw = self._value(parent, path)
        if raw is None:
            return None
        try:
            value = float(raw)
        except ValueError:
            self.warnings.append(f"{path}: not a number")
            return None
        return value if math.isfinite(value) else None

    def _int(
        self,
        parent: Element | None,
        path: str,
        *,
        minimum: int | None = None,
        maximum: int | None = None,
    ) -> int | None:
        raw = self._value(parent, path)
        if raw is None:
            return None
        try:
            value = int(raw)
        except ValueError:
            self.warnings.append(f"{path}: not an integer")
            return None
        if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
            self.warnings.append(f"{path}: value out of range")
            return None
        return value

    def _bool(self, parent: Element | None, path: str) -> bool | None:
        raw = self._value(parent, path)
        return None if raw is None else raw == "true"

    # Set-level values

    def _tempo(self, main: Element | None) -> float | None:
        tempo = self._float(main, "DeviceChain/Mixer/Tempo/Manual")
        if tempo is not None and not 1 <= tempo <= 1000:
            self.warnings.append("tempo out of range")
            return None
        return tempo

    def _scale(self) -> tuple[int | None, int | None, str | None]:
        """Return (root, index, name). Newer sets use ``Root`` and a numeric ``Name``;
        older sets use ``RootNote`` and the scale's name as text."""
        info = self.live_set.find("ScaleInformation")
        if info is None:
            return None, None, None
        root_path = "RootNote" if info.find("RootNote") is not None else "Root"
        root = self._int(info, root_path, minimum=0, maximum=11)
        name = _clean(self._value(info, "Name"))
        if not name:
            return root, None, None
        if name.isascii() and name.isdecimal():
            return root, int(name), None
        return root, None, name

    def _time_signature(self, main: Element | None) -> TimeSignature | None:
        encoded = self._int(main, "DeviceChain/Mixer/TimeSignature/Manual")
        if encoded is None:
            return None
        signature = _decode_time_signature(encoded)
        if signature is None:
            self.warnings.append("time signature could not be decoded")
        return signature

    def _main(self, main: Element | None) -> MainTrack:
        if main is None:
            return MainTrack()
        gain = self._float(main, "DeviceChain/Mixer/Volume/Manual")
        return MainTrack(
            volume_db=None if gain is None else _gain_to_db(gain),
            devices=self._devices(main.find("DeviceChain/DeviceChain/Devices"), depth=0),
        )

    def _tracks(self) -> tuple[Track, ...]:
        container = self.live_set.find("Tracks")
        if container is None:
            self.warnings.append("no Tracks element")
            return ()
        tracks: list[Track] = []
        for element in container:
            kind = _TRACK_KINDS.get(element.tag)
            if kind is None:
                self.warnings.append(f"unknown track type {_clean(element.tag)!r}")
                continue
            tracks.append(self._track(element, kind))
        return tuple(tracks)

    def _track(self, element: Element, kind: TrackKind) -> Track:
        track_id = _clean(element.get("Id")) or "?"
        name = _clean(self._value(element, "Name/EffectiveName")) or _clean(
            self._value(element, "Name/UserName")
        )
        group = self._value(element, "TrackGroupId")
        chain = element.find("DeviceChain")
        if chain is None:
            self.warnings.append(f"track {track_id}: no device chain")
        gain = self._float(chain, "Mixer/Volume/Manual")
        return Track(
            id=track_id,
            kind=kind,
            name=name,
            group_id=None if group in (None, "-1") else _clean(group),
            enabled=self._bool(chain, "Mixer/Speaker/Manual") is not False,
            volume_db=None if gain is None else _gain_to_db(gain),
            frozen=self._bool(element, "Freeze") is True,
            devices=self._devices(
                None if chain is None else chain.find("DeviceChain/Devices"), depth=0
            ),
            arrangement_clips=self._arrangement_clips(chain),
            session_clip_count=self._session_clip_count(chain),
        )

    def _devices(self, container: Element | None, depth: int) -> tuple[Device, ...]:
        if container is None:
            return ()
        if depth > MAX_RACK_DEPTH:
            self.warnings.append("racks nested too deeply; inner devices skipped")
            return ()
        return tuple(self._device(element, depth) for element in container)

    def _device(self, element: Element, depth: int) -> Device:
        tag = element.tag
        enabled = self._bool(element, "On/Manual")
        if tag == "PluginDevice" or tag == "AuPluginDevice":
            return self._plugin(element, enabled)
        if tag in _MAX_FOR_LIVE:
            patch = self._value(element, "PatchSlot/Value/MxPatchRef/FileRef/RelativePath")
            name = Path(patch).stem if patch else ""
            return Device(
                kind=DeviceKind.MAX_FOR_LIVE,
                name=_clean(name) or _clean(tag),
                enabled=enabled,
            )
        if tag in _RACKS:
            children: list[Device] = []
            for branch in element.iterfind("Branches/*"):
                for devices in branch.iterfind("DeviceChain/*/Devices"):
                    children.extend(self._devices(devices, depth + 1))
            return Device(
                kind=DeviceKind.RACK,
                name=_clean(tag),
                enabled=enabled,
                children=tuple(children),
            )
        return Device(kind=DeviceKind.NATIVE, name=_clean(tag), enabled=enabled)

    def _plugin(self, element: Element, enabled: bool | None) -> Device:
        for info in element.iterfind("PluginDesc/*"):
            plugin_format = _PLUGIN_INFOS.get(info.tag)
            if plugin_format is None:
                continue
            name = self._value(info, "Name") or self._value(info, "PlugName")
            return Device(
                kind=DeviceKind.PLUGIN,
                name=_clean(name) or "unknown plugin",
                plugin_format=plugin_format,
                enabled=enabled,
            )
        self.warnings.append("plugin without a known plugin description")
        return Device(kind=DeviceKind.PLUGIN, name="unknown plugin", enabled=enabled)

    def _arrangement_clips(self, chain: Element | None) -> tuple[Clip, ...]:
        if chain is None:
            return ()
        clips: list[Clip] = []
        for events in chain.iterfind("MainSequencer/*/ArrangerAutomation/Events"):
            for element in events:
                if element.tag not in _CLIP_TAGS:
                    continue
                start = self._float(element, "CurrentStart")
                end = self._float(element, "CurrentEnd")
                if start is None or end is None or end < start:
                    self.warnings.append("arrangement clip without a valid position")
                    continue
                clips.append(
                    Clip(
                        name=_clean(self._value(element, "Name")),
                        start_beats=start,
                        end_beats=end,
                    )
                )
        return tuple(sorted(clips, key=lambda clip: clip.start_beats))

    def _session_clip_count(self, chain: Element | None) -> int:
        if chain is None:
            return 0
        return sum(
            1
            for value in chain.iterfind("MainSequencer/ClipSlotList/ClipSlot/ClipSlot/Value")
            if len(value) > 0
        )

    def _samples(self) -> tuple[Sample, ...]:
        samples: dict[str, Sample] = {}
        for file_ref in self.live_set.iterfind(".//SampleRef/FileRef"):
            path = _clean_path(self._value(file_ref, "Path"))
            relative = _clean_path(self._value(file_ref, "RelativePath"))
            key = path or relative
            if not key or key in samples:
                continue
            size = self._int(file_ref, "OriginalFileSize", minimum=0)
            samples[key] = Sample(
                path=path or relative,
                relative_path=relative or None,
                original_size_bytes=size,
            )
        return tuple(sorted(samples.values(), key=lambda sample: sample.path))

    def _locators(self) -> tuple[Locator, ...]:
        locators: list[Locator] = []
        for element in self.live_set.iterfind("Locators/Locators/Locator"):
            time = self._float(element, "Time")
            if time is None:
                self.warnings.append("locator without a time")
                continue
            locators.append(Locator(name=_clean(self._value(element, "Name")), time_beats=time))
        return tuple(sorted(locators, key=lambda locator: locator.time_beats))


def _clean_path(text: str | None) -> str:
    """Like ``_clean`` but with room for long file paths."""
    if not text:
        return ""
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cc").strip()[:1024]

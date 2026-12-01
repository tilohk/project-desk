"""Builds small synthetic Live Sets for tests.

Real sets are private and git-ignored, so tests use XML with the same structure as Live 12
(see docs/adr/0005). Only the elements the parser reads are included.
"""

import gzip
from xml.sax.saxutils import quoteattr


def value(tag: str, val: object) -> str:
    return f"<{tag} Value={quoteattr(str(val))} />"


def mixer(*, volume: float = 1.0, on: bool = True, extra: str = "") -> str:
    return (
        "<Mixer>"
        f"<Volume>{value('Manual', volume)}</Volume>"
        f"<Speaker>{value('Manual', str(on).lower())}</Speaker>"
        f"{extra}"
        "</Mixer>"
    )


def native(tag: str, *, on: bool = True) -> str:
    return f"<{tag}><On>{value('Manual', str(on).lower())}</On></{tag}>"


def plugin(name: str, info: str = "Vst3PluginInfo", *, name_tag: str = "Name") -> str:
    return (
        "<PluginDevice>"
        f"<On>{value('Manual', 'true')}</On>"
        f"<PluginDesc><{info}>{value(name_tag, name)}</{info}></PluginDesc>"
        "</PluginDevice>"
    )


def max_for_live(amxd_path: str, tag: str = "MxDeviceAudioEffect") -> str:
    return (
        f"<{tag}><On>{value('Manual', 'true')}</On>"
        "<PatchSlot><Value><MxPatchRef><FileRef>"
        f"{value('RelativePath', amxd_path)}"
        "</FileRef></MxPatchRef></Value></PatchSlot>"
        f"</{tag}>"
    )


def rack(*chains: list[str], tag: str = "AudioEffectGroupDevice") -> str:
    branches = "".join(
        "<AudioEffectBranch><DeviceChain><AudioToAudioDeviceChain><Devices>"
        + "".join(devices)
        + "</Devices></AudioToAudioDeviceChain></DeviceChain></AudioEffectBranch>"
        for devices in chains
    )
    return f"<{tag}><On>{value('Manual', 'true')}</On><Branches>{branches}</Branches></{tag}>"


def clip(name: str, start: float, end: float, tag: str = "MidiClip") -> str:
    return (
        f"<{tag}>{value('CurrentStart', start)}{value('CurrentEnd', end)}"
        f"{value('Name', name)}</{tag}>"
    )


def sample(path: str, relative: str = "", size: int = 1000) -> str:
    return (
        "<SampleRef><FileRef>"
        f"{value('RelativePath', relative)}{value('Path', path)}"
        f"{value('OriginalFileSize', size)}"
        "</FileRef></SampleRef>"
    )


def track(
    kind: str = "MidiTrack",
    *,
    track_id: str = "1",
    name: str = "Track",
    group: str = "-1",
    volume: float = 1.0,
    on: bool = True,
    frozen: bool = False,
    devices: str = "",
    arrangement: str = "",
    session_clips: int = 0,
    empty_slots: int = 0,
    extra: str = "",
) -> str:
    sequencer_part = "Sample" if kind == "AudioTrack" else "ClipTimeable"
    slots = "".join(
        f"<ClipSlot><ClipSlot><Value>{clip('s', 0, 4)}</Value></ClipSlot></ClipSlot>"
        for _ in range(session_clips)
    ) + "".join("<ClipSlot><ClipSlot><Value /></ClipSlot></ClipSlot>" for _ in range(empty_slots))
    return (
        f"<{kind} Id={quoteattr(track_id)}>"
        f"<Name>{value('EffectiveName', name)}{value('UserName', name)}</Name>"
        f"{value('TrackGroupId', group)}"
        f"{value('Freeze', str(frozen).lower())}"
        "<DeviceChain>"
        f"{mixer(volume=volume, on=on)}"
        "<MainSequencer>"
        f"<ClipSlotList>{slots}</ClipSlotList>"
        f"<{sequencer_part}><ArrangerAutomation><Events>{arrangement}</Events>"
        f"</ArrangerAutomation></{sequencer_part}>"
        "</MainSequencer>"
        f"<DeviceChain><Devices>{devices}</Devices></DeviceChain>"
        "</DeviceChain>"
        f"{extra}"
        f"</{kind}>"
    )


def main_track(
    *,
    tempo: float | str = 120,
    time_signature: int | str = 201,
    volume: float = 1.0,
    devices: str = "",
    tag: str = "MainTrack",
) -> str:
    tempo_xml = f"<Tempo>{value('Manual', tempo)}</Tempo>"
    signature_xml = f"<TimeSignature>{value('Manual', time_signature)}</TimeSignature>"
    return (
        f"<{tag}><DeviceChain>"
        f"{mixer(volume=volume, extra=tempo_xml + signature_xml)}"
        f"<DeviceChain><Devices>{devices}</Devices></DeviceChain>"
        f"</DeviceChain></{tag}>"
    )


def scale_new(root: int = 4, index: int = 2) -> str:
    return f"<ScaleInformation>{value('Root', root)}{value('Name', index)}</ScaleInformation>"


def scale_old(root: int = 9, name: str = "Minor") -> str:
    return f"<ScaleInformation>{value('RootNote', root)}{value('Name', name)}</ScaleInformation>"


def locator(name: str, time: float) -> str:
    return f"<Locator>{value('Time', time)}{value('Name', name)}</Locator>"


def live_set(
    tracks: str = "",
    *,
    main: str | None = None,
    scale: str = "",
    in_key: bool | None = None,
    locators: str = "",
    extra: str = "",
    creator: str = "Ableton Live 12.4.6",
    with_tracks_element: bool = True,
) -> str:
    main_xml = main_track() if main is None else main
    tracks_xml = f"<Tracks>{tracks}</Tracks>" if with_tracks_element else ""
    in_key_xml = "" if in_key is None else value("InKey", str(in_key).lower())
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        f'<Ableton MajorVersion="5" Creator={quoteattr(creator)}><LiveSet>'
        f"{tracks_xml}{main_xml}{scale}{in_key_xml}"
        f"<Locators><Locators>{locators}</Locators></Locators>"
        f"{extra}"
        "</LiveSet></Ableton>"
    )


def compress(xml: str) -> bytes:
    return gzip.compress(xml.encode())

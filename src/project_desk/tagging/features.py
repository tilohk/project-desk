"""What a set looks like to the tag suggester: a bag of features from its latest save.

Features are plain strings with a weight: the tempo range, each track's role, kind and devices,
the words in track and project names, and the sample folders. Names are untrusted (ADR 0007);
here they are only split into lower-case words and compared with other projects' words in code.
Nothing is sent anywhere and no name is shown as a feature.
"""

import re
from collections import defaultdict
from pathlib import PurePath, PureWindowsPath

from project_desk.als import Device, LiveSetSnapshot, TrackKind
from project_desk.als.device_names import display_name
from project_desk.recommend.facts import track_role

#: Words of three letters or more; shorter ones ("fx", "01") say little.
WORD = re.compile(r"[a-z]{3,}")
#: Tempo ranges are this wide; the neighbouring ranges count half, so 119 and 121 BPM match.
TEMPO_STEP = 10
#: Sample folders are described by their last few parent folders (a pack, a recording folder).
SAMPLE_FOLDER_DEPTH = 3
#: Limits on untrusted text, so a huge set cannot make the comparison slow.
MAX_NAME_LENGTH = 256
MAX_TRACKS = 256
MAX_SAMPLES = 1024

Features = dict[str, float]


def words(text: str) -> list[str]:
    return WORD.findall(text[:MAX_NAME_LENGTH].lower())


def _flat(devices: tuple[Device, ...]) -> list[Device]:
    out: list[Device] = []
    for device in devices:
        out.append(device)
        out += _flat(device.children)
    return out


def _sample_folders(path: str) -> list[str]:
    pure = PureWindowsPath(path) if "\\" in path else PurePath(path)
    return list(pure.parts[:-1][-SAMPLE_FOLDER_DEPTH:])


def set_features(snapshot: LiveSetSnapshot, project_name: str) -> Features:
    """Counts of each feature in a set. Group and return tracks are left out."""
    counts: defaultdict[str, float] = defaultdict(float)
    if snapshot.tempo_bpm is not None:
        low = int(snapshot.tempo_bpm // TEMPO_STEP) * TEMPO_STEP
        counts[f"tempo:{low}"] += 1
        counts[f"tempo:{low - TEMPO_STEP}"] += 0.5
        counts[f"tempo:{low + TEMPO_STEP}"] += 0.5
    for track in snapshot.tracks[:MAX_TRACKS]:
        if track.kind in (TrackKind.GROUP, TrackKind.RETURN):
            continue
        counts[f"role:{track_role(track)}"] += 1
        counts[f"kind:{track.kind.value}"] += 1
        for device in _flat(track.devices):
            counts[f"device:{display_name(device.name).lower()[:MAX_NAME_LENGTH]}"] += 1
        for word in words(track.name):
            counts[f"track word:{word}"] += 1
    for word in words(project_name):
        counts[f"name word:{word}"] += 1
    for sample in snapshot.samples[:MAX_SAMPLES]:
        for folder in _sample_folders(sample.relative_path or sample.path):
            for word in words(folder):
                counts[f"sample folder:{word}"] += 1
    return dict(counts)

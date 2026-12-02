"""Display names for Ableton's internal device types (e.g. ``Eq8`` -> ``EQ Eight``).

Snapshots keep the internal names (stable across Live versions); names are mapped where they
are shown. The mapping is shared with the web UI through ``device_names.json``. Unknown names
(plugins, Max for Live devices, new Ableton devices) are shown as they are.
"""

import json
from functools import cache
from pathlib import Path

_MAPPING_FILE = Path(__file__).with_name("device_names.json")


@cache
def _mapping() -> dict[str, str]:
    data: dict[str, str] = json.loads(_MAPPING_FILE.read_text(encoding="utf-8"))
    return data


def display_name(internal: str) -> str:
    return _mapping().get(internal, internal)

"""Property-based tests: whatever the input, the parser either returns a snapshot or raises
``AlsParseError``. Any other exception would mean a crash on a malicious or broken file."""

import gzip

from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from project_desk.als import AlsParseError, LiveSetSnapshot, parse_als_bytes
from tests import als_builder as b

FUZZ_SETTINGS = settings(
    max_examples=300, deadline=None, suppress_health_check=[HealthCheck.too_slow]
)

VALID_SET = b.live_set(
    b.track(
        name="Lead",
        devices=b.native("Eq8") + b.plugin("Pigments") + b.rack([b.native("Limiter")]),
        arrangement=b.clip("A", 0, 16),
        session_clips=1,
    )
    + b.track("AudioTrack", name="Vox", arrangement=b.clip("B", 8, 24, "AudioClip")),
    scale=b.scale_new(),
    locators=b.locator("Drop", 32),
)


def parses_or_rejects(data: bytes) -> None:
    try:
        result = parse_als_bytes(data)
    except AlsParseError:
        return
    assert isinstance(result, LiveSetSnapshot)


@FUZZ_SETTINGS
@given(st.binary(max_size=2048))
def test_random_bytes(data: bytes) -> None:
    parses_or_rejects(data)


@FUZZ_SETTINGS
@given(st.binary(max_size=2048))
def test_random_gzip_content(data: bytes) -> None:
    parses_or_rejects(gzip.compress(data))


@FUZZ_SETTINGS
@given(
    st.lists(
        st.tuples(st.integers(min_value=0, max_value=len(VALID_SET) - 1), st.characters()),
        min_size=1,
        max_size=20,
    )
)
def test_mutated_valid_set(mutations: list[tuple[int, str]]) -> None:
    xml = list(VALID_SET)
    for position, character in mutations:
        xml[position] = character
    parses_or_rejects(gzip.compress("".join(xml).encode("utf-8", "surrogatepass")))


@FUZZ_SETTINGS
@given(st.text(max_size=300))
def test_any_track_name_survives(name: str) -> None:
    try:
        snapshot = parse_als_bytes(b.compress(b.live_set(b.track(name=name))))
    except AlsParseError:
        # Some characters (e.g. lone surrogates, XML-invalid code points) cannot occur in a
        # real file; rejecting them is fine.
        return
    cleaned = snapshot.tracks[0].name
    assert len(cleaned) <= 256
    assert not any(ord(ch) < 32 for ch in cleaned)

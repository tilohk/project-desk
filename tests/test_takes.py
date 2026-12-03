import json
import struct
from pathlib import Path
from typing import Any

import pytest

from project_desk.takes import check, sidecar
from project_desk.takes.check import TakeError, check_take
from project_desk.takes.sidecar import SidecarError, parse_sidecar, sidecar_json_schema
from project_desk.takes.wav import WavError, read_wav_info

SCHEMA_FILE = Path(__file__).parent.parent / "schemas" / "take-sidecar.v1.json"
STEM = "take-2026-12-01T143210Z"


def wav_bytes(
    frames: int, *, rate: int = 48_000, channels: int = 2, tag: int = 3, bits: int = 32
) -> bytes:
    """A WAV file like audio_monitor writes: fmt (float), fact, then data."""
    block = channels * bits // 8
    fmt = struct.pack("<HHIIHH", tag, channels, rate, rate * block, block, bits) + b"\0\0"
    fact = struct.pack("<I", frames)
    data = b"\0" * (frames * block)
    body = (
        b"WAVE"
        + b"fmt "
        + struct.pack("<I", len(fmt))
        + fmt
        + b"fact"
        + struct.pack("<I", 4)
        + fact
        + b"data"
        + struct.pack("<I", len(data))
        + data
    )
    return b"RIFF" + struct.pack("<I", len(body)) + body


def sidecar_dict(**overrides: Any) -> dict[str, Any]:
    value: dict[str, Any] = {
        "schema_version": 1,
        "take_id": "7f1c1b8e-3f5e-4a59-9a43-6c1f3b9f2a10",
        "source": "ableton",
        "started_at": "2026-12-01T14:32:10Z",
        "duration_s": 0.5,
        "sample_rate": 48_000,
        "channels": 2,
        "format": "wav-f32",
        "audio_file": f"{STEM}.wav",
        "frames": 24_000,
        "dropped_frames": 0,
        "live_metrics": {
            "integrated_lufs": -9.8,
            "max_sample_peak_db": 0.4,
            "clip_events": [{"t_s": 0.25, "peak_db": 0.4}],
        },
        "app_version": "1.1.0",
    }
    value.update(overrides)
    return value


def write_take(folder: Path, frames: int = 24_000, **overrides: Any) -> Path:
    (folder / f"{STEM}.wav").write_bytes(wav_bytes(frames))
    path = folder / f"{STEM}.json"
    path.write_text(json.dumps(sidecar_dict(**overrides)))
    return path


# --- Sidecar contract ----------------------------------------------------------------------


def test_valid_sidecar_parses() -> None:
    parsed = parse_sidecar(json.dumps(sidecar_dict()).encode())
    assert parsed.frames == 24_000
    assert parsed.started_at.utcoffset() is not None
    assert parsed.live_metrics.clip_events[0].peak_db == 0.4


def test_started_at_is_converted_to_utc() -> None:
    parsed = parse_sidecar(
        json.dumps(sidecar_dict(started_at="2026-12-01T15:32:10+01:00")).encode()
    )
    assert parsed.started_at.isoformat() == "2026-12-01T14:32:10+00:00"


def test_silent_take_has_null_metrics() -> None:
    metrics: dict[str, Any] = {
        "integrated_lufs": None,
        "max_sample_peak_db": None,
        "clip_events": [],
    }
    assert parse_sidecar(json.dumps(sidecar_dict(live_metrics=metrics)).encode())


@pytest.mark.parametrize(
    ("overrides", "reason"),
    [
        ({"schema_version": 2}, "unsupported schema_version 2"),
        ({"schema_version": "1"}, "unsupported schema_version '1'"),
        ({"surprise": True}, "surprise: Extra inputs are not permitted"),
        ({"audio_file": "../../etc/passwd"}, "audio_file"),
        ({"audio_file": "sub/take-2026-12-01T143210Z.wav"}, "audio_file"),
        ({"started_at": "2026-12-01T14:32:10"}, "started_at"),
        ({"channels": 1}, "channels"),
        ({"format": "wav-pcm16"}, "format"),
        ({"source": "spotify"}, "source"),
        ({"dropped_frames": -1}, "dropped_frames"),
        ({"duration_s": 3.0}, "does not match frames / sample_rate"),
        ({"app_version": "1.0 <script>"}, "app_version"),
        (
            {
                "live_metrics": {
                    "integrated_lufs": -9,
                    "max_sample_peak_db": 0,
                    "clip_events": [{"t_s": 9.0, "peak_db": 0.1}],
                }
            },
            "after the end of the take",
        ),
        (
            {
                "live_metrics": {
                    "integrated_lufs": -9,
                    "max_sample_peak_db": 0,
                    "clip_events": [{"t_s": 0.1, "peak_db": 0.1}] * 257,
                }
            },
            "clip_events",
        ),
    ],
)
def test_contract_violations_are_rejected(overrides: dict[str, Any], reason: str) -> None:
    with pytest.raises(SidecarError, match=reason.replace("(", r"\(").replace(")", r"\)")):
        parse_sidecar(json.dumps(sidecar_dict(**overrides)).encode())


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"\xff\xfe", "not valid JSON"),
        (b"{", "not valid JSON"),
        (b"[1, 2]", "must be a JSON object"),
        (b"{}", "unsupported schema_version None"),
        (b" " * (sidecar.MAX_SIDECAR_BYTES + 1), "larger than"),
    ],
)
def test_broken_sidecar_bytes_are_rejected(data: bytes, reason: str) -> None:
    with pytest.raises(SidecarError, match=reason):
        parse_sidecar(data)


def test_nan_is_rejected() -> None:
    text = json.dumps(sidecar_dict()).replace('"duration_s": 0.5', '"duration_s": NaN')
    with pytest.raises(SidecarError, match="duration_s"):
        parse_sidecar(text.encode())


def test_committed_json_schema_matches_the_model() -> None:
    committed = json.loads(SCHEMA_FILE.read_text())
    assert committed == sidecar_json_schema(), (
        "schemas/take-sidecar.v1.json is out of date. Regenerate it with "
        "`uv run python -m project_desk.takes.sidecar > schemas/take-sidecar.v1.json`"
    )


# --- WAV header ----------------------------------------------------------------------------


def test_wav_header_is_read(tmp_path: Path) -> None:
    path = tmp_path / "a.wav"
    path.write_bytes(wav_bytes(100, rate=44_100))
    info = read_wav_info(path)
    assert (info.format_tag, info.channels, info.sample_rate, info.bits_per_sample) == (
        3,
        2,
        44_100,
        32,
    )
    assert info.frames == 100


def test_odd_sized_chunks_are_padded(tmp_path: Path) -> None:
    good = wav_bytes(10)
    extra = b"LIST" + struct.pack("<I", 3) + b"abc\0"
    insert_at = good.index(b"data")
    path = tmp_path / "a.wav"
    path.write_bytes(good[:insert_at] + extra + good[insert_at:])
    assert read_wav_info(path).frames == 10


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"RIFF", "ends inside the header"),
        (b"RIFX" + b"\0" * 8, "not a RIFF/WAVE"),
        (b"RIFF\0\0\0\0WAVEdata\0\0\0\0", "data chunk before fmt"),
        (b"RIFF\0\0\0\0WAVEfmt \x04\0\0\0abcd", "fmt chunk is too short"),
        (b"RIFF\0\0\0\0WAVEfmt \x10\0\0\0" + b"\0" * 16, "invalid values"),
        (b"RIFF\0\0\0\0WAVEJUNK\xff\xff\x00\x00", "header is too large"),
        (b"RIFF\0\0\0\0WAVE" + (b"JUNK\0\0\0\0" * 20), "no data chunk"),
    ],
)
def test_broken_wav_headers_are_rejected(tmp_path: Path, data: bytes, reason: str) -> None:
    path = tmp_path / "a.wav"
    path.write_bytes(data)
    with pytest.raises(WavError, match=reason):
        read_wav_info(path)


def test_data_chunk_longer_than_file_is_rejected(tmp_path: Path) -> None:
    path = tmp_path / "a.wav"
    path.write_bytes(wav_bytes(100)[:-8])
    with pytest.raises(WavError, match="longer than the file"):
        read_wav_info(path)


# --- Whole take ----------------------------------------------------------------------------


def test_valid_take_passes(tmp_path: Path) -> None:
    take = check_take(write_take(tmp_path))
    assert take.audio_path == tmp_path / f"{STEM}.wav"
    assert take.sidecar.frames == 24_000


def test_frame_count_must_match(tmp_path: Path) -> None:
    path = write_take(tmp_path, frames=100)
    with pytest.raises(TakeError, match="has 100 frames, sidecar says 24000"):
        check_take(path)


def test_wav_format_must_match(tmp_path: Path) -> None:
    path = write_take(tmp_path)
    (tmp_path / f"{STEM}.wav").write_bytes(wav_bytes(24_000, rate=44_100, tag=1, bits=32))
    with pytest.raises(TakeError, match=r"not 32-bit float; is 44100 Hz"):
        check_take(path)


def test_channel_count_must_match(tmp_path: Path) -> None:
    path = write_take(tmp_path)
    (tmp_path / f"{STEM}.wav").write_bytes(wav_bytes(12_000, channels=4))
    with pytest.raises(TakeError, match="has 4 channels"):
        check_take(path)


def test_missing_audio_file(tmp_path: Path) -> None:
    path = write_take(tmp_path)
    (tmp_path / f"{STEM}.wav").unlink()
    with pytest.raises(TakeError, match="missing or not a regular file"):
        check_take(path)


def test_symlinked_audio_file_is_rejected(tmp_path: Path) -> None:
    path = write_take(tmp_path)
    audio = tmp_path / f"{STEM}.wav"
    real = tmp_path / "elsewhere.wav"
    audio.rename(real)
    audio.symlink_to(real)
    with pytest.raises(TakeError, match="not a regular file"):
        check_take(path)


def test_sidecar_must_name_its_own_audio_file(tmp_path: Path) -> None:
    path = write_take(tmp_path, audio_file="take-2026-12-01T143210Z-2.wav")
    with pytest.raises(TakeError, match="names a different audio file"):
        check_take(path)


def test_oversized_sidecar_is_not_read(tmp_path: Path) -> None:
    path = tmp_path / f"{STEM}.json"
    path.write_bytes(b" " * (sidecar.MAX_SIDECAR_BYTES + 1))
    with pytest.raises(TakeError, match="larger than"):
        check_take(path)


def test_invalid_sidecar_is_reported(tmp_path: Path) -> None:
    path = write_take(tmp_path, schema_version=3)
    with pytest.raises(TakeError, match="unsupported schema_version 3"):
        check_take(path)


def test_broken_wav_is_reported(tmp_path: Path) -> None:
    path = write_take(tmp_path)
    (tmp_path / f"{STEM}.wav").write_bytes(b"RIFF")
    with pytest.raises(TakeError, match="ends inside the header"):
        check_take(path)


def test_cli_prints_one_line_per_take(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = write_take(tmp_path)
    silent = tmp_path / "other"
    silent.mkdir()
    metrics: dict[str, Any] = {
        "integrated_lufs": None,
        "max_sample_peak_db": None,
        "clip_events": [],
    }
    second = write_take(silent, live_metrics=metrics)
    assert check.main([str(good), str(second)]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith(f"OK   {STEM}.json: 0.5 s, 48000 Hz, 0 dropped frames, -9.8 LUFS")
    assert "silent (live), 0 clip events" in out[1]


def test_cli_fails_on_a_bad_take(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert check.main([str(tmp_path / "nope.json")]) == 1
    assert capsys.readouterr().out.startswith("FAIL nope.json:")

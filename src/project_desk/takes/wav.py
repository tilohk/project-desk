"""Reads only the header of a take's WAV file, to check that it matches its sidecar.

The audio itself is not read here (analysis comes in phase 5). The parser walks RIFF chunks with
bounded reads, so a broken or hostile file cannot make it read far or loop forever.
"""

import struct
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

WAVE_FORMAT_IEEE_FLOAT = 3
#: Chunks before ``data`` (``fmt ``, ``fact``, maybe ``LIST``) are small; stop looking after this.
MAX_HEADER_BYTES = 64 * 1024
MAX_CHUNKS = 16


class WavError(ValueError):
    """The file is not a WAV file this platform reads."""


@dataclass(frozen=True)
class WavInfo:
    format_tag: int
    channels: int
    sample_rate: int
    bits_per_sample: int
    data_offset: int
    data_bytes: int

    @property
    def frames(self) -> int:
        return self.data_bytes // (self.channels * self.bits_per_sample // 8)


def read_wav_info(path: Path) -> WavInfo:
    """Parse the RIFF header of ``path`` up to the start of the ``data`` chunk."""
    with path.open("rb") as file:
        return _parse(file, path.stat().st_size)


def _read(file: BinaryIO, size: int) -> bytes:
    data = file.read(size)
    if len(data) != size:
        msg = "file ends inside the header"
        raise WavError(msg)
    return data


def _parse(file: BinaryIO, file_size: int) -> WavInfo:
    riff, _, wave = struct.unpack("<4sI4s", _read(file, 12))
    if riff != b"RIFF" or wave != b"WAVE":
        msg = "not a RIFF/WAVE file"
        raise WavError(msg)
    fmt: tuple[int, int, int, int] | None = None
    for _ in range(MAX_CHUNKS):
        chunk_id, size = struct.unpack("<4sI", _read(file, 8))
        offset = file.tell()
        if chunk_id == b"data":
            if fmt is None:
                msg = "data chunk before fmt chunk"
                raise WavError(msg)
            if offset + size > file_size:
                msg = "data chunk is longer than the file"
                raise WavError(msg)
            tag, channels, rate, bits = fmt
            return WavInfo(tag, channels, rate, bits, offset, size)
        if offset + size > MAX_HEADER_BYTES:
            msg = "header is too large"
            raise WavError(msg)
        body = _read(file, size)
        if size % 2:
            _read(file, 1)  # chunks are padded to an even length
        if chunk_id == b"fmt ":
            if size < 16:
                msg = "fmt chunk is too short"
                raise WavError(msg)
            tag, channels, rate, _, _, bits = struct.unpack("<HHIIHH", body[:16])
            if channels == 0 or bits == 0 or bits % 8:
                msg = "fmt chunk has invalid values"
                raise WavError(msg)
            fmt = (tag, channels, rate, bits)
    msg = "no data chunk in the header"
    raise WavError(msg)

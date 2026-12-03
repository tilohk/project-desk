"""Check a finished take: valid sidecar, and a WAV file that matches it.

``project-desk-check-take take-….json`` runs this from the command line. The inbox watcher in
phase 5 uses ``check_take`` before it accepts a recording.
"""

import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from project_desk.takes.sidecar import MAX_SIDECAR_BYTES, SidecarError, TakeSidecar, parse_sidecar
from project_desk.takes.wav import WAVE_FORMAT_IEEE_FLOAT, WavError, read_wav_info


class TakeError(ValueError):
    """The take cannot be used. The message says why."""


@dataclass(frozen=True)
class Take:
    sidecar: TakeSidecar
    audio_path: Path


def _regular_file(path: Path, what: str) -> None:
    if path.is_symlink() or not path.is_file():
        msg = f"{what} {path.name} is missing or not a regular file"
        raise TakeError(msg)


def check_take(sidecar_path: Path) -> Take:
    """Validate ``sidecar_path`` and the WAV file it names, which must sit in the same folder."""
    _regular_file(sidecar_path, "sidecar")
    if sidecar_path.stat().st_size > MAX_SIDECAR_BYTES:
        msg = f"sidecar is larger than {MAX_SIDECAR_BYTES} bytes"
        raise TakeError(msg)
    try:
        sidecar = parse_sidecar(sidecar_path.read_bytes())
    except SidecarError as error:
        raise TakeError(str(error)) from error

    # The file-name pattern allows no separators, so this stays in the sidecar's folder.
    audio_path = sidecar_path.parent / sidecar.audio_file
    if audio_path.stem != sidecar_path.stem:
        msg = f"sidecar {sidecar_path.name} names a different audio file ({sidecar.audio_file})"
        raise TakeError(msg)
    _regular_file(audio_path, "audio file")
    try:
        info = read_wav_info(audio_path)
    except (WavError, OSError) as error:
        msg = f"{audio_path.name}: {error}"
        raise TakeError(msg) from error

    problems = []
    if info.format_tag != WAVE_FORMAT_IEEE_FLOAT or info.bits_per_sample != 32:
        problems.append("is not 32-bit float")
    if info.channels != sidecar.channels:
        problems.append(f"has {info.channels} channels, sidecar says {sidecar.channels}")
    if info.sample_rate != sidecar.sample_rate:
        problems.append(f"is {info.sample_rate} Hz, sidecar says {sidecar.sample_rate}")
    if info.frames != sidecar.frames:
        problems.append(f"has {info.frames} frames, sidecar says {sidecar.frames}")
    if problems:
        msg = f"{audio_path.name} " + "; ".join(problems)
        raise TakeError(msg)
    return Take(sidecar=sidecar, audio_path=audio_path)


def main(argv: list[str] | None = None) -> int:
    """Command line: check one or more sidecar files and print one line per take."""
    parser = argparse.ArgumentParser(
        prog="project-desk-check-take",
        description="Check audio_monitor takes: sidecar contract and matching WAV header.",
    )
    parser.add_argument("sidecars", nargs="+", type=Path, metavar="take.json")
    args = parser.parse_args(argv)
    failed = 0
    for path in args.sidecars:
        try:
            take = check_take(path)
        except TakeError as error:
            failed += 1
            print(f"FAIL {path.name}: {error}")
            continue
        s = take.sidecar
        lufs = s.live_metrics.integrated_lufs
        print(
            f"OK   {path.name}: {s.duration_s:.1f} s, {s.sample_rate} Hz, "
            f"{s.dropped_frames} dropped frames, "
            f"{'silent' if lufs is None else f'{lufs:.1f} LUFS'} (live), "
            f"{len(s.live_metrics.clip_events)} clip events"
        )
    return 1 if failed else 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

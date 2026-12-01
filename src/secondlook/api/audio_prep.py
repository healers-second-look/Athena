"""Transcode review audio to 16 kHz mono WAV using ffmpeg (system binary)."""

from __future__ import annotations

import shutil
import subprocess
import tempfile
from pathlib import Path

MAX_REVIEW_AUDIO_BYTES = 10 * 1024 * 1024
MAX_REVIEW_AUDIO_SECONDS = 120.0

_ALLOWED_MEDIA = frozenset(
    {
        "audio/webm",
        "audio/ogg",
        "audio/wav",
        "audio/x-wav",
        "audio/wave",
        "audio/mpeg",
        "audio/mp3",
        "audio/mp4",
        "audio/x-m4a",
        "video/webm",
    }
)


class AudioPrepError(Exception):
    """Non-PHI error while preparing audio for speech-to-text."""


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def _run(argv: list[str], *, timeout: float) -> None:
    proc = subprocess.run(
        argv,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if proc.returncode != 0:
        raise AudioPrepError("audio transcoding failed")


def _probe_duration(path: Path) -> float:
    ffmpeg = shutil.which("ffprobe") or shutil.which("ffmpeg")
    if ffmpeg is None:
        return 0.0
    if Path(ffmpeg).name == "ffmpeg":
        argv = [
            "ffmpeg",
            "-hide_banner",
            "-i",
            str(path),
            "-f",
            "null",
            "-",
        ]
        proc = subprocess.run(argv, capture_output=True, text=True, timeout=30, check=False)
        text = proc.stderr or ""
        for line in text.splitlines():
            if "Duration:" in line:
                part = line.split("Duration:", 1)[1].split(",", 1)[0].strip()
                h, m, s = part.split(":")
                return float(h) * 3600 + float(m) * 60 + float(s)
        return 0.0
    proc = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    if proc.returncode != 0:
        return 0.0
    try:
        return float(proc.stdout.strip())
    except ValueError:
        return 0.0


def prepare_review_audio(data: bytes, *, media_type: str) -> tuple[bytes, float | None]:
    """Return WAV bytes and duration in seconds (when measurable)."""
    if len(data) > MAX_REVIEW_AUDIO_BYTES:
        raise AudioPrepError("audio exceeds size limit")
    normalised = media_type.split(";", 1)[0].strip().lower()
    if normalised not in _ALLOWED_MEDIA:
        raise AudioPrepError("unsupported audio type")

    with tempfile.TemporaryDirectory() as tmpdir:
        base = Path(tmpdir)
        src = base / "input"
        dst = base / "output.wav"
        src.write_bytes(data)
        duration = _probe_duration(src)
        if duration and duration > MAX_REVIEW_AUDIO_SECONDS:
            raise AudioPrepError("audio exceeds duration limit")

        if normalised in {"audio/wav", "audio/x-wav", "audio/wave"}:
            if duration and duration > MAX_REVIEW_AUDIO_SECONDS:
                raise AudioPrepError("audio exceeds duration limit")
            return data, duration or None

        if not ffmpeg_available():
            raise AudioPrepError("ffmpeg is required for audio transcoding")

        argv = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(src),
            "-ac",
            "1",
            "-ar",
            "16000",
            str(dst),
        ]
        _run(argv, timeout=60.0)
        wav = dst.read_bytes()
        out_duration = _probe_duration(dst) or duration
        if out_duration and out_duration > MAX_REVIEW_AUDIO_SECONDS:
            raise AudioPrepError("audio exceeds duration limit")
        return wav, out_duration or None


__all__ = [
    "AudioPrepError",
    "MAX_REVIEW_AUDIO_BYTES",
    "MAX_REVIEW_AUDIO_SECONDS",
    "ffmpeg_available",
    "prepare_review_audio",
]

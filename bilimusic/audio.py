"""Pick the best audio stream Bilibili offers and fetch it with ffmpeg.

Two deliberate choices here:

1. *Never re-encode AAC.* Bilibili's DASH audio is already AAC in an MP4
   container, so the download is a stream copy into .m4a — bit-identical to the
   source and fast. Transcoding would only lose quality.
2. *Convert FLAC to ALAC, not to AAC.* Apple Music cannot ingest FLAC at all,
   but ALAC is lossless and native, so a Hi-Res source stays lossless.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .bili import USER_AGENT, AudioStream


class AudioError(RuntimeError):
    pass


@dataclass
class DownloadResult:
    path: Path
    quality_id: int
    codec: str
    kbps: int
    duration: float
    lossless: bool


def _require(tool: str) -> str:
    location = shutil.which(tool)
    if not location:
        raise AudioError(f"{tool} not found on PATH — install it with `brew install ffmpeg`")
    return location


def pick_best(streams: list[AudioStream], allow_dolby: bool = False) -> AudioStream:
    """Choose the highest-fidelity stream that Apple Music can actually accept.

    Ordering: lossless FLAC first, then the highest bitrate AAC. Dolby EC-3 is
    skipped by default — it plays fine on Bilibili but Apple's library upload
    rejects the codec, so taking it would silently cost the user the track.
    """
    if not streams:
        raise AudioError("server returned no audio streams for this video")

    usable = [s for s in streams if allow_dolby or not s.is_dolby]
    if not usable:
        raise AudioError("only Dolby audio is available; pass --allow-dolby to take it anyway")

    # Sort key: lossless wins outright, then raw bandwidth.
    return max(usable, key=lambda s: (s.is_lossless, s.bandwidth))


def _ffmpeg_headers(referer: str) -> str:
    """ffmpeg wants one string of CRLF-separated headers.

    Bilibili's CDN returns 403 without a bilibili.com Referer, so this is not
    optional.
    """
    return f"Referer: {referer}\r\nUser-Agent: {USER_AGENT}\r\n"


def probe_duration(path: Path) -> float:
    """Seconds of actual audio in a file, via ffprobe. 0.0 when unreadable."""
    ffprobe = _require("ffprobe")
    try:
        output = subprocess.run(
            [ffprobe, "-v", "error", "-show_entries", "format=duration",
             "-of", "json", str(path)],
            capture_output=True, text=True, timeout=60, check=True,
        ).stdout
        return float(json.loads(output).get("format", {}).get("duration") or 0.0)
    except (subprocess.SubprocessError, ValueError, KeyError):
        return 0.0


def download(stream: AudioStream, dest: Path, referer: str,
             expected_duration: int = 0, timeout: int = 900) -> DownloadResult:
    """Fetch one audio stream into `dest` (.m4a), trying backup CDN hosts.

    Raises AudioError if every URL fails or the result is empty/truncated.
    """
    ffmpeg = _require("ffmpeg")
    dest.parent.mkdir(parents=True, exist_ok=True)

    # ALAC for lossless sources, straight stream copy for everything else.
    codec_args = ["-c:a", "alac"] if stream.is_lossless else ["-c:a", "copy"]

    errors: list[str] = []
    for url in [stream.url, *stream.backup_urls]:
        temp = dest.with_suffix(dest.suffix + ".part")
        temp.unlink(missing_ok=True)
        command = [
            ffmpeg, "-nostdin", "-y", "-loglevel", "error",
            "-headers", _ffmpeg_headers(referer),
            "-i", url,
            "-vn",                        # audio only; ignore any cover stream
            *codec_args,
            "-movflags", "+faststart",    # metadata up front, better for players
            # The temp file ends in .part, so ffmpeg cannot infer the container
            # from the extension — name the muxer explicitly.
            "-f", "mp4",
            str(temp),
        ]
        try:
            subprocess.run(command, check=True, capture_output=True,
                           text=True, timeout=timeout)
        except subprocess.CalledProcessError as exc:
            errors.append((exc.stderr or "").strip()[:300])
            temp.unlink(missing_ok=True)
            continue
        except subprocess.TimeoutExpired:
            errors.append(f"timed out after {timeout}s")
            temp.unlink(missing_ok=True)
            continue

        # ffmpeg can exit 0 having written a file with no usable audio, so the
        # output is verified rather than trusted.
        duration = probe_duration(temp)
        if duration <= 0.5:
            errors.append(f"produced an empty file (duration={duration}s)")
            temp.unlink(missing_ok=True)
            continue
        if expected_duration and duration < expected_duration * 0.5:
            errors.append(f"truncated: got {duration:.0f}s, expected ~{expected_duration}s")
            temp.unlink(missing_ok=True)
            continue

        temp.replace(dest)
        return DownloadResult(
            path=dest, quality_id=stream.quality_id, codec=stream.codec,
            kbps=stream.kbps, duration=duration, lossless=stream.is_lossless,
        )

    raise AudioError("all stream URLs failed: " + " | ".join(errors))

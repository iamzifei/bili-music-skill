"""Write iTunes-style MP4 tags so Apple Music files the tracks correctly.

Apple Music groups by album artist, not track artist, so every track gets the
same album artist (the folder name) — otherwise a 16-song folder shows up as 12
separate one-song albums in CarPlay, which is exactly the browsing experience
this tool exists to avoid.
"""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

import requests
from mutagen.mp4 import MP4, MP4Cover

from .bili import USER_AGENT


@dataclass
class TrackTags:
    title: str
    artist: str
    album: str
    album_artist: str
    track_number: int
    track_total: int
    year: str = ""
    comment: str = ""
    genre: str = "AI Cover"


def fetch_cover(url: str, dest: Path, size: int = 900) -> Path | None:
    """Download a Bilibili cover and normalise it to a square JPEG.

    Bilibili serves covers as 16:9 WebP-or-JPEG behind an `@`-suffixed resize
    API. Music players want a square JPEG, so ffmpeg crops the centre square.
    Returns None if anything fails — artwork is nice to have, not essential.
    """
    if not url:
        return None
    if url.startswith("//"):
        url = "https:" + url
    try:
        response = requests.get(
            url, timeout=30,
            headers={"User-Agent": USER_AGENT, "Referer": "https://www.bilibili.com/"},
        )
        response.raise_for_status()
    except requests.RequestException:
        return None

    raw = dest.with_suffix(".src")
    raw.write_bytes(response.content)
    # crop=min(w,h):min(w,h) takes the centre square regardless of source ratio.
    command = [
        "ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(raw),
        "-vf", f"crop='min(iw,ih)':'min(iw,ih)',scale={size}:{size}",
        "-frames:v", "1", str(dest),
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, timeout=60)
    except (subprocess.SubprocessError, OSError):
        raw.unlink(missing_ok=True)
        return None
    raw.unlink(missing_ok=True)
    return dest if dest.exists() and dest.stat().st_size > 0 else None


def apply(path: Path, tags: TrackTags, cover: Path | None = None) -> None:
    """Write tags (and optional artwork) onto an .m4a file in place."""
    audio = MP4(str(path))
    audio["\xa9nam"] = [tags.title]
    audio["\xa9ART"] = [tags.artist]
    audio["\xa9alb"] = [tags.album]
    audio["aART"] = [tags.album_artist]
    audio["\xa9gen"] = [tags.genre]
    audio["trkn"] = [(tags.track_number, tags.track_total)]
    if tags.year:
        audio["\xa9day"] = [tags.year]
    if tags.comment:
        audio["\xa9cmt"] = [tags.comment]
    # Mark as non-compilation so Apple Music keeps the album artist grouping.
    audio["cpil"] = False

    if cover and cover.exists():
        audio["covr"] = [MP4Cover(cover.read_bytes(), imageformat=MP4Cover.FORMAT_JPEG)]

    audio.save()


def read_tags(path: Path) -> dict[str, str]:
    """Read back the fields this tool writes — used by tests and `status`."""
    audio = MP4(str(path))

    def first(key: str) -> str:
        value = audio.get(key)
        return str(value[0]) if value else ""

    return {
        "title": first("\xa9nam"),
        "artist": first("\xa9ART"),
        "album": first("\xa9alb"),
        "album_artist": first("aART"),
        "genre": first("\xa9gen"),
        "comment": first("\xa9cmt"),
        "has_cover": bool(audio.get("covr")),
    }

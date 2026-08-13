"""Emit an M3U8 playlist and (optionally) push the tracks into Apple Music."""

from __future__ import annotations

import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


class PlaylistError(RuntimeError):
    pass


@dataclass
class PlaylistEntry:
    path: Path
    artist: str
    title: str
    duration: int
    # Value written into the file's `comment` tag. It is unique per track and
    # survives Music.app copying the file into its own media folder, which
    # makes it the only reliable key for "is this already in the library?".
    library_key: str = ""


def write_m3u8(entries: list[PlaylistEntry], destination: Path,
               relative_to: Path | None = None) -> Path:
    """Write an extended M3U8. Paths are relative so the folder stays portable."""
    base = relative_to or destination.parent
    lines = ["#EXTM3U"]
    for entry in entries:
        try:
            location = entry.path.relative_to(base)
        except ValueError:
            location = entry.path
        lines.append(f"#EXTINF:{int(entry.duration)},{entry.artist} - {entry.title}")
        lines.append(str(location))
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return destination


def auto_add_folder() -> Path | None:
    """Music.app's drop folder, if it exists.

    Anything copied here is imported by Music on its own, with no AppleScript
    involved. It is the fallback when Music refuses to answer AppleEvents — it
    cannot create a playlist, but it does get the tracks into the library, and
    the files are picked up whenever Music next runs.
    """
    media_root = Path.home() / "Music" / "Music" / "Media.localized"
    for name in ("Automatically Add to Music.localized",
                 "Automatically Add to Music",
                 "Automatically Add to iTunes.localized"):
        candidate = media_root / name
        if candidate.is_dir():
            return candidate
    return None


def auto_add(entries: list[PlaylistEntry]) -> tuple[int, Path]:
    """Copy tracks into Music's drop folder. Returns (count, folder)."""
    folder = auto_add_folder()
    if folder is None:
        raise PlaylistError(
            "Music.app's 'Automatically Add to Music' folder was not found under "
            f"{Path.home() / 'Music' / 'Music' / 'Media.localized'}"
        )
    copied = 0
    for entry in entries:
        if not entry.path.exists():
            continue
        target = folder / entry.path.name
        if target.exists():
            continue  # still waiting to be ingested from a previous run
        shutil.copy2(entry.path, target)
        copied += 1
    return copied, folder


def _applescript_string(value: str) -> str:
    """Quote a Python string for embedding in AppleScript source."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def music_responds(timeout: int = 10) -> bool:
    """Cheapest possible AppleEvent, to find out whether Music answers at all.

    Without this probe a non-responsive Music.app makes the real import hang for
    its full timeout before any fallback runs — long enough that an unattended
    refresh looks frozen. Ten seconds is plenty: a healthy Music replies to this
    immediately, even while busy importing.
    """
    try:
        subprocess.run(
            ["osascript", "-e",
             f'with timeout of {timeout} seconds\n'
             f'tell application "Music" to return player state as text\n'
             f'end timeout'],
            check=True, capture_output=True, text=True, timeout=timeout + 5,
        )
        return True
    except (subprocess.SubprocessError, OSError):
        return False


def import_to_music(entries: list[PlaylistEntry], playlist_name: str,
                    replace: bool = True, timeout: int = 900) -> int:
    """Add the files to Apple Music and put them in a playlist, in order.

    Returns the number of files handed to Music.app. Raises PlaylistError when
    Music will not answer AppleEvents or osascript reports an error.
    """
    if not entries:
        return 0

    existing = [entry for entry in entries if entry.path.exists()]
    if not existing:
        raise PlaylistError("none of the playlist files exist on disk")

    if not music_responds():
        raise PlaylistError(
            "Music.app is not answering AppleEvents (a trivial `player state` "
            "query times out). Automation access may never have been granted "
            "for the app running this — check System Settings > Privacy & "
            "Security > Automation."
        )

    paths = ", ".join(
        _applescript_string(str(entry.path.resolve())) for entry in existing
    )
    keys = ", ".join(
        _applescript_string(entry.library_key or str(entry.path.resolve()))
        for entry in existing
    )
    name = _applescript_string(playlist_name)

    # Tracks are handled one at a time so Music.app preserves playlist order —
    # a single bulk `add` reorders by whatever finishes importing first.
    #
    # The lookup-before-add matters for a repeatable workflow: `add` imports
    # the file again every time it is called, so running this twice would leave
    # two copies of every song in the library. Looking the track up by its
    # comment tag first, then `duplicate`-ing the existing library track into
    # the playlist, keeps repeated runs idempotent.
    # AppleEvents time out after 60 seconds by default, which a cold Music.app
    # launch plus a whole-library search blows through immediately. Raising the
    # timeout is required, not defensive.
    script = f"""
    tell application "Music"
        with timeout of {timeout} seconds
            if not (exists user playlist {name}) then
                make new user playlist with properties {{name:{name}}}
            end if
            set targetPlaylist to user playlist {name}
            {"delete every track of targetPlaylist" if replace else ""}
            set filePaths to {{{paths}}}
            set fileKeys to {{{keys}}}
            repeat with i from 1 to count of filePaths
                set aPath to item i of filePaths
                set aKey to item i of fileKeys
                set matches to (every file track of library playlist 1 whose comment is aKey)
                if matches is {{}} then
                    set theTrack to add (POSIX file aPath)
                else
                    set theTrack to item 1 of matches
                end if
                duplicate theTrack to targetPlaylist
            end repeat
            return count of tracks of targetPlaylist
        end timeout
    end tell
    """

    try:
        result = subprocess.run(["osascript", "-e", script], check=True,
                                capture_output=True, text=True,
                                timeout=timeout + 60)
    except subprocess.CalledProcessError as exc:
        stderr = (exc.stderr or "").strip()
        # Report what actually went wrong. Blaming automation permission for
        # every failure sends the reader to the wrong settings pane.
        if "-1743" in stderr or "not allowed" in stderr.lower():
            hint = ("macOS blocked the automation. Enable it under System "
                    "Settings > Privacy & Security > Automation, for whichever "
                    "app is running this (Terminal / iTerm / Claude).")
        elif "-1712" in stderr or "timed out" in stderr.lower():
            hint = (f"Music.app did not answer within {timeout}s. A very large "
                    "library makes the duplicate check slow — retry, or raise "
                    "the timeout.")
        elif "-1728" in stderr:
            hint = "Music.app could not find the playlist or a track it expected."
        else:
            hint = "osascript reported an error."
        raise PlaylistError(f"{hint}\n{stderr}") from exc
    except subprocess.TimeoutExpired as exc:
        raise PlaylistError(
            f"osascript did not exit within {timeout + 60}s"
        ) from exc

    try:
        return int(result.stdout.strip())
    except ValueError:
        return len(existing)

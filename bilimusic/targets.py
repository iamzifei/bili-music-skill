"""Where a finished folder of tracks gets delivered.

Each target takes the same input — a tagged folder plus an m3u8 — and hands it
to one music app. They differ enormously in what they can automate, and the
honest capability matrix is worth stating up front:

  apple-music  Music.app publishes a real AppleScript dictionary, so the
               playlist is created and populated automatically.
  netease      NeteaseMusic.app publishes no scripting interface. The supported
               path is its "local music directory" scanner: point it at a folder
               once, and every later refresh shows up on its own.
  qq-music     Same as netease — verified 2026-08-13 that QQMusic.app declares
               neither an OSAScriptingDefinition nor NSAppleScriptEnabled.
  folder       Just prepare the folder and print where it is. For any other
               player (Doppler, VLC, a USB stick for the car).

Two paths are deliberately NOT implemented:

  * GUI scripting via System Events. It needs Accessibility permission, depends
    on localised control names, and breaks whenever the vendor ships a redesign.
    Unacceptable in a skill other people install.
  * Reverse-engineered cloud-disk upload APIs. They need the user's login
    cookies, are undocumented, and change without notice.

If either becomes worth the fragility for one person, it belongs in a local
fork, not here.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .playlist import (PlaylistEntry, PlaylistError, auto_add, import_to_music,
                       music_responds)


@dataclass
class ExportResult:
    target: str
    ok: bool
    summary: str
    # Steps the user still has to perform by hand, if any.
    manual_steps: list[str]


@dataclass
class Target:
    name: str
    label: str
    automated: bool          # True when a playlist is created without the user
    handler: Callable[..., ExportResult]
    notes: str = ""


# --------------------------------------------------------------- apple music

def export_apple_music(entries: list[PlaylistEntry], playlist_name: str,
                       out_dir: Path, m3u8_path: Path,
                       mark_imported: Callable[[list[PlaylistEntry]], None] | None = None,
                       pending: list[PlaylistEntry] | None = None,
                       **_: object) -> ExportResult:
    """Create/refresh a Music.app playlist. Falls back to the drop folder."""
    if music_responds():
        try:
            count = import_to_music(entries, playlist_name, replace=True)
        except PlaylistError as exc:
            return ExportResult("apple-music", False, f"AppleScript import failed: {exc}", [])
        if mark_imported:
            mark_imported(entries)
        return ExportResult(
            "apple-music", True,
            f"playlist {playlist_name!r} now has {count} track(s)",
            ["Turn on Sync Library on Mac and iPhone if you want this in the car "
             "(Music > Settings > General > Sync Library)."],
        )

    # No AppleEvents. Almost always missing Automation permission — note that
    # a *missing* grant surfaces as a timeout, not as error -1743.
    to_copy = pending if pending is not None else entries
    try:
        copied, folder = auto_add(to_copy)
    except PlaylistError as exc:
        return ExportResult("apple-music", False, f"drop-folder fallback failed: {exc}", [])
    if mark_imported:
        mark_imported(to_copy)
    return ExportResult(
        "apple-music", True,
        f"Music.app is not answering AppleEvents; copied {copied} file(s) into "
        f"its drop folder instead",
        [f"Grant Automation access to Music (System Settings > Privacy & "
         f"Security > Automation) so the playlist can be built automatically. "
         f"A missing grant shows up as a timeout, not as 'not allowed'.",
         f"Meanwhile create the playlist by hand: Music > File > Library > "
         f"Import Playlist, then pick {m3u8_path}"],
    )


# ------------------------------------------------- clients without scripting

_SCAN_INSTRUCTIONS = {
    "netease": [
        "网易云音乐 → 设置 → 本地音乐 → 添加文件夹 → 选 {folder}",
        "加过一次之后，以后每次刷新新下载的歌会自动出现在「本地音乐」里。",
        "歌单：本地音乐里全选 → 右键 → 添加到歌单 → 新建「{playlist}」（只需做一次）。",
    ],
    "qq-music": [
        "QQ音乐 → 设置 → 下载与缓存 → 本地曲库目录 → 添加 {folder}",
        "加过一次之后，以后每次刷新新下载的歌会自动出现在「本地和下载」里。",
        "歌单：本地曲库里全选 → 添加到歌单 → 新建「{playlist}」（只需做一次）。",
    ],
    "folder": [
        "Folder is ready at {folder}",
        "Playlist file: {m3u8}",
    ],
}


def _export_scan_folder(target: str, entries: list[PlaylistEntry],
                        playlist_name: str, out_dir: Path, m3u8_path: Path,
                        **_: object) -> ExportResult:
    """Prepare the folder and tell the user how to point the client at it.

    Nothing is automated because these clients expose nothing to automate. What
    the tool can guarantee is that the folder is stable, correctly tagged, and
    grows in place — so the one-time setup keeps paying off on every refresh.
    """
    steps = [
        line.format(folder=out_dir, playlist=playlist_name, m3u8=m3u8_path)
        for line in _SCAN_INSTRUCTIONS[target]
    ]
    return ExportResult(
        target, True,
        f"{len(entries)} track(s) ready in {out_dir}",
        steps,
    )


def _make_scan_target(name: str, label: str, notes: str) -> Target:
    def handler(*args: object, **kwargs: object) -> ExportResult:
        return _export_scan_folder(name, *args, **kwargs)  # type: ignore[arg-type]
    return Target(name=name, label=label, automated=False, handler=handler, notes=notes)


TARGETS: dict[str, Target] = {
    "apple-music": Target(
        name="apple-music", label="Apple Music", automated=True,
        handler=export_apple_music,
        notes="Full automation via AppleScript; needs Automation permission.",
    ),
    "netease": _make_scan_target(
        "netease", "网易云音乐",
        "No scripting interface — the folder is handed to its local-music scanner.",
    ),
    "qq-music": _make_scan_target(
        "qq-music", "QQ音乐",
        "No scripting interface — the folder is handed to its local-library scanner.",
    ),
    "folder": _make_scan_target(
        "folder", "Plain folder",
        "Just prepare files + m3u8, for any other player or a USB stick.",
    ),
}


def resolve(names: str) -> list[Target]:
    """Turn a comma-separated --target value into Target objects."""
    chosen = []
    for raw in names.split(","):
        key = raw.strip().lower()
        if not key:
            continue
        # Accept a few obvious aliases so the CLI is forgiving.
        key = {
            "apple": "apple-music", "applemusic": "apple-music", "am": "apple-music",
            "163": "netease", "wangyiyun": "netease", "网易云": "netease",
            "网易云音乐": "netease", "neteasemusic": "netease",
            "qq": "qq-music", "qqmusic": "qq-music", "qq音乐": "qq-music",
            "local": "folder", "none": "folder",
        }.get(key, key)
        if key not in TARGETS:
            raise ValueError(
                f"unknown target {raw.strip()!r}; pick from: {', '.join(TARGETS)}"
            )
        chosen.append(TARGETS[key])
    if not chosen:
        raise ValueError("no target given")
    return chosen

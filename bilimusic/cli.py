"""Command line entry point.

    bilimusic sync <favorites-url>     download + tag + build the playlist
    bilimusic retag [--out DIR]        re-apply hand-edited tracks.tsv
    bilimusic import [--out DIR]       push an existing folder into Apple Music
    bilimusic folders <mid>            list a user's public favorites folders
    bilimusic info                     show whether cookies give a logged-in session
"""

from __future__ import annotations

import argparse
import csv
import http.cookiejar
import json
import os
import sys
import time
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import audio as audio_mod
from . import tagging, targets, titles
from .bili import BiliClient, BiliError, Media, parse_source
from .playlist import PlaylistEntry, write_m3u8

STATE_FILENAME = "state.json"
TSV_FILENAME = "tracks.tsv"
PLAYLIST_FILENAME = "playlist.m3u8"
COVER_DIRNAME = ".covers"

TSV_COLUMNS = [
    "key", "artist", "title", "album", "file",
    "review", "artist_src", "kbps", "codec", "bili_title", "uploader", "source_url",
]


# --------------------------------------------------------------------- helpers

def log(message: str) -> None:
    print(message, flush=True)


def library_root() -> Path:
    """Where synced folders live. Overridable so the skill is portable."""
    return Path(os.environ.get("BILIMUSIC_HOME",
                               Path.home() / "Music" / "BiliMusic")).expanduser()


def run_targets(chosen: list["targets.Target"], out_dir: Path,
                records: list[TrackRecord], album: str,
                m3u8_path: Path) -> None:
    """Hand the finished folder to every requested music app and report."""
    entries = playlist_entries(out_dir, records)
    pending = playlist_entries(out_dir, [r for r in records if not r.imported_at])

    def mark_imported(done: list[PlaylistEntry]) -> None:
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        done_paths = {entry.path for entry in done}
        for record in records:
            if (out_dir / record.file) in done_paths:
                record.imported_at = stamp

    for target in chosen:
        result = target.handler(
            entries, album, out_dir, m3u8_path,
            mark_imported=mark_imported, pending=pending,
        )
        marker = "OK " if result.ok else "!! "
        log(f"\n{marker}{target.label}: {result.summary}")
        for step in result.manual_steps:
            log(f"     - {step}")


def load_cookies(cookie_file: str | None, browser: str | None) -> dict[str, str]:
    """Return bilibili cookies from a Netscape file or a local browser profile.

    Everything works logged out for public folders; cookies only matter for
    private folders and for the Hi-Res / Dolby streams that need 大会员.
    """
    if cookie_file:
        jar = http.cookiejar.MozillaCookieJar(cookie_file)
        jar.load(ignore_discard=True, ignore_expires=True)
        return {c.name: c.value for c in jar if "bilibili" in (c.domain or "")}

    if browser:
        try:
            from yt_dlp.cookies import extract_cookies_from_browser
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise SystemExit(
                "--browser needs yt-dlp installed (pip install yt-dlp), "
                "or pass --cookies with an exported cookies.txt instead"
            ) from exc
        jar = extract_cookies_from_browser(browser)
        return {c.name: c.value for c in jar if "bilibili" in (c.domain or "")}

    return {}


@dataclass
class TrackRecord:
    """One downloaded track, as persisted in state.json and tracks.tsv."""

    key: str            # "<bvid>:<cid>" — stable across renames and retags
    bvid: str
    cid: int
    page: int
    artist: str
    title: str
    album: str
    file: str           # relative to the output directory
    review: str         # "yes" when the parser was unsure
    kbps: int
    codec: str
    duration: int
    bili_title: str
    uploader: str
    source_url: str
    cover: str = ""
    year: str = ""
    # "title" when the artist came out of the video title, "uploader" when it
    # fell back to the channel name. Defaulted so state.json written by an
    # earlier version still loads.
    artist_src: str = ""
    # When this track was handed to Music's drop folder. The drop folder empties
    # itself once Music ingests a file, so "is the file still sitting there?"
    # cannot answer "have we already imported this?" — only our own record can.
    # Without it, every refresh re-imports everything and the library fills with
    # duplicates.
    imported_at: str = ""


def load_state(out_dir: Path) -> dict[str, TrackRecord]:
    path = out_dir / STATE_FILENAME
    if not path.exists():
        return {}
    raw = json.loads(path.read_text(encoding="utf-8"))
    return {key: TrackRecord(**value) for key, value in raw.get("tracks", {}).items()}


def save_state(out_dir: Path, records: dict[str, TrackRecord], album: str,
               source: str) -> None:
    payload = {
        "album": album,
        "source": source,
        "updated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "tracks": {key: asdict(record) for key, record in records.items()},
    }
    (out_dir / STATE_FILENAME).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def write_tsv(out_dir: Path, records: Iterable[TrackRecord]) -> Path:
    """Write the human review file. Edit artist/title/album here, then retag."""
    path = out_dir / TSV_FILENAME
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=TSV_COLUMNS, delimiter="\t",
                                extrasaction="ignore")
        writer.writeheader()
        for record in records:
            writer.writerow({column: getattr(record, column) for column in TSV_COLUMNS})
    return path


def library_key(record: TrackRecord) -> str:
    """Stable per-track identifier written into the file's comment tag.

    Apple Music has no notion of "the file I imported last time" once it copies
    the file into its own media folder, so this doubles as the dedupe key when
    re-running the import. Multi-part videos get ?p=N so parts stay distinct.
    """
    if record.page > 1:
        return f"{record.source_url}?p={record.page}"
    return record.source_url


def playlist_entries(out_dir: Path, records: list[TrackRecord]) -> list[PlaylistEntry]:
    return [
        PlaylistEntry(path=out_dir / record.file, artist=record.artist,
                      title=record.title, duration=record.duration,
                      library_key=library_key(record))
        for record in records if (out_dir / record.file).exists()
    ]


def rebuild_playlist(out_dir: Path, records: list[TrackRecord],
                     album: str) -> Path:
    entries = playlist_entries(out_dir, records)
    return write_m3u8(entries, out_dir / PLAYLIST_FILENAME, relative_to=out_dir)


def track_filename(index: int, artist: str, title: str) -> str:
    """`01 - 周杰伦 - 一路向北.m4a`; numbering keeps car head-units in order."""
    stem = titles.safe_filename(f"{index:02d} - {artist} - {title}")
    return f"{stem}.m4a"


# ------------------------------------------------------------------ enumeration

def resolve_by_name(client: BiliClient, name: str, mid: int | None) -> int:
    """Find a favorites folder by its title and return its media_id.

    Needed because people know their folder as "AI 音乐", not as 987654321.
    Listing folders requires knowing whose they are, so either --mid is given or
    the session is logged in.
    """
    owner = mid or client.whoami().get("mid")
    if not owner:
        raise SystemExit(
            f"cannot look up the folder named {name!r} without knowing whose it is.\n"
            f"Either pass --mid <numeric user id from space.bilibili.com/<mid>>, "
            f"or supply cookies with --browser chrome so your own folders can be listed."
        )

    folders = client.list_folders(int(owner))
    if not folders:
        # Verified 2026-08-13: the folder-listing endpoint answers code 0 with a
        # null payload for anonymous callers, even when the folders themselves
        # are public and readable by id. So an empty list means "not logged in",
        # not "this user has no folders".
        raise SystemExit(
            f"Bilibili does not list folders for anonymous callers, so the name "
            f"{name!r} cannot be resolved.\n"
            f"Either:\n"
            f"  - pass cookies:  bilimusic --browser chrome sync {name!r}\n"
            f"  - or use the folder URL / id directly, which needs no login:\n"
            f"    https://space.bilibili.com/{owner}/favlist?fid=<id>"
        )

    wanted = name.strip().casefold()
    exact = [f for f in folders if (f.get("title") or "").strip().casefold() == wanted]
    partial = [f for f in folders if wanted in (f.get("title") or "").casefold()]
    matches = exact or partial

    if not matches:
        available = "\n".join(f"   {f['id']:>14}  {f.get('title')}" for f in folders)
        raise SystemExit(f"no folder matching {name!r}. Available:\n{available}")
    if len(matches) > 1:
        ambiguous = "\n".join(f"   {f['id']:>14}  {f.get('title')}" for f in matches)
        raise SystemExit(f"{name!r} matches several folders — pass the id instead:\n"
                         f"{ambiguous}")
    return int(matches[0]["id"])


def enumerate_media(client: BiliClient, source: str,
                    mid: int | None = None) -> tuple[list[Media], str]:
    """Resolve a user-supplied source into a list of videos plus a default album.

    `source` may be a URL, a numeric id, a BV id, or a favorites folder *name*.
    """
    try:
        kind, ids = parse_source(source)
    except ValueError:
        # Not a URL or id — treat it as a folder name.
        kind, ids = "favorites", {"media_id": resolve_by_name(client, source, mid)}

    if kind == "favorites":
        media_id = ids["media_id"]
        info = client.folder_info(media_id)
        album = (info.get("title") or f"收藏夹 {media_id}").strip()
        return list(client.favorites(media_id)), album

    if kind == "collection":
        items = list(client.collection(ids["mid"], ids["season_id"]))
        return items, f"合集 {ids['season_id']}"

    if kind == "series":
        items = list(client.series(ids["mid"], ids["series_id"]))
        return items, f"系列 {ids['series_id']}"

    if kind == "video":
        bvid = str(ids["bvid"])
        detail = client.video_detail(bvid)
        owner = detail.get("owner") or {}
        media = Media(
            bvid=bvid, aid=int(detail.get("aid") or 0),
            title=(detail.get("title") or "").strip(),
            uploader=(owner.get("name") or "").strip(),
            cover=detail.get("pic") or "",
            duration=int(detail.get("duration") or 0),
            pages=len(detail.get("pages") or [1]), available=True,
        )
        return [media], media.title

    raise SystemExit(f"unsupported source kind: {kind}")


# ------------------------------------------------------------------- sync command

def command_sync(args: argparse.Namespace) -> int:
    cookies = load_cookies(args.cookies, args.browser)
    client = BiliClient(cookies=cookies, request_delay=args.delay)

    account = client.whoami()
    if account["is_login"]:
        log(f"logged in as {account['uname']} (大会员: {'yes' if account['vip'] else 'no'})")
    else:
        log("anonymous session — public folders only, max audio quality 30280 (~170kbps)")

    # Fail on a bad --target before spending minutes downloading.
    chosen_targets = targets.resolve(args.target)

    media_list, default_album = enumerate_media(client, args.source, args.mid)
    album = args.album or default_album

    out_dir = Path(args.out).expanduser() if args.out else library_root() / titles.safe_filename(album)
    out_dir.mkdir(parents=True, exist_ok=True)
    cover_dir = out_dir / COVER_DIRNAME
    cover_dir.mkdir(exist_ok=True)

    log(f"source : {args.source}")
    log(f"album  : {album}")
    log(f"output : {out_dir}")

    unavailable = [m for m in media_list if not m.available]
    media_list = [m for m in media_list if m.available]
    if unavailable:
        log(f"skipping {len(unavailable)} deleted/private video(s): "
            + ", ".join(m.bvid for m in unavailable))

    if args.limit:
        media_list = media_list[: args.limit]
    log(f"{len(media_list)} video(s) to process\n")

    state = load_state(out_dir)
    records: dict[str, TrackRecord] = dict(state)
    index = 0
    failures: list[tuple[str, str]] = []

    for media in media_list:
        try:
            detail = client.video_detail(media.bvid)
        except (BiliError, Exception) as exc:  # noqa: BLE001 - report and continue
            failures.append((media.bvid, f"detail failed: {exc}"))
            log(f"  !! {media.bvid} {media.title}: {exc}")
            continue

        pages = detail.get("pages") or []
        uploader = media.uploader or ((detail.get("owner") or {}).get("name") or "")
        year = ""
        if detail.get("pubdate"):
            year = datetime.fromtimestamp(int(detail["pubdate"]), timezone.utc).strftime("%Y")

        for page in pages:
            index += 1
            cid = int(page.get("cid") or 0)
            key = f"{media.bvid}:{cid}"

            parsed = titles.parse(media.title, uploader)
            title_text = parsed.track
            # For a genuine multi-part video each part is its own track, so the
            # part name is more informative than a repeated video title.
            if len(pages) > 1:
                part_name = (page.get("part") or "").strip()
                part_parsed = titles.parse(part_name, uploader) if part_name else None
                if part_parsed and part_parsed.track:
                    title_text = part_parsed.track

            if key in records and not args.force:
                existing = out_dir / records[key].file
                if existing.exists():
                    log(f"  = [{index:02d}] {records[key].artist} - {records[key].title} (already have it)")
                    continue

            log(f"  + [{index:02d}] {parsed.artist} - {title_text}")
            if args.dry_run:
                continue

            try:
                streams = client.audio_streams(media.bvid, cid)
                best = audio_mod.pick_best(streams, allow_dolby=args.allow_dolby)
                offered = ", ".join(f"{s.kbps}k" for s in sorted(streams, key=lambda s: s.bandwidth))
                log(f"       streams: {offered} -> taking {best.kbps}k ({best.codec})")

                filename = track_filename(index, parsed.artist, title_text)
                result = audio_mod.download(
                    best, out_dir / filename, referer=media.source_url,
                    expected_duration=int(page.get("duration") or media.duration or 0),
                )
            except Exception as exc:  # noqa: BLE001 - one bad video must not stop the run
                failures.append((media.bvid, str(exc)))
                log(f"       !! {exc}")
                continue

            cover_path = None
            cover_source = media.cover or detail.get("pic") or ""
            if cover_source:
                cover_path = tagging.fetch_cover(
                    cover_source, cover_dir / f"{media.bvid}_{cid}.jpg"
                )

            record = TrackRecord(
                key=key, bvid=media.bvid, cid=cid, page=int(page.get("page") or 1),
                artist=parsed.artist, title=title_text, album=album,
                file=filename, review="" if parsed.confident else "yes",
                artist_src="title" if parsed.artist_from_title else "uploader",
                kbps=result.kbps, codec=result.codec, duration=int(result.duration),
                bili_title=media.title, uploader=uploader,
                source_url=media.source_url,
                cover=str(cover_path.relative_to(out_dir)) if cover_path else "",
                year=year,
            )
            records[key] = record

            tagging.apply(result.path, tagging.TrackTags(
                title=record.title, artist=record.artist, album=album,
                album_artist=album, track_number=index, track_total=len(media_list),
                year=year, comment=library_key(record),
            ), cover=cover_path)

            time.sleep(args.delay)

    ordered = list(records.values())
    save_state(out_dir, records, album, args.source)
    tsv_path = write_tsv(out_dir, ordered)
    playlist_path = rebuild_playlist(out_dir, ordered, album)

    log("")
    log(f"tracks   : {len([r for r in ordered if (out_dir / r.file).exists()])}")
    log(f"playlist : {playlist_path}")
    log(f"review   : {tsv_path}")

    needs_review = [r for r in ordered if r.review == "yes"]
    if needs_review:
        log(f"\n{len(needs_review)} title(s) the parser was unsure about — "
            f"fix artist/title in {TSV_FILENAME} then run `bilimusic retag`:")
        for record in needs_review:
            log(f"   {record.artist} - {record.title}    <- {record.bili_title}")

    if failures:
        log(f"\n{len(failures)} failure(s):")
        for bvid, reason in failures:
            log(f"   {bvid}: {reason}")

    if not args.dry_run:
        run_targets(chosen_targets, out_dir, ordered, album, playlist_path)
        # Targets stamp imported_at on each record; persist it so the next run
        # knows what the music app already has.
        save_state(out_dir, records, album, args.source)

    return 1 if failures else 0


# ------------------------------------------------------------ retag / import

def command_retag(args: argparse.Namespace) -> int:
    """Re-read tracks.tsv, rename files to match, rewrite tags and the playlist."""
    out_dir = Path(args.out).expanduser()
    tsv_path = out_dir / TSV_FILENAME
    if not tsv_path.exists():
        raise SystemExit(f"no {TSV_FILENAME} in {out_dir}")

    state = load_state(out_dir)
    with tsv_path.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle, delimiter="\t"))

    album = rows[0]["album"] if rows else ""
    changed = 0
    for index, row in enumerate(rows, start=1):
        key = row["key"]
        record = state.get(key)
        if not record:
            log(f"  ?? {key} is in the TSV but not in state.json — skipped")
            continue

        old_path = out_dir / record.file
        record.artist = row["artist"].strip() or record.artist
        record.title = row["title"].strip() or record.title
        record.album = row["album"].strip() or record.album
        record.review = ""

        new_name = track_filename(index, record.artist, record.title)
        new_path = out_dir / new_name
        if old_path.exists() and old_path != new_path:
            old_path.rename(new_path)
        record.file = new_name

        if new_path.exists():
            cover = out_dir / record.cover if record.cover else None
            tagging.apply(new_path, tagging.TrackTags(
                title=record.title, artist=record.artist, album=record.album,
                album_artist=record.album, track_number=index,
                track_total=len(rows), year=record.year,
                comment=library_key(record),
            ), cover=cover if cover and cover.exists() else None)
            changed += 1

    ordered = list(state.values())
    save_state(out_dir, state, album, "retag")
    write_tsv(out_dir, ordered)
    playlist_path = rebuild_playlist(out_dir, ordered, album)
    log(f"retagged {changed} file(s); playlist rewritten at {playlist_path}")

    if args.target:
        run_targets(targets.resolve(args.target), out_dir, ordered, album,
                    playlist_path)
        save_state(out_dir, state, album, "retag")
    return 0


def command_import(args: argparse.Namespace) -> int:
    """Deliver an already-synced folder to one or more music apps."""
    out_dir = Path(args.out).expanduser()
    state = load_state(out_dir)
    if not state:
        raise SystemExit(f"no {STATE_FILENAME} in {out_dir} — run `bilimusic sync` first")
    payload = json.loads((out_dir / STATE_FILENAME).read_text(encoding="utf-8"))
    album = args.album or payload.get("album") or out_dir.name
    records = list(state.values())
    if args.force:
        # Re-deliver everything, duplicates and all.
        for record in records:
            record.imported_at = ""
    run_targets(targets.resolve(args.target), out_dir, records, album,
                out_dir / PLAYLIST_FILENAME)
    save_state(out_dir, state, album, payload.get("source", "import"))
    return 0


def command_folders(args: argparse.Namespace) -> int:
    client = BiliClient(cookies=load_cookies(args.cookies, args.browser))
    for folder in client.list_folders(args.mid):
        log(f"{folder['id']:>14}  {folder.get('media_count', 0):>4} 个  {folder.get('title')}")
    return 0


def command_info(args: argparse.Namespace) -> int:
    client = BiliClient(cookies=load_cookies(args.cookies, args.browser))
    account = client.whoami()
    log(json.dumps(account, ensure_ascii=False, indent=2))
    return 0


# ----------------------------------------------------------------------- parser

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bilimusic",
        description="Download a Bilibili favorites folder as a tagged Apple Music playlist.",
    )
    parser.add_argument("--cookies", help="Netscape cookies.txt exported from a browser")
    parser.add_argument("--browser", help="read bilibili cookies straight from a browser profile, e.g. chrome")
    sub = parser.add_subparsers(dest="command", required=True)

    sync = sub.add_parser("sync", help="download, tag and build the playlist")
    sync.add_argument("source", help="favorites URL / fid, collection URL, series URL, or a BV id")
    sync.add_argument("--out", help="output directory (default ~/Music/BiliMusic/<album>)")
    sync.add_argument("--album", help="album name; defaults to the folder's own title")
    sync.add_argument("--limit", type=int, help="only process the first N videos")
    sync.add_argument("--force", action="store_true", help="re-download tracks already present")
    sync.add_argument("--dry-run", action="store_true", help="show what would happen, download nothing")
    sync.add_argument("--allow-dolby", action="store_true",
                      help="accept Dolby EC-3 audio (Apple Music will not upload it)")
    sync.add_argument("--target", default="apple-music",
                      help="where to deliver: apple-music, netease, qq-music, folder "
                           "(comma-separate for several; default apple-music)")
    sync.add_argument("--mid", type=int,
                      help="owner's numeric user id, needed when the source is a "
                           "folder NAME rather than a URL")
    sync.add_argument("--delay", type=float, default=0.8,
                      help="seconds between API calls (default 0.8; lower risks rate limiting)")
    sync.set_defaults(func=command_sync)

    retag = sub.add_parser("retag", help="re-apply hand-edited tracks.tsv")
    retag.add_argument("--out", required=True, help="the directory holding tracks.tsv")
    retag.add_argument("--target",
                       help="re-deliver to these targets after retagging")
    retag.set_defaults(func=command_retag)

    imp = sub.add_parser("import", help="push an already-synced folder into Apple Music")
    imp.add_argument("--out", required=True)
    imp.add_argument("--album", help="playlist name (defaults to the synced album)")
    imp.add_argument("--target", default="apple-music",
                     help="apple-music, netease, qq-music, folder (comma-separated)")
    imp.add_argument("--force", action="store_true",
                     help="re-deliver tracks already handed over (may create duplicates)")
    imp.set_defaults(func=command_import)

    folders = sub.add_parser("folders", help="list a user's favorites folders")
    folders.add_argument("mid", type=int, help="the numeric user id in space.bilibili.com/<mid>")
    folders.set_defaults(func=command_folders)

    info = sub.add_parser("info", help="report whether the session is logged in")
    info.set_defaults(func=command_info)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except KeyboardInterrupt:
        log("\ninterrupted")
        return 130


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())

"""Minimal Bilibili web-API client.

Why this exists instead of just calling yt-dlp: as of 2026-08 yt-dlp's bilibili
extractor gets HTTP 412 (risk control) from the `playurl` endpoint on this
machine, while a hand-rolled request with a warmed session + WBI signature
succeeds. Talking to the API directly also lets us see every audio bitrate the
server offers, so we can deliberately pick the highest one.

Only the handful of endpoints we actually need are implemented:
  - warm-up / buvid acquisition
  - WBI key derivation and request signing
  - favorites folder listing and enumeration
  - collection (合集) and series (系列) enumeration
  - video detail (pages / 分P)
  - playurl (DASH audio stream URLs)
"""

from __future__ import annotations

import hashlib
import time
import urllib.parse
from dataclasses import dataclass, field
from typing import Any, Iterator

import requests

# Chrome on macOS. Bilibili's risk control rejects obviously-scripted clients,
# and its CDN validates the Referer header on media URLs.
USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/136.0.0.0 Safari/537.36"
)

# Byte-shuffle table used to derive the WBI "mixin key" from the two key halves
# advertised by the /x/web-interface/nav endpoint. This constant is fixed by
# Bilibili's frontend bundle; it has been stable for years.
_MIXIN_KEY_ENC_TAB = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
    37, 48, 7, 16, 24, 55, 40, 61, 26, 17, 0, 1, 60, 51, 30, 4,
    22, 25, 54, 21, 56, 59, 6, 63, 57, 62, 11, 36, 20, 34, 44, 52,
]

# Characters Bilibili's own signing code strips from parameter values before
# hashing. Signing with them left in produces a w_rid the server rejects.
_WBI_STRIP = {ord(c): None for c in "!'()*"}

API = "https://api.bilibili.com"


class BiliError(RuntimeError):
    """Raised when the API answers with a non-zero business code."""


@dataclass
class Media:
    """One entry in a favorites folder / collection — i.e. one source video."""

    bvid: str
    aid: int
    title: str
    uploader: str
    cover: str
    duration: int          # seconds, as reported by the listing endpoint
    pages: int             # number of 分P; >1 means several tracks in one video
    available: bool        # False for videos deleted or made private upstream
    source_url: str = ""

    def __post_init__(self) -> None:
        if not self.source_url:
            self.source_url = f"https://www.bilibili.com/video/{self.bvid}"


@dataclass
class AudioStream:
    """A single DASH audio representation offered for a video."""

    quality_id: int
    codec: str
    bandwidth: int         # bits per second
    url: str
    backup_urls: list[str] = field(default_factory=list)

    @property
    def kbps(self) -> int:
        return self.bandwidth // 1000

    @property
    def is_lossless(self) -> bool:
        """FLAC (Hi-Res, quality 30251) needs transcoding to ALAC for Apple."""
        return "flac" in self.codec.lower() or self.quality_id == 30251

    @property
    def is_dolby(self) -> bool:
        """Dolby Atmos / EC-3 (30250) — Apple Music's library upload rejects it."""
        return "ec-3" in self.codec.lower() or self.quality_id == 30250


class BiliClient:
    """Stateful client. Construct once and reuse — the session holds buvid cookies."""

    def __init__(self, cookies: dict[str, str] | None = None, request_delay: float = 0.7):
        self.session = requests.Session()
        self.session.headers.update({
            "User-Agent": USER_AGENT,
            "Referer": "https://www.bilibili.com/",
            "Origin": "https://www.bilibili.com",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        })
        if cookies:
            for name, value in cookies.items():
                self.session.cookies.set(name, value, domain=".bilibili.com")
        self._mixin_key: str | None = None
        self._request_delay = request_delay
        self._last_request = 0.0
        self._warmed = False

    # ---------------------------------------------------------------- plumbing

    def _throttle(self) -> None:
        """Space out requests. Bilibili trips risk control on rapid bursts."""
        elapsed = time.monotonic() - self._last_request
        if elapsed < self._request_delay:
            time.sleep(self._request_delay - elapsed)
        self._last_request = time.monotonic()

    def _warm_up(self) -> None:
        """Visit the homepage once so the server hands us buvid3 / b_nut cookies.

        Without these, protected endpoints answer 412 Precondition Failed.
        """
        if self._warmed:
            return
        self._throttle()
        self.session.get("https://www.bilibili.com/", timeout=20)
        self._warmed = True

    def _get(self, path: str, params: dict[str, Any] | None = None,
             referer: str | None = None) -> dict[str, Any]:
        self._warm_up()
        self._throttle()
        headers = {"Referer": referer} if referer else None
        resp = self.session.get(f"{API}{path}", params=params or {},
                                headers=headers, timeout=25)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") != 0:
            raise BiliError(f"{path} -> code={payload.get('code')} "
                            f"message={payload.get('message')!r}")
        return payload.get("data") or {}

    # -------------------------------------------------------------- WBI signing

    def _get_mixin_key(self) -> str:
        """Derive the signing key from the two image names in the nav response.

        Works for anonymous sessions too — nav returns wbi_img without login.
        """
        if self._mixin_key:
            return self._mixin_key
        self._warm_up()
        self._throttle()
        nav = self.session.get(f"{API}/x/web-interface/nav", timeout=20).json()
        wbi = (nav.get("data") or {}).get("wbi_img") or {}
        img_url, sub_url = wbi.get("img_url", ""), wbi.get("sub_url", "")
        if not img_url or not sub_url:
            raise BiliError("could not read wbi keys from /x/web-interface/nav")
        stem = lambda u: u.rsplit("/", 1)[-1].split(".")[0]  # noqa: E731
        raw = stem(img_url) + stem(sub_url)
        self._mixin_key = "".join(raw[i] for i in _MIXIN_KEY_ENC_TAB)[:32]
        return self._mixin_key

    def _sign(self, params: dict[str, Any]) -> dict[str, Any]:
        """Add `wts` and `w_rid` so a WBI-protected endpoint accepts the request."""
        signed = dict(params)
        signed["wts"] = int(time.time())
        query = urllib.parse.urlencode(
            [(k, str(v).translate(_WBI_STRIP)) for k, v in sorted(signed.items())]
        )
        signed["w_rid"] = hashlib.md5(
            (query + self._get_mixin_key()).encode()
        ).hexdigest()
        return signed

    # ------------------------------------------------------------------ account

    def whoami(self) -> dict[str, Any]:
        """Return {'is_login', 'mid', 'uname', 'vip'}. Works logged out."""
        self._warm_up()
        self._throttle()
        data = (self.session.get(f"{API}/x/web-interface/nav", timeout=20)
                .json().get("data") or {})
        return {
            "is_login": bool(data.get("isLogin")),
            "mid": data.get("mid"),
            "uname": data.get("uname"),
            "vip": bool((data.get("vipStatus") or 0)),
        }

    # ---------------------------------------------------------------- favorites

    def list_folders(self, mid: int) -> list[dict[str, Any]]:
        """List the favorites folders a user created. Public folders only when
        called anonymously."""
        data = self._get("/x/v3/fav/folder/created/list-all", {"up_mid": mid})
        return data.get("list") or []

    def folder_info(self, media_id: int) -> dict[str, Any]:
        """Metadata for a single favorites folder (title, media_count, ...)."""
        return self._get("/x/v3/fav/folder/info", {"media_id": media_id})

    def favorites(self, media_id: int) -> Iterator[Media]:
        """Yield every video in a favorites folder, oldest-favorited last.

        The endpoint caps page size at 20, so this pages until has_more is false.
        """
        referer = f"https://space.bilibili.com/?fid={media_id}"
        page = 1
        while True:
            data = self._get("/x/v3/fav/resource/list", {
                "media_id": media_id, "pn": page, "ps": 20,
                "order": "mtime", "type": 0, "tid": 0, "platform": "web",
            }, referer=referer)
            for item in data.get("medias") or []:
                # type 2 == ordinary video. Other types (audio, article,
                # season) are not tracks we can download this way.
                if item.get("type") != 2:
                    continue
                upper = item.get("upper") or {}
                yield Media(
                    bvid=item.get("bvid", ""),
                    aid=int(item.get("id") or 0),
                    title=(item.get("title") or "").strip(),
                    uploader=(upper.get("name") or "").strip(),
                    cover=item.get("cover") or "",
                    duration=int(item.get("duration") or 0),
                    pages=int(item.get("page") or 1),
                    # attr != 0 means the source video was deleted or hidden.
                    available=int(item.get("attr") or 0) == 0,
                )
            if not data.get("has_more"):
                return
            page += 1

    # ------------------------------------------------- collections and series

    def collection(self, mid: int, season_id: int) -> Iterator[Media]:
        """Yield videos from a 合集 (space.bilibili.com/.../collectiondetail?sid=)."""
        page = 1
        while True:
            data = self._get("/x/polymer/web-space/seasons_archives_list", {
                "mid": mid, "season_id": season_id,
                "sort_reverse": "false", "page_num": page, "page_size": 30,
            }, referer=f"https://space.bilibili.com/{mid}/")
            archives = data.get("archives") or []
            for item in archives:
                yield Media(
                    bvid=item.get("bvid", ""),
                    aid=int(item.get("aid") or 0),
                    title=(item.get("title") or "").strip(),
                    uploader="",  # not present here; filled in from video detail
                    cover=item.get("pic") or "",
                    duration=int(item.get("duration") or 0),
                    pages=1,
                    available=True,
                )
            meta = data.get("page") or {}
            if page * int(meta.get("page_size") or 30) >= int(meta.get("total") or 0):
                return
            page += 1

    def series(self, mid: int, series_id: int) -> Iterator[Media]:
        """Yield videos from a 系列 (space.bilibili.com/.../seriesdetail?sid=)."""
        page = 1
        while True:
            data = self._get("/x/series/archives", {
                "mid": mid, "series_id": series_id,
                "only_normal": "true", "sort": "desc", "pn": page, "ps": 30,
            }, referer=f"https://space.bilibili.com/{mid}/")
            for item in data.get("archives") or []:
                yield Media(
                    bvid=item.get("bvid", ""),
                    aid=int(item.get("aid") or 0),
                    title=(item.get("title") or "").strip(),
                    uploader="",
                    cover=item.get("pic") or "",
                    duration=int(item.get("duration") or 0),
                    pages=1,
                    available=True,
                )
            meta = data.get("page") or {}
            if page * int(meta.get("ps") or 30) >= int(meta.get("total") or 0):
                return
            page += 1

    # -------------------------------------------------------------- video detail

    def video_detail(self, bvid: str) -> dict[str, Any]:
        """Full video record, including the `pages` array for multi-part videos."""
        return self._get("/x/web-interface/view", {"bvid": bvid},
                         referer=f"https://www.bilibili.com/video/{bvid}")

    def audio_streams(self, bvid: str, cid: int) -> list[AudioStream]:
        """Every audio representation the server offers for one video part.

        fnval=4048 requests DASH plus the Hi-Res and Dolby extensions; the
        server simply omits those keys when the video has no such track (or
        when the account lacks the 大会员 entitlement to receive them).
        """
        params = self._sign({
            "bvid": bvid, "cid": cid, "qn": 0, "fnval": 4048, "fnver": 0,
            "fourk": 1, "platform": "pc", "web_location": "1315873",
        })
        data = self._get("/x/player/wbi/playurl", params,
                         referer=f"https://www.bilibili.com/video/{bvid}")
        dash = data.get("dash") or {}
        streams: list[AudioStream] = []

        def add(entry: dict[str, Any] | None) -> None:
            if not entry or not entry.get("baseUrl"):
                return
            streams.append(AudioStream(
                quality_id=int(entry.get("id") or 0),
                codec=entry.get("codecs") or "",
                bandwidth=int(entry.get("bandwidth") or 0),
                url=entry["baseUrl"],
                backup_urls=list(entry.get("backupUrl") or []),
            ))

        for entry in dash.get("audio") or []:
            add(entry)
        # Hi-Res: dash.flac.audio, present only for videos that actually have
        # a lossless track and only for entitled accounts.
        flac = dash.get("flac") or {}
        add(flac.get("audio"))
        # Dolby: dash.dolby.audio is a list.
        dolby = dash.get("dolby") or {}
        for entry in dolby.get("audio") or []:
            add(entry)
        return streams


def parse_source(url_or_id: str) -> tuple[str, dict[str, int]]:
    """Work out what the user pointed us at.

    Accepts a full space.bilibili.com URL, a bare favorites id, or a BV id.
    Returns (kind, ids) where kind is one of: favorites, collection, series,
    video.
    """
    text = url_or_id.strip()

    if text.upper().startswith("BV") and "/" not in text:
        return "video", {"bvid": text}                      # type: ignore[dict-item]

    if text.isdigit():
        return "favorites", {"media_id": int(text)}

    parsed = urllib.parse.urlparse(text)
    query = urllib.parse.parse_qs(parsed.query)
    path = parsed.path

    def qint(*names: str) -> int | None:
        for name in names:
            if name in query:
                try:
                    return int(query[name][0])
                except ValueError:
                    return None
        return None

    # /video/BVxxxx
    if "/video/" in path:
        bvid = path.split("/video/", 1)[1].strip("/").split("/")[0]
        return "video", {"bvid": bvid}                      # type: ignore[dict-item]

    # space.bilibili.com/<mid>/... — the owner id is the first path segment
    mid = None
    segments = [s for s in path.split("/") if s]
    for segment in segments:
        if segment.isdigit():
            mid = int(segment)
            break

    if "favlist" in path or "fid" in query:
        media_id = qint("fid", "media_id")
        if media_id:
            return "favorites", {"media_id": media_id}

    if "collectiondetail" in path:
        sid = qint("sid", "season_id")
        if mid and sid:
            return "collection", {"mid": mid, "season_id": sid}

    if "seriesdetail" in path:
        sid = qint("sid", "series_id")
        if mid and sid:
            return "series", {"mid": mid, "series_id": sid}

    # medialist/detail/ml<media_id>
    if "/medialist/detail/ml" in path:
        return "favorites", {"media_id": int(path.split("ml", 1)[1].strip("/"))}

    raise ValueError(f"could not tell what {url_or_id!r} points at")

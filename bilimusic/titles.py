"""Turn a messy Bilibili video title into (artist, track).

Bilibili titles for AI-cover music are decorated rather than structured, e.g.

    【摇滚现场】下雨天-Suno Hi-Res音质
    周杰伦《一路向北》CITYPOP蒸汽波COVER迷幻波
    [SUNO V5] 我落泪情绪零碎 Neo soul Cover (原唱: 周杰伦)
    【Suno ai】温岚-夏天的风（但是citypop&funk风味版）

The rules below were derived from real titles, not invented. They are
deliberately conservative: anything the parser is unsure about keeps the
cleaned title as the track name and falls back to the uploader as artist. The
CLI then writes a `tracks.tsv` review file so the handful of misses can be
corrected by hand and re-applied with `bilimusic retag`.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass

# Words that describe how a cover was made rather than what the song is.
# Used both to drop trailing decoration and to decide which side of a
# "A - B" split is the song and which is the arrangement blurb.
STYLE_WORDS = {
    # tooling / provenance
    "suno", "ai", "aigc", "udio", "mureka", "v3", "v4", "v5", "v5.5", "v6",
    # audio-quality bragging
    "hires", "hi-res", "无损", "音质", "高音质", "母带", "重制", "修复",
    # genre and arrangement
    "citypop", "city pop", "funk", "soul", "neo soul", "neosoul", "r&b", "rnb",
    "jazz", "爵士", "布鲁斯", "blues", "摇滚", "rock", "金属", "metal", "民谣",
    "folk", "说唱", "rap", "嘻哈", "hiphop", "hip hop", "电子", "edm", "house",
    "disco", "蒸汽波", "vaporwave", "迷幻", "lofi", "lo-fi", "bossa", "reggae",
    "福音", "gospel", "古风", "国风", "交响", "钢琴", "piano", "acoustic",
    "unplugged", "现场", "live", "翻唱", "cover", "remix", "mashup", "改编",
    "reimagined", "reimagine", "版本", "填词", "风味", "风格", "编曲", "伴奏",
    "女声", "男声", "对唱", "合唱", "双人", "neo",
    # compilation markers — a mixtape video is not a single song
    "playlist", "歌单", "合集", "精选", "串烧", "混音", "合辑",
    # generic decoration
    "完整版", "优化版", "增强版", "加长版", "官方", "首发", "原创", "demo",
    "试听", "全网", "神级", "封神", "破防", "泪目", "一整个", "绝了",
}

def _has_cjk(text: str) -> bool:
    return any("一" <= ch <= "鿿" for ch in text)


# Which style words may be matched as a substring rather than an exact token.
# Two CJK characters already carry a whole word ("福音", "现场"), but a two- or
# three-letter latin token ("ai", "v5", "neo") shows up inside ordinary words
# and would cause false positives, so those are matched exactly only.
_SUBSTRING_STYLE_WORDS = frozenset(
    w for w in STYLE_WORDS if (len(w) >= 2 if _has_cjk(w) else len(w) >= 4)
)

# Inner words that make an 【AI...】 tag a genre label rather than a voice model.
# 【AI孙燕姿】 names a singer; 【AI音乐】 does not.
_AI_TAG_GENERIC = frozenset({
    "音乐", "歌曲", "翻唱", "作曲", "编曲", "生成", "创作", "填词", "歌手",
    "唱见", "翻唱版", "music", "song", "cover", "版", "梗", "神曲",
})

# Bracket pairs that wrap decorative tags. Content inside these is dropped
# unless it looks like an artist name (see _artist_from_tag).
_TAG_BRACKETS = [("【", "】"), ("[", "]"), ("〔", "〕"), ("〖", "〗"), ("{", "}")]

# Bracket pairs that usually wrap a parenthetical aside.
_PAREN_BRACKETS = [("（", "）"), ("(", ")")]

# 《》 and 「」 are near-unambiguous song-title markers in Chinese titles.
_TITLE_BRACKETS = [("《", "》"), ("「", "」"), ("『", "』")]

_SEPARATORS = ["--", "—", "–", "－", "|", "｜", " - ", "-", "/", "、"]

# "(原唱: 周杰伦)" / "（原唱：李荣浩）" / "原唱 周杰伦"
_ORIGINAL_ARTIST_RE = re.compile(
    r"[（(\[【]?\s*(?:原唱|原曲|原作|original)\s*[:：]?\s*([^）)\]】,，/|]+?)\s*[）)\]】]?(?=$|[\s，,、|/])"
)

# "【AI孙燕姿】" / "[AI-周深]" — the tag itself names the voice model.
_AI_VOICE_RE = re.compile(r"^AI[\s\-_·]*(.{1,8})$", re.IGNORECASE)

# "爱要坦荡荡但是R&B" / "《坏女孩》，但是英文填词" — everything from 但是 on
# is a description of the arrangement.
_BUT_RE = re.compile(r"^(.+?)[，,]?\s*但是.+$")

_HASHTAG_RE = re.compile(r"#[^#\s]+")

_FILENAME_BAD = re.compile(r'[/\\:*?"<>|\x00-\x1f]')


@dataclass
class ParsedTitle:
    artist: str
    track: str
    confident: bool           # False -> worth a human glance in tracks.tsv
    artist_from_title: bool = False  # False -> artist fell back to the uploader


def _normalize(text: str) -> str:
    """Unify width/whitespace without destroying CJK characters."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("　", " ")
    return re.sub(r"\s+", " ", text).strip()


def _is_style_noise(fragment: str) -> bool:
    """True when a fragment is arrangement/quality decoration, not a song name."""
    stripped = _normalize(fragment).strip(" -_·、,，.。!！")
    if not stripped:
        return True
    lowered = stripped.lower()
    if lowered in STYLE_WORDS:
        return True
    # A fragment counts as noise when style vocabulary covers most of it. The
    # 0.4 threshold catches "黑人福音跳楼版" (福音 + 版) without swallowing a
    # real song title that happens to contain one common word.
    hits = sum(len(word) for word in _SUBSTRING_STYLE_WORDS if word in lowered)
    if hits and hits / max(len(lowered), 1) >= 0.4:
        return True
    # Trailing "…版" with any style word present, e.g. "citypop&funk风味版".
    if stripped.endswith("版") and any(w in lowered for w in _SUBSTRING_STYLE_WORDS):
        return True
    return False


def _artist_from_tag(tag: str) -> str | None:
    """Recover an artist from a bracket tag like 【AI孙燕姿】; None if it's noise."""
    inner = _normalize(tag)
    match = _AI_VOICE_RE.match(inner)
    if match:
        candidate = match.group(1).strip(" -_·")
        # "AI音乐" / "AI翻唱" name the genre, not a singer.
        if not candidate or candidate.lower() in _AI_TAG_GENERIC:
            return None
        # A voice model is a name: no digits, no punctuation runs.
        if any(ch.isdigit() for ch in candidate):
            return None
        if not _is_style_noise(candidate):
            return candidate
    return None


def _split_brackets(text: str, pairs: list[tuple[str, str]]) -> tuple[str, list[str]]:
    """Remove every `pairs` bracket group, returning (remainder, contents)."""
    contents: list[str] = []
    result = text
    for open_ch, close_ch in pairs:
        pattern = re.compile(
            re.escape(open_ch) + r"([^" + re.escape(open_ch + close_ch) + r"]*)"
            + re.escape(close_ch)
        )
        while True:
            match = pattern.search(result)
            if not match:
                break
            contents.append(match.group(1))
            result = result[:match.start()] + " " + result[match.end():]
    return result, contents


def _strip_style_tail(text: str) -> str:
    """Drop trailing arrangement blurbs: '下雨天-Suno Hi-Res音质' -> '下雨天'."""
    result = _normalize(text)
    changed = True
    while changed and result:
        changed = False
        for sep in _SEPARATORS:
            if sep in result:
                head, _, tail = result.rpartition(sep)
                if head.strip() and _is_style_noise(tail):
                    result, changed = head.strip(), True
                    break
        if changed:
            continue
        # Also peel space-separated trailing style words:
        # "我落泪情绪零碎 Neo soul Cover" -> "我落泪情绪零碎"
        parts = result.split(" ")
        while len(parts) > 1 and _is_style_noise(parts[-1]):
            parts.pop()
            changed = True
        result = " ".join(parts).strip()
    return result.strip(" -_·、,，")


def parse(title: str, uploader: str = "") -> ParsedTitle:
    """Best-effort (artist, track) for one Bilibili title."""
    text = _normalize(title)
    artist_candidates: list[str] = []
    confident = True

    # 1. Explicit "原唱: X" wins over everything else.
    original = _ORIGINAL_ARTIST_RE.search(text)
    if original:
        artist_candidates.append(_normalize(original.group(1)))
        text = text[:original.start()] + " " + text[original.end():]

    # 2. Hashtags are discovery spam, never part of the song name.
    if _HASHTAG_RE.search(text):
        text = _HASHTAG_RE.sub(" ", text)
        confident = False  # hashtag titles are rarely well-formed

    # 3. Decorative tags: 【摇滚现场】 / [SUNO V5]. Keep AI-voice names.
    text, tags = _split_brackets(text, _TAG_BRACKETS)
    for tag in tags:
        recovered = _artist_from_tag(tag)
        if recovered:
            artist_candidates.append(recovered)

    # 4. Parenthetical asides are arrangement notes once 原唱 has been taken out.
    text, _ = _split_brackets(text, _PAREN_BRACKETS)

    # 5. 《歌名》 is an explicit song-title marker.
    remainder, quoted = _split_brackets(text, _TITLE_BRACKETS)
    track = ""
    if quoted:
        track = _normalize(quoted[0])
        # Whatever sat immediately before 《》 is usually the original singer;
        # if that slot is empty, look at the token straight after.
        before, _, after = remainder.partition(" ")
        before = _normalize(before.replace(" ", " "))
        after = _normalize(after.replace(" ", " "))
        for side in (before, after.split(" ")[0] if after else ""):
            side = side.strip(" -_·、,，")
            if side and not _is_style_noise(side):
                artist_candidates.append(side)
                break
    else:
        text = _normalize(text.replace(" ", " "))

        # 6. "X但是<风格>" — the song is everything before 但是.
        but = _BUT_RE.match(text)
        if but:
            text = but.group(1).strip()

        text = _strip_style_tail(text)

        # 7. "温岚-夏天的风" vs "跳楼机-黑人福音跳楼版": if the right side is
        #    arrangement talk, _strip_style_tail already removed it above and
        #    nothing is left to split. Anything still holding a separator is
        #    therefore "artist - song".
        for sep in _SEPARATORS:
            if sep in text:
                left, _, right = text.partition(sep)
                left, right = left.strip(), right.strip()
                if left and right and not _is_style_noise(right):
                    if _is_style_noise(left):
                        # e.g. "Playlist ｜旧碟慢放" — the left side is a label,
                        # not a performer, so we learn nothing about the artist.
                        text, confident = right, False
                    elif len(left) <= 12:
                        # Artist names are short; a long left side is more
                        # likely to be the song with a subtitle after it.
                        artist_candidates.append(left)
                        text = right
                    else:
                        text = left
                    break
        track = text

    track = _strip_style_tail(track) or _normalize(title)
    artist = next((a for a in artist_candidates if a), "") or _normalize(uploader)

    # Falling back to the uploader is NOT a parse failure — for an AI cover the
    # uploader is a reasonable performer credit, and flagging every one of them
    # would bury the handful of titles that genuinely need a human. The caller
    # can still tell the two apart via `artist_from_title`.
    if track == _normalize(title):
        confident = False  # nothing was stripped, so nothing was really parsed

    return ParsedTitle(
        artist=artist.strip(),
        track=track.strip(),
        confident=confident,
        artist_from_title=bool(artist_candidates),
    )


def safe_filename(name: str, max_length: int = 120) -> str:
    """Make a string usable as a filename on macOS/APFS and in m3u playlists."""
    cleaned = _FILENAME_BAD.sub("_", _normalize(name))
    cleaned = cleaned.strip(" .")
    if len(cleaned) > max_length:
        cleaned = cleaned[:max_length].rstrip()
    return cleaned or "untitled"

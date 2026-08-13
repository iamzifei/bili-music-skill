"""Parser tests built from the real contents of the user's "AI 音乐" folder.

These 16 titles are the actual corpus the tool was designed against, so they
double as a regression suite: if a rule change breaks one of them, the tool got
worse on the data it exists to handle.
"""

from __future__ import annotations

import pytest

from bilimusic.titles import parse, safe_filename

# (title, uploader, expected_artist, expected_track)
# expected_artist == "" means "fall back to the uploader".
REAL_TITLES = [
    ("周杰伦《一路向北》CITYPOP蒸汽波COVER迷幻波",
     "Woopy小朱", "周杰伦", "一路向北"),
    ("【摇滚现场】你那么爱她-Suno Hi-Res音质",
     "Agroce", "Agroce", "你那么爱她"),
    ("【摇滚现场】下雨天-Suno Hi-Res音质",
     "Agroce", "Agroce", "下雨天"),
    ("【摇滚现场】嘉宾-Suno Hi-Res音质",
     "Agroce", "Agroce", "嘉宾"),
    ("徐良《坏女孩》，但是英文填词，R&B风格改编（优化版）",
     "寂寞的渲染_", "徐良", "坏女孩"),
    ("爱要坦荡荡但是R&B",
     "夏火ww", "夏火ww", "爱要坦荡荡"),
    ("[SUNO V5] 我落泪情绪零碎 Neo soul Cover (原唱: 周杰伦)",
     "天花板上吊着猫", "周杰伦", "我落泪情绪零碎"),
    ("【摇滚现场】下一个天亮-Suno Hi-Res音质",
     "Agroce", "Agroce", "下一个天亮"),
    ("【摇滚现场】心墙-Suno Hi-Res音质",
     "Agroce", "Agroce", "心墙"),
    ("[SUNO V5.5] 《我的滑板鞋》庞麦郎 80岁大爷全力演唱 畅想年轻时的模样 最后加入歌词改编 旋律说唱 摇就完事了",
     "八十万刁民总教头", "庞麦郎", "我的滑板鞋"),
    ("[SUNO V5] 李白 Neo Soul Reimagined （原唱：李荣浩）",
     "飞行莲花", "李荣浩", "李白"),
    ("【Suno ai】温岚-夏天的风（但是citypop&funk风味版）",
     "Lanzign子豪", "温岚", "夏天的风"),
    ("【SUNO V5】跳楼机-黑人福音跳楼版",
     "阿德托昆博带件衣服", "阿德托昆博带件衣服", "跳楼机"),
    ("【SUNO V5】在加纳共和国离婚-黑人福音Soul版",
     "阿德托昆博带件衣服", "阿德托昆博带件衣服", "在加纳共和国离婚"),
]


@pytest.mark.parametrize("title,uploader,artist,track", REAL_TITLES)
def test_real_titles(title: str, uploader: str, artist: str, track: str) -> None:
    result = parse(title, uploader)
    assert result.track == track
    assert result.artist == artist


@pytest.mark.parametrize("title,uploader,artist,track", REAL_TITLES)
def test_correctly_parsed_titles_are_not_flagged(
    title: str, uploader: str, artist: str, track: str
) -> None:
    """A correct parse must NOT ask for review.

    The first version flagged every title whose artist fell back to the
    uploader, which marked 10 of these 16 for review and made the review list
    useless. Falling back to the uploader is a valid default, not a failure.
    """
    assert parse(title, uploader).confident


@pytest.mark.parametrize("title,uploader,artist,track", REAL_TITLES)
def test_artist_source_is_reported(
    title: str, uploader: str, artist: str, track: str
) -> None:
    """artist_from_title must say where the artist came from."""
    result = parse(title, uploader)
    assert result.artist_from_title == (artist != uploader)


# Titles the parser is not expected to get right on its own. What matters is
# that it degrades gracefully AND marks itself unconfident, so the entry shows
# up in tracks.tsv for a human to fix.
AMBIGUOUS_TITLES = [
    # A mixtape video, not a single song.
    ("Playlist ｜旧碟慢放・经典R&B", "mondayawn"),
    # The song name only appears inside a hashtag.
    ("我可以申请参加歌手踢馆赛吗？ #我是歌手 #你要的全拿走 #胡彦斌 #李宗盛 #ai",
     "一包利群8807"),
]


@pytest.mark.parametrize("title,uploader", AMBIGUOUS_TITLES)
def test_ambiguous_titles_are_flagged(title: str, uploader: str) -> None:
    result = parse(title, uploader)
    assert not result.confident, "ambiguous title should be flagged for review"
    assert result.track, "even an unparsed title must yield some track name"
    assert result.artist, "artist must fall back to the uploader"


def test_ai_voice_tag_becomes_the_artist() -> None:
    # 【AI孙燕姿】 names the voice model, unlike 【AI音乐】 which is a genre tag.
    result = parse("【AI孙燕姿】发如雪", "某up主")
    assert result.artist == "孙燕姿"
    assert result.track == "发如雪"


def test_genre_tag_is_not_mistaken_for_an_artist() -> None:
    result = parse("【AI音乐】发如雪", "某up主")
    assert result.artist == "某up主"
    assert result.track == "发如雪"


def test_safe_filename_strips_path_separators() -> None:
    assert "/" not in safe_filename("AC/DC - Back in Black")
    assert safe_filename("   ") == "untitled"
    assert len(safe_filename("x" * 400)) <= 120

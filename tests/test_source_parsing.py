"""Tests for turning whatever the user pastes into a concrete source."""

from __future__ import annotations

import pytest

from bilimusic.bili import parse_source

FAVLIST_URL = "https://space.bilibili.com/12345678/favlist?fid=987654321&ftype=create"


def test_real_favlist_url() -> None:
    kind, ids = parse_source(FAVLIST_URL)
    assert kind == "favorites"
    assert ids["media_id"] == 987654321


def test_bare_favorites_id() -> None:
    assert parse_source("987654321") == ("favorites", {"media_id": 987654321})


def test_medialist_url() -> None:
    kind, ids = parse_source("https://www.bilibili.com/medialist/detail/ml987654321")
    assert kind == "favorites"
    assert ids["media_id"] == 987654321


def test_collection_url() -> None:
    kind, ids = parse_source(
        "https://space.bilibili.com/12345678/channel/collectiondetail?sid=12345"
    )
    assert kind == "collection"
    assert ids == {"mid": 12345678, "season_id": 12345}


def test_series_url() -> None:
    kind, ids = parse_source(
        "https://space.bilibili.com/12345678/channel/seriesdetail?sid=999"
    )
    assert kind == "series"
    assert ids == {"mid": 12345678, "series_id": 999}


def test_bare_bvid() -> None:
    assert parse_source("BV1dcui6DEDb") == ("video", {"bvid": "BV1dcui6DEDb"})


def test_video_url() -> None:
    kind, ids = parse_source("https://www.bilibili.com/video/BV1dcui6DEDb?p=2")
    assert kind == "video"
    assert ids["bvid"] == "BV1dcui6DEDb"


def test_unrecognised_source_raises() -> None:
    with pytest.raises(ValueError):
        parse_source("https://example.com/not-bilibili")

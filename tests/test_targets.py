"""Tests for target selection.

The important property is that a bad --target fails immediately, before the
tool spends minutes downloading audio it may not be able to deliver.
"""

from __future__ import annotations

import pytest

from bilimusic import targets


def test_default_target_is_apple_music() -> None:
    chosen = targets.resolve("apple-music")
    assert [t.name for t in chosen] == ["apple-music"]
    assert chosen[0].automated


@pytest.mark.parametrize("alias,expected", [
    ("apple", "apple-music"),
    ("AM", "apple-music"),
    ("网易云音乐", "netease"),
    ("163", "netease"),
    ("qq", "qq-music"),
    ("QQ音乐", "qq-music"),
    ("local", "folder"),
])
def test_aliases_resolve(alias: str, expected: str) -> None:
    assert targets.resolve(alias)[0].name == expected


def test_several_targets_at_once() -> None:
    chosen = targets.resolve("apple-music,qq-music")
    assert [t.name for t in chosen] == ["apple-music", "qq-music"]


def test_whitespace_and_case_are_tolerated() -> None:
    assert [t.name for t in targets.resolve(" Apple-Music , NETEASE ")] == [
        "apple-music", "netease"]


def test_unknown_target_fails_fast_and_lists_options() -> None:
    with pytest.raises(ValueError) as excinfo:
        targets.resolve("spotify")
    message = str(excinfo.value)
    assert "spotify" in message
    # The error must be actionable, not just a rejection.
    assert "apple-music" in message and "netease" in message


def test_empty_target_is_rejected() -> None:
    with pytest.raises(ValueError):
        targets.resolve("  ")


def test_only_apple_music_claims_automation() -> None:
    """Guards the honesty of the capability matrix.

    NeteaseMusic.app and QQMusic.app publish no AppleScript dictionary, so
    nothing here may claim to build their playlists automatically.
    """
    automated = {name for name, t in targets.TARGETS.items() if t.automated}
    assert automated == {"apple-music"}


@pytest.mark.parametrize("name", ["netease", "qq-music", "folder"])
def test_scan_targets_explain_what_the_user_must_do(name: str, tmp_path) -> None:
    target = targets.TARGETS[name]
    result = target.handler([], "AI 音乐", tmp_path, tmp_path / "playlist.m3u8")
    assert result.ok
    assert result.manual_steps, "a non-automated target must tell the user the steps"
    # The folder path has to appear, otherwise the instructions are unusable.
    assert any(str(tmp_path) in step for step in result.manual_steps)

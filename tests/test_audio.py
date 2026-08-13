"""Stream-selection tests.

The bitrates below are the ones the server actually returned for
BV1ZDEw6DENt on 2026-08-12, plus synthetic Hi-Res / Dolby entries to cover the
branches an anonymous session never sees.
"""

from __future__ import annotations

import pytest

from bilimusic.audio import AudioError, pick_best
from bilimusic.bili import AudioStream

AAC_LOW = AudioStream(30216, "mp4a.40.2", 65716, "http://cdn/low")
AAC_MID = AudioStream(30232, "mp4a.40.2", 92269, "http://cdn/mid")
AAC_HIGH = AudioStream(30280, "mp4a.40.2", 170835, "http://cdn/high")
FLAC = AudioStream(30251, "fLaC", 1200000, "http://cdn/flac")
DOLBY = AudioStream(30250, "ec-3", 250000, "http://cdn/dolby")


def test_picks_highest_bitrate_aac() -> None:
    assert pick_best([AAC_LOW, AAC_HIGH, AAC_MID]) is AAC_HIGH


def test_order_of_input_does_not_matter() -> None:
    assert pick_best([AAC_HIGH, AAC_LOW, AAC_MID]) is AAC_HIGH


def test_lossless_beats_high_bitrate_aac() -> None:
    assert pick_best([AAC_HIGH, FLAC]) is FLAC


def test_dolby_is_skipped_by_default() -> None:
    # Dolby has the higher bandwidth here, but Apple Music cannot ingest EC-3,
    # so taking it would silently lose the track.
    assert pick_best([AAC_HIGH, DOLBY]) is AAC_HIGH


def test_dolby_can_be_requested_explicitly() -> None:
    assert pick_best([AAC_HIGH, DOLBY], allow_dolby=True) is DOLBY


def test_dolby_only_without_optin_is_an_error() -> None:
    with pytest.raises(AudioError, match="allow-dolby"):
        pick_best([DOLBY])


def test_no_streams_is_an_error() -> None:
    with pytest.raises(AudioError, match="no audio streams"):
        pick_best([])


def test_stream_classification() -> None:
    assert FLAC.is_lossless and not FLAC.is_dolby
    assert DOLBY.is_dolby and not DOLBY.is_lossless
    assert AAC_HIGH.kbps == 170

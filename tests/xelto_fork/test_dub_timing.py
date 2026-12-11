"""Fork B1: a last cue ending a rounding error after the media no longer blocks."""
from __future__ import annotations

from schemas.requests import DubSegment
from services.dub_issues import cue_issues
from xelto.dub_timing import clamp_to_media

MEDIA = 2023.5726


def _segments(last_end):
    return [DubSegment(start=2000.0, end=2010.0, text="a"),
            DubSegment(start=2010.0, end=last_end, text="b")]


def test_reported_overshoot_is_trimmed_and_plan_unblocked():
    segments = _segments(2023.62)
    assert cue_issues(segments, [], fixed_windows=True, source_duration=MEDIA)
    assert clamp_to_media(segments, MEDIA) == 1
    assert segments[1].end == MEDIA
    assert cue_issues(segments, [], fixed_windows=True, source_duration=MEDIA) == []


def test_large_overshoot_is_still_reported():
    segments = _segments(MEDIA + 0.5)
    assert clamp_to_media(segments, MEDIA) == 0
    issues = cue_issues(segments, [], fixed_windows=True, source_duration=MEDIA)
    assert [(i["code"], i["cue"]) for i in issues] == [("dub_cue_beyond_media", 2)]


def test_dict_rows_and_unknown_duration():
    rows = [{"start": 1.0, "end": 10.05}]
    assert clamp_to_media(rows, 0) == 0
    assert clamp_to_media(rows, None) == 0
    assert clamp_to_media(rows, 10.0) == 1
    assert rows[0]["end"] == 10.0


def test_cue_starting_after_media_is_left_alone():
    rows = [{"start": 10.02, "end": 10.05}]
    assert clamp_to_media(rows, 10.0) == 0


def test_replace_source_segments_trims_job_rows():
    from services.dub_pipeline import replace_source_segments

    job = {"duration": 10.0, "segments": []}
    replace_source_segments(job, [{"id": "s1", "start": 5.0, "end": 10.04, "text": "x"}])
    assert job["segments"][0]["end"] == 10.0

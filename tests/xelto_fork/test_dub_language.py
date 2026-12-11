"""Fork A1/A2: spoken language voted over every chunk, mismatched tracks refused."""
from __future__ import annotations

import pytest
from fastapi import HTTPException

from xelto.dub_language import LanguageVotes, check_source_language, record


def _part(language, probability, seconds):
    return {"language": language, "language_probability": probability,
            "chunks": [{"timestamp": (0.0, seconds)}]}


def test_low_confidence_intro_does_not_decide_the_language():
    votes = LanguageVotes()
    votes.add(_part("en", 0.31, 20.0), 0, 30)
    votes.add(_part("pl", 1.0, 28.0), 30, 60)
    votes.add(_part("pl", 1.0, 29.0), 60, 90)
    language, share, first = votes.result()
    assert (language, first) == ("pl", "en")
    assert share > 0.85


def test_missing_confidence_votes_by_speech_time():
    votes = LanguageVotes()
    votes.add({"language": "en", "chunks": [{"timestamp": (0.0, 2.0)}]}, 0, 30)
    votes.add({"language": "pl", "chunks": [{"timestamp": (30.0, 55.0)}]}, 30, 60)
    assert votes.result()[0] == "pl"


def test_chunk_without_timestamps_weighs_its_length():
    votes = LanguageVotes()
    votes.add({"language": "de"}, 0, 10)
    votes.add({"language": "fr"}, 10, 40)
    assert votes.result()[0] == "fr"


def test_no_language_gives_none():
    votes = LanguageVotes()
    votes.add({"language": None}, 0, 30)
    assert votes.result() == (None, 0.0, None)


def test_record_warns_when_first_chunk_disagrees():
    job = {}
    votes = LanguageVotes()
    votes.add(_part("en", 0.31, 20.0), 0, 30)
    votes.add(_part("pl", 1.0, 28.0), 30, 60)
    assert record(job, votes.result()) == "pl"
    assert job["transcript_language"] == "pl"
    assert job["source_lang_warning"]["first_chunk"] == "en"


def test_record_clears_old_warning_when_detection_is_clear():
    job = {"source_lang_warning": {"language": "en"}}
    record(job, ("pl", 1.0, "pl"))
    assert job["source_lang_warning"] is None


def _refused(job, target):
    with pytest.raises(HTTPException) as caught:
        check_source_language(job, target)
    assert caught.value.status_code == 409
    return caught.value.detail


def test_reported_job_metadata_says_polish():
    # The job from the report: source detected from the English intro,
    # platform metadata Polish, English track requested.
    detail = _refused({"source_lang": "en", "media_language": "pl"}, "en")
    assert detail["code"] == "dub_source_language_mismatch"
    assert (detail["detected"], detail["target"]) == ("pl", "en")


def test_override_equal_to_target_but_transcript_differs():
    detail = _refused({"source_lang_override": "en-US", "transcript_language": "pl"}, "en")
    assert detail["detected"] == "pl"


@pytest.mark.parametrize("job,target", [
    ({"source_lang": "pl", "transcript_language": "pl"}, "en"),   # normal translation
    ({"source_lang": "en", "transcript_language": "en"}, "en"),   # same-language redub
    ({"source_lang": "en"}, "en"),                                # nothing known
    ({"source_lang": "en", "transcript_language": "pl"}, "und"),
])
def test_consistent_jobs_pass(job, target):
    check_source_language(job, target)

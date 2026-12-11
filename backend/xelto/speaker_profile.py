"""Save a dub speaker's source voice as a voice profile (fork plan E3).

A dub extracts each speaker's voice from the recording (``speaker_clones`` and
per-line ``segment_clones``) to clone it into the target language, but that
voice stayed inside the job: there was no way to keep it and read other text
with it in Clone. This route takes the same reference the dub itself would use
for the speaker (``resolve_consistent_ref``) and saves it through upstream's
own ``create_profile``, so validation, storage, the transcript and the
``profiles`` event are exactly those of a profile made from an upload.

``POST /dub/speaker-profile/{job_id}`` ``{"speaker": "Speaker 1", "name": "…"}``
returns the new profile. Under ``/dub/*`` the multi-user gate classes it USER and
checks the job's owner from ``{job_id}``; the profile then belongs to the caller.
Registered in single- and multi-user mode alike (``xelto.install``).
"""
from __future__ import annotations

import os

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from starlette.datastructures import UploadFile

from api.dependencies import consumer_generation, require_consumer_reads_admin_writes
from core.config import DUB_DIR

router = APIRouter()

ROUTE = "/dub/speaker-profile/{job_id}"


class SpeakerProfileRequest(BaseModel):
    speaker: str = Field(..., min_length=1, max_length=200)
    name: str = Field(..., min_length=1, max_length=200)


def _reference(job_id: str, speaker: str) -> dict:
    from api.routers.dub_generate import resolve_consistent_ref
    from services.dub_pipeline import get_job

    job = get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Dub job not found")
    ref = resolve_consistent_ref(job, speaker)
    path = (ref or {}).get("ref_audio")
    if not path:
        raise HTTPException(
            status_code=409,
            detail={"code": "dub_speaker_no_voice",
                    "message": "This speaker has no voice extracted from the recording."},
        )
    real = os.path.realpath(path)
    root = os.path.realpath(DUB_DIR)
    # Only the job's own extracted clips, never an arbitrary path a job row names.
    if os.path.commonpath([real, root]) != root or not os.path.isfile(real):
        raise HTTPException(
            status_code=409,
            detail={"code": "dub_speaker_no_voice",
                    "message": "This speaker's extracted voice is no longer on disk."},
        )
    return {"path": real, "ref_text": str(ref.get("ref_text") or "")}


@router.post(ROUTE, dependencies=[Depends(require_consumer_reads_admin_writes)])
@consumer_generation
async def save_speaker_profile(job_id: str, body: SpeakerProfileRequest):
    from api.routers.profiles import create_profile

    ref = _reference(job_id, body.speaker.strip())
    with open(ref["path"], "rb") as audio:
        upload = UploadFile(file=audio, filename=os.path.basename(ref["path"]))
        return await create_profile(
            name=body.name,
            ref_audio=upload,
            ref_text=ref["ref_text"],
            instruct="",
            language="Auto",
            seed=None,
            personality="",
            kind="clone",
            vd_states=None,
            design_recipe=None,
            engine=None,
            image=None,
        )

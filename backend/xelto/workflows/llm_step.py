"""The LLM step: rewrite the text passing through, with ready-made jobs (fork G6.4).

An Agent without tools already does this, but one has to write its instruction
first. Here the common jobs are presets, and the step's own text adds to them
(or is the whole instruction, for ``custom``). It thinks through the same LLM
skill as the Agent ("workflow_agent"), so there is one thing to set up.
"""
from __future__ import annotations

import re

from xelto.workflows.executor import StepFailed

MAX_INPUT = 100_000  # characters; about 60 pages
MAX_NOTE = 5_000
CUSTOM = "custom"

KEEP_LANGUAGE = "Write in the language of the text."
PRESETS = {
    "summarize": (
        "Summarize the text. Keep the names, numbers and conclusions that matter, leave out "
        f"examples and repetitions, and write plain connected sentences. {KEEP_LANGUAGE}"),
    "narrate": (
        "Rewrite the text to be read aloud by a narrator. Keep its meaning and order. Use "
        "short sentences; write numbers, dates, units, symbols and abbreviations as they are "
        "spoken; turn lists and tables into sentences; leave out links, page numbers and "
        f"footnotes. No headings and no formatting. {KEEP_LANGUAGE}"),
    "correct": (
        "Correct spelling, grammar and punctuation, including errors of speech recognition. "
        f"Change nothing else. {KEEP_LANGUAGE}"),
}

# Local reasoning models think out loud before they answer.
_THINKING = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)

TOO_LONG = "workflowRun.llm_too_long"


def _note(step: dict) -> str:
    text = step.get("text")
    return text.strip() if isinstance(text, str) else ""


def valid_llm_config(step: dict) -> bool:
    preset = (step.get("llm") or {}).get("preset") if isinstance(step.get("llm"), dict) else None
    note = _note(step)
    if len(note) > MAX_NOTE:
        return False
    return preset in PRESETS or (preset == CUSTOM and bool(note))


def instruction(step: dict) -> str:
    preset = step["llm"]["preset"]
    note = _note(step)
    if preset == CUSTOM:
        return note
    return PRESETS[preset] + (f"\n\nAlso:\n{note}" if note else "")


async def run_llm(step: dict, value: str, *, client_factory=None) -> str:
    from xelto.workflows.agent import run_agent

    if len(value) > MAX_INPUT:
        raise StepFailed(TOO_LONG)
    answer, _turns = await run_agent(
        {"text": instruction(step), "agent": {"max_steps": 1}}, value, servers={}, secrets={},
        outbound=None, item_name="", client_factory=client_factory)
    return _THINKING.sub("", answer).strip()

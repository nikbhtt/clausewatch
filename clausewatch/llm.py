"""Provider-neutral LLM fallback.

The fallback is only asked about clauses where the rules found nothing. It
must return JSON with the field values and a verbatim ``quote`` from the
clause; ``extract._accept_llm`` rejects any answer whose quote is not in the
clause or whose values have the wrong type, so a made-up answer never reaches
the report.

``CommandLLM`` runs any command you choose (a script that calls your model
provider) with the prompt on stdin and reads JSON from stdout. ``StubLLM``
returns canned answers and is what the tests use.
"""
from __future__ import annotations

import json
import shlex
import subprocess

from .extract import FIELD_TOPIC, FIELD_TYPES

PROMPT = """You extract one kind of term from a contract clause.
Topic: {topic}
Allowed fields: {fields}
Reply with JSON only: the fields you can support from the clause, plus "quote",
an exact sentence copied from the clause that supports them. Reply {{}} if the
clause does not state these terms.

Clause:
{clause}
"""


def build_prompt(topic: str, clause: str) -> str:
    allowed = ", ".join(f"{k} ({FIELD_TYPES[k].__name__})" for k, t in FIELD_TOPIC.items() if t == topic)
    return PROMPT.format(topic=topic, fields=allowed, clause=clause)


def parse_reply(text: str) -> dict:
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`").split("\n", 1)[-1]
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return {}
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


class CommandLLM:
    def __init__(self, command: str, timeout: float = 60):
        self.argv = shlex.split(command)
        self.timeout = timeout
        self.calls = 0

    def __call__(self, topic: str, clause: str) -> dict:
        self.calls += 1
        try:
            out = subprocess.run(self.argv, input=build_prompt(topic, clause), capture_output=True,
                                 text=True, timeout=self.timeout, check=True)
        except (subprocess.SubprocessError, OSError):
            return {}
        return parse_reply(out.stdout)


class StubLLM:
    def __init__(self, answers: dict[str, dict]):
        self.answers = answers
        self.calls: list[str] = []

    def __call__(self, topic: str, clause: str) -> dict:
        self.calls.append(topic)
        return dict(self.answers.get(topic, {}))

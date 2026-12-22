"""Measures how many facts the app understands from one sentence.

    uv run python -m niryat_api.evaluation.understanding

It uses the language model of the settings. Without one, or with ``--rules``, it measures the rules alone.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, TypeAdapter

from niryat_api.assistant.case import Case, CaseFacts, Material
from niryat_api.assistant.planner import ModelPlanner, Planner, RulePlanner
from niryat_api.llm.provider import create_chat_model
from niryat_api.search.products import ProductSearch
from niryat_api.search.text import tokenize
from niryat_api.services import Services
from niryat_api.settings import get_settings

SENTENCES = Path("evals/understanding.yaml")
#: The place of the business only fills in a form, so it is not counted.
_COUNTED = [name for name in CaseFacts.model_fields if name not in ("place", "unsure")]


class Sentence(BaseModel):
    say: str
    facts: dict[str, Any]


def _is_material(expected: tuple[str, str], found: Material) -> bool:
    name, source = expected
    same_name = not set(tokenize(name)).isdisjoint(tokenize(found.name))
    return same_name and source in (found.country, found.origin)


async def _is_right(products: ProductSearch, name: str, expected: Any, facts: CaseFacts) -> bool:
    found = getattr(facts, name)
    match name:
        case "product":
            hits = products.mentioned(facts.product) or await products.search(facts.product or "?", 1)
            # Words like "polo shirts" fit several codes. Then the app shows up to four of them and asks.
            return bool(facts.product) and any(hit.product.hs6.startswith(expected) for hit in hits[:4])
        case "materials":
            pairs = zip(expected.items(), found, strict=False)
            return len(expected) == len(found) and all(_is_material(pair, m) for pair, m in pairs)
        case "operations":
            return set(expected) == set(found or [])
        case _:
            return bool(found == expected)


async def compare(products: ProductSearch, sentence: Sentence, facts: CaseFacts) -> tuple[int, list[str]]:
    """How many expected facts are right, and what is wrong, missing or invented."""
    problems = []
    for name in _COUNTED:
        found = getattr(facts, name)
        if name in sentence.facts:
            if not await _is_right(products, name, sentence.facts[name], facts):
                problems.append(f"{name}: {found!r} instead of {sentence.facts[name]!r}")
        elif found not in (None, "", []):
            problems.append(f"{name}: invented {found!r}")
    missed = sum(not problem.split(": ", 1)[1].startswith("invented") for problem in problems)
    return len(sentence.facts) - missed, problems


def load_sentences(path: Path = SENTENCES) -> list[Sentence]:
    return TypeAdapter(list[Sentence]).validate_python(yaml.safe_load(path.read_text(encoding="utf-8")))


async def measure(sentences: list[Sentence], *, rules_only: bool) -> None:
    settings = get_settings()
    model = None if rules_only else create_chat_model(settings, "plan")
    planner: Planner = RulePlanner() if model is None else ModelPlanner(model, RulePlanner())
    right = total = invented = 0
    seconds = []
    # Only the list of products is needed, so this neither loads the embedding model nor touches the real database.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as state:
        own = {"embedder": "hashing", "state_dir": Path(state), "database_url": "", "run_worker": False}
        services = await Services.start(settings.model_copy(update=own))
        for sentence in sentences:
            began = time.perf_counter()
            facts = (await planner.plan(sentence.say, [], Case())).facts
            seconds.append(time.perf_counter() - began)
            hit, problems = await compare(services.products, sentence, facts)
            right, total = right + hit, total + len(sentence.facts)
            invented += sum(": invented " in problem for problem in problems)
            print(f"{seconds[-1]:5.1f} s  {'ok' if not problems else '; '.join(problems)}  <- {sentence.say}")
        await services.close()
    middle = sorted(seconds)[len(seconds) // 2]
    print(f"{right} of {total} facts right ({right / total:.0%}), {invented} invented")
    print(f"{middle:.1f} s for a typical sentence, {max(seconds):.1f} s for the slowest")


if __name__ == "__main__":
    asyncio.run(measure(load_sentences(), rules_only="--rules" in sys.argv))

"""Token usage and cost."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

MILLION = Decimal(1_000_000)


@dataclass(frozen=True, slots=True)
class Price:
    """US dollars per million tokens."""

    input: Decimal
    output: Decimal


#: List prices of the Claude API in December 2026. "Global" models on Bedrock cost the same, regional ones 10 % more.
PRICES = {
    "claude-opus-5-6": Price(Decimal(4), Decimal(20)),
    "claude-opus-5-5": Price(Decimal(4), Decimal(20)),
    "claude-opus-5": Price(Decimal(5), Decimal(25)),
    "claude-sonnet-5": Price(Decimal(2), Decimal(10)),  # also 5.5 and 5.6
    "claude-haiku-5-5": Price(Decimal("0.10"), Decimal("0.50")),
    "claude-haiku-4-5": Price(Decimal(1), Decimal(5)),
}
#: The daily budget must stop every Claude model. So one that is missing above counts as the most expensive of all.
UNKNOWN_CLAUDE = Price(Decimal(10), Decimal(50))


def price_of(model: str) -> Price | None:
    """None for local models. Clouds put words before the name and dates behind it, so the longest known part counts."""
    if "claude" not in model:
        return None
    known = [name for name in PRICES if name in model]
    return PRICES[max(known, key=len)] if known else UNKNOWN_CLAUDE


@dataclass(frozen=True, slots=True)
class Usage:
    model: str
    input_tokens: int
    output_tokens: int

    @property
    def cost_usd(self) -> Decimal:
        price = price_of(self.model)
        if price is None:
            return Decimal(0)
        return (self.input_tokens * price.input + self.output_tokens * price.output) / MILLION


def from_callback(metadata: Mapping[str, Mapping[str, Any]]) -> list[Usage]:
    """Reads LangChain's ``UsageMetadataCallbackHandler``."""
    return [
        Usage(model, int(used.get("input_tokens", 0)), int(used.get("output_tokens", 0)))
        for model, used in metadata.items()
    ]

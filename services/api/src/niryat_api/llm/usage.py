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


#: List prices of the Claude API in December 2026. Matched by the end of the name, so that a Bedrock ID such as
#: ``global.anthropic.claude-haiku-5-5`` finds its price too. Bedrock prices differ a little by region.
PRICES = {
    "claude-opus-5-5": Price(Decimal(4), Decimal(20)),
    "claude-sonnet-5-5": Price(Decimal(2), Decimal(10)),
    "claude-haiku-5-5": Price(Decimal("0.10"), Decimal("0.50")),
}


@dataclass(frozen=True, slots=True)
class Usage:
    model: str
    input_tokens: int
    output_tokens: int

    @property
    def cost_usd(self) -> Decimal:
        """Zero for local models."""
        price = next((p for name, p in PRICES.items() if self.model.endswith(name)), None)
        if price is None:
            return Decimal(0)
        return (self.input_tokens * price.input + self.output_tokens * price.output) / MILLION


def from_callback(metadata: Mapping[str, Mapping[str, Any]]) -> list[Usage]:
    """Reads LangChain's ``UsageMetadataCallbackHandler``."""
    return [
        Usage(model, int(used.get("input_tokens", 0)), int(used.get("output_tokens", 0)))
        for model, used in metadata.items()
    ]

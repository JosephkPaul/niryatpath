# NiryatPath

NiryatPath helps Indian business owners use the India-EU Free Trade Agreement. Type in a product and it shows
the duty you save, whether your product counts as "made in India" under the treaty, which EU rules apply, and what to
prepare before the first shipment. An AI assistant answers questions and cites the treaty article behind each answer.

> The agreement was signed on 16 December 2026 and is **not in force yet**. A start around June 2027 is expected.
> NiryatPath gives guidance, not legal or customs advice.

## Why it is built this way

The numbers and the yes/no decisions never come from a language model. They come from the official tariff schedules
(9,728 EU lines and 12,638 Indian lines, parsed from the treaty) and from a rules engine that evaluates the origin rules.
The language model only plans, explains and cites.

## Status

| Stage | What it is | State |
| --- | --- | --- |
| 1 | Runs on one laptop, no Docker, no API keys | in progress |
| 2 | Full stack from free, open-source tools in Docker | planned |
| 3 | Serverless cloud version for 100+ users at low cost | planned |

## Data

`data/reference` holds the parsed treaty data and EU trade statistics. Rebuild it from the official sources:

```powershell
uv run tradecore fetch-official
uv run tradecore build-reference
uv run tradecore fetch-trade
uv run tradecore build-marts
```

Try one product:

```powershell
uv run tradecore lookup 610910
```

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Architecture decisions are in [docs/adr](docs/adr).
The research behind the project is in [docs/research/india-eu-fta.md](docs/research/india-eu-fta.md).

## Licence and data sources

Code: MIT. Treaty text and EU legislation: © European Union, reused under the EU's reuse policy; only facts extracted from
them are stored here. Trade statistics: Eurostat. Exchange rates: European Central Bank.

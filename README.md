# NiryatPath

NiryatPath helps Indian business owners use the India-EU Free Trade Agreement. Type in a product and it shows
the duty you save, whether your product counts as "made in India" under the treaty, which EU rules apply, and what to
prepare before the first shipment. An AI assistant answers questions and cites the treaty article behind each answer.

> The agreement was signed on 16 December 2026 and is **not in force yet**. A start around June 2027 is expected.
> NiryatPath gives guidance, not legal or customs advice.

![Duty of prepared shrimp today and in each year of the agreement](docs/images/product.png)

## Start it on your computer (Windows, no Docker, no keys)

You need Python 3.12 and Java 17 or newer. Everything else is installed inside this folder.

```powershell
.\scripts\dev.ps1
```

Open http://127.0.0.1:8000. The first start takes a few minutes, because it installs packages and downloads two small open
search models (150 MB). To let a local model write the answers, install [Ollama](https://ollama.com) and name the model:

```powershell
.\scripts\dev.ps1 -Model qwen2.5:7b-instruct
```

Other ways in:

- API documentation: http://127.0.0.1:8000/docs
- MCP server for Claude Desktop, Claude Code and other assistants: http://127.0.0.1:8000/mcp, or `niryat mcp` over stdio
- Command line: `.\.venv\Scripts\niryat.exe ask "What duty do cotton T-shirts pay?"`

## Why it is built this way

The numbers and the yes/no decisions never come from a language model. They come from the official tariff schedules
(9,728 EU lines and 12,638 Indian lines, parsed from the treaty) and from a rules engine that evaluates the origin rules.
The language model only plans, explains and cites.

## Status

| Stage | What it is | State |
| --- | --- | --- |
| 1 | Runs on one laptop, no Docker, no API keys | done |
| 2 | Full stack from free, open-source tools in Docker | planned |
| 3 | Serverless cloud version for 100+ users at low cost | planned |

## Where things are

| Folder | What | Built with |
| --- | --- | --- |
| `packages/tradecore` | Reads the treaty PDFs, calculates duties, builds the analytical tables | Python, SQL (DuckDB) |
| `services/rules-engine` | Origin rules and landed cost | Java 17, Spring Boot |
| `services/api` | REST API, assistant, export plans, MCP server, evaluation | Python, FastAPI, SQLAlchemy, LangGraph, CrewAI |
| `web` | Web app in English and Hindi | TypeScript, React |
| `data` | Parsed official data, curated notes, SQL | CSV, JSON, Markdown |
| `evals` | Questions that measure the assistant | YAML |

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

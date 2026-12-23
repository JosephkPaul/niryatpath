# NiryatPath

NiryatPath helps Indian business owners use the India-EU Free Trade Agreement. Tell the assistant what you sell, in English,
Hindi or Tamil. You can type, speak or show an invoice. It works out the duty you save, whether your product counts as "made
in India" under the treaty and which EU rules apply. It asks one question at a time, only when the answer changes the result,
prepares the Statement on Origin for your approval, and shows the article of the treaty or law behind each answer.

> The agreement was signed on 16 December 2026 and is **not in force yet**. A start around June 2027 is expected.
> NiryatPath gives guidance, not legal or customs advice.

![Duty of prepared shrimp today and in each year of the agreement](docs/images/product.png)

## Start it on your computer (Windows, no Docker, no keys)

You need Python 3.12 and Java 17 or newer. Everything else is installed inside this folder.

```powershell
.\run.cmd
```

Open http://127.0.0.1:8000. The first start takes a few minutes, because it installs packages and downloads two small open
search models (150 MB). It answers from rules and templates.

To let the assistant speak in its own words, listen, read photos and cite the official documents, install
[Ollama](https://ollama.com) and download the open models and the documents once (8 GB):

```powershell
winget install Ollama.Ollama
powershell -ExecutionPolicy RemoteSigned -File .\scripts\bootstrap.ps1 -Shared
```

The next start finds them by itself. They are stored in one folder for all stages, see
[decision 14](docs/adr/0014-shared-library.md). A graphics card with 8 GB of memory is recommended.

Other ways in:

- API documentation: http://127.0.0.1:8000/docs
- MCP server for Claude Desktop, Claude Code and other assistants: http://127.0.0.1:8000/mcp, or `niryat mcp` over stdio
- Command line: `.\.venv\Scripts\niryat.exe ask "What duty do cotton T-shirts pay?"`

## Why it is built this way

The numbers and the yes/no decisions never come from a language model. They come from the official tariff schedules
(9,728 EU lines and 12,638 Indian lines, parsed from the treaty) and from a rules engine that evaluates the origin rules.
The language model only understands, explains and cites. Code chooses the next step, so the assistant works the same way with
every model, and also without one.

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
| `web` | Web app in English, Hindi and Tamil | TypeScript, React |
| `data` | Parsed official data, curated notes, list of official documents, SQL | CSV, JSON, YAML, Markdown |
| `evals` | Questions that measure the assistant | YAML |

## Data

`data/reference` holds the parsed treaty data and EU trade statistics. `data/library` lists the official documents that the
assistant cites. Rebuild everything from the official sources:

```powershell
uv run tradecore library fetch
uv run tradecore library build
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

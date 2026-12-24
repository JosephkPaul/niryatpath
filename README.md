# NiryatPath

NiryatPath helps Indian business owners use the India-EU Free Trade Agreement. Type in a product and it shows
the duty you save, whether your product counts as "made in India" under the treaty, which EU rules apply, and what to
prepare before the first shipment. An AI assistant answers questions and cites the treaty article behind each answer.

**New here?** [See it in 10 minutes](docs/portfolio.md): a short demo, and the code behind each technology.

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

## Start the open-source stack (Docker)

```powershell
.\scripts\stack.ps1 -With office,observe
```

| Address | What |
| --- | --- |
| http://localhost:8080 | The app |
| http://localhost:8090 | Back office for the staff (Django) |
| http://localhost:8501 | Console for analysts (Streamlit) |
| http://localhost:3000 | Dashboards (Grafana). User `admin`, password in `infra/compose/.env` |
| http://localhost:5000 | Traces of the assistant (MLflow) |

Leave out `-With` to start only the app. Create the first member of staff yourself:

```powershell
docker compose --project-directory infra/compose --profile office exec office niryat-office createsuperuser
```

Build the lakehouse with Spark and Delta Lake, or run its tests (about 4 GB of memory, 3 minutes):

```powershell
docker compose --project-directory infra/compose --profile lakehouse run --rm --build spark
```

`.\scripts\stack.ps1 -Down` stops everything and keeps the data. Docker Desktop is free for personal use but not open source;
Docker Engine inside WSL or Podman run the same files.

## The cloud version

It runs on AWS Lambda and sleeps when nobody uses it. You can try it on your computer without an AWS account:
[docs/deployment.md](docs/deployment.md) shows how, and how to release it. [docs/costs.md](docs/costs.md) shows what it costs.

## Why it is built this way

The numbers and the yes/no decisions never come from a language model. They come from the official tariff schedules
(9,728 EU lines and 12,638 Indian lines, parsed from the treaty) and from a rules engine that evaluates the origin rules.
The language model only plans, explains and cites.

## Status

| Stage | What it is | State |
| --- | --- | --- |
| 1 | Runs on one laptop, no Docker, no API keys | done |
| 2 | Full stack from free, open-source tools in Docker | done |
| 3 | Serverless cloud version for 100+ users at low cost | built and tested without an account, not released to AWS yet |

## Where things are

| Folder | What | Built with |
| --- | --- | --- |
| `packages/tradecore` | Reads the treaty PDFs, calculates duties, builds the analytical tables | Python, SQL (DuckDB) |
| `services/rules-engine` | Origin rules and landed cost | Java 17, Spring Boot |
| `services/api` | REST API, assistant, export plans, MCP server, evaluation | Python, FastAPI, SQLAlchemy, LangGraph, CrewAI |
| `services/backoffice` | Reviews, notes, news and cost, for the staff | Python, Django |
| `services/console` | Markets, search laboratory and evaluation, for analysts | Python, Streamlit |
| `web` | Web app in English and Hindi | TypeScript, React |
| `lakehouse` | Bronze, silver and gold tables | PySpark, Delta Lake |
| `infra/aws` | The cloud version: functions, queue, CloudFront, alarms | OpenTofu, AWS Lambda |
| `infra/compose` | The stack in Docker with metrics and traces | Compose, PostgreSQL, Prometheus, Grafana, MLflow |
| `data` | Parsed official data, curated notes, SQL | CSV, JSON, Markdown |
| `evals` | Questions that measure the assistant | YAML |
| `loadtest` | 100 exporters at the same time | Python |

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

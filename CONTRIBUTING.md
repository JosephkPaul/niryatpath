# Working on NiryatPath

## Branches and releases

- `main` is always releasable. Nobody pushes to it directly.
- Work happens on short branches: `feat/...`, `fix/...`, `docs/...`, `chore/...`.
- Every change goes through a pull request with green checks, and is merged by a person.
- Small pull requests are squashed. The three stages build on each other, so their pull requests are merged in order with
  "Create a merge commit". A squash would give the next stage conflicts with its own history.
- Commits and PR titles follow [Conventional Commits](https://www.conventionalcommits.org/), for example
  `feat(origin): evaluate bilateral cumulation`.
- Releases are Git tags with semantic versions. Each one has an entry in [CHANGELOG.md](CHANGELOG.md).

## Set up

```powershell
./scripts/bootstrap.ps1
```

This installs Python packages with `uv` and the other tools into `.tools/`, with checksums. Nothing is installed system-wide.

## Checks

Run the same checks as CI before you push:

```powershell
uv run ruff format --check .
uv run ruff check .
uv run mypy packages services/api services/console lakehouse/src infra/aws/local scripts loadtest
uv run pytest -n auto
```

`uv run python scripts/check.py` runs all of them, also those of the web app, the live app and the security scanners. [docs/testing.md](docs/testing.md)
explains every kind of test. After a change of the prompt, the guardrails or the models, run the [evaluation](evals/README.md) too.

`uv run pre-commit install` runs the quick ones on every commit. The tests of the lakehouse need Spark and run in Docker:

```powershell
docker compose --project-directory infra/compose --profile lakehouse run --rm --build spark-tests
```

## Definition of done

- [ ] The behaviour is covered by a test that fails without the change.
- [ ] Treaty facts name their article or annex.
- [ ] No number shown to a user comes from a language model.
- [ ] Secrets stay in `.env` or the cloud secret store.
- [ ] A decision that is hard to reverse has a record in `docs/adr`.

## Changing treaty data

Do not edit files in `data/reference` by hand. Change the parser, run `tradecore build-reference`, and explain the difference
in the pull request. `tests/test_official.py` compares the files with the official PDFs.

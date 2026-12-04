# Local v0.1 verification — 2026-12-04

Tested source: `7d6ea2c3593e172ae220b9e96c3dc9ae88f43da9`. Subsequent evidence/CI-only commits do not change runtime, tests, scripts or dependencies. [Specification](SPECIFICATION.md), [acceptance](ACCEPTANCE.md) and [security](../SECURITY.md) bound this release. Fixtures are original synthetic data; host/principal/availability/evidence assertions are trusted as documented.

| Check | Observed result |
| --- | --- |
| Unit/contract tests | 8 passed |
| Statement coverage | 96.43% (required ≥90%) |
| Locked lint/format | Passed |
| Actual installed CLI smoke | Passed; exact restart/reproduction and redacted rejection |
| Benchmark | 100 bounded example operations, 38.296 ms / predeclared 15,000 ms budget |
| Dependency audit | No known vulnerabilities reported at verification time |
| Source/wheel build | Passed; MIT license expression/file and owner metadata verified |

```sh
uv sync --locked
uv run ruff check .
uv run ruff format --check .
uv run pytest -q --cov=platform_desk --cov-report=term-missing --cov-fail-under=90
uv run python scripts/smoke.py
uv run python scripts/benchmark.py
uv run pip-audit --skip-editable --format json
uv build
```

Raw [tests](test-results.txt), [smoke](smoke-results.txt), [benchmark/environment](benchmark.json), [audit](dependency-audit.json), [audit output](dependency-audit-results.txt), [build](build-results.txt), [lint](lint-results.txt) and [format](format-results.txt). Stateful benchmark mutations measure exact receipt replay; snapshot examples measure local reads. Local runtime/environment is in benchmark.json. CI repeats locked gates on Python 3.12/3.13; exact successful final commits are recorded in the private registry only after CI passes.

This evidence verifies bounded software contracts, synthetic numerical examples, causal/hash/admission/accounting invariants and seeded failures; it does not establish empirical alpha, untouched external data, calibrated market realism, regulatory certification, hosted-service readiness or live execution. Statement coverage is not branch coverage/security certification. Audits do not exclude unknown vulnerabilities. See the specification for model assumptions and deferred master-scope features. The final component 78 workflow runs these actual installed CLIs alongside the previous 63 scopes; its pinned evidence is separately recorded upon batch completion.

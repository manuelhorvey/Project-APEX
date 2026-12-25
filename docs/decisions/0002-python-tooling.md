# ADR-0002: Python tooling and continuous integration

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** Repository owner (manuelhorvey), who recommended this toolchain

## Context

The project needs a reproducible Python environment for research, with consistent code quality checks from the first commit. At this stage there is no application code, so the tooling should be minimal but ready for later gates. Research results must be reproducible, which requires pinned dependencies.

## Decision

- **Python 3.11 or newer** (`requires-python = ">=3.11"`).
- **uv** for environment management, dependency resolution and locking. `uv.lock` is committed.
- **Ruff** for linting (`ruff check`) and formatting (`ruff format`).
- **mypy** for static type checking, in strict mode.
- **pytest** for tests.
- **GitHub Actions** for CI, running the same checks on pushes and pull requests.
- Development tools are declared in a uv dependency group (`[dependency-groups] dev`), separate from runtime dependencies.
- The package uses the `src/` layout, so tests run against the installed package rather than the working directory.

## Reasoning

- **uv** is fast, produces a cross-platform lock file, can manage Python versions, and replaces several separate tools (virtualenv, pip, pip-tools). A committed lock file makes research environments reproducible.
- **Ruff** covers linting and formatting in one fast tool, reducing configuration and CI time compared with combining several linters and formatters.
- **mypy strict mode** catches type errors early. It is cheap to adopt now, before code exists, and expensive to retrofit later. Rules can be relaxed deliberately through configuration if they prove impractical.
- **pytest** is the standard Python test runner, with a low barrier for small tests and room to grow.
- **GitHub Actions** is built into the hosting platform, needs no external service, and requires no secrets for these checks.

## Consequences

- Contributors need uv installed; other tools are installed by `uv sync`.
- CI installs dependencies from the lock file, so results match local runs.
- Strict typing may require more annotations in future code.

## Alternatives considered

- **pip with requirements.txt.** Widely available, but weaker locking and environment management.
- **Poetry or PDM.** Capable, but uv was the owner's recommendation and covers the same needs with less overhead.
- **Black, Flake8 and isort separately.** Equivalent results, but more tools and configuration than Ruff.
- **pyright instead of mypy.** A reasonable type checker; mypy was chosen as the owner's recommendation and integrates simply with uv.

# Release Procedure

1. Work on a feature branch from `develop`; use Conventional Commits.
2. Open a pull request into `develop`. `main` and `develop` are protected:
   changes require a PR with passing checks; force-pushes are blocked.
3. Required local checks before requesting merge:
   ```bash
   uv run ruff check .
   uv run ruff format --check .
   uv run mypy
   uv run pytest --cov
   ```
   Coverage of `src/apex` must be >= 85%.
4. Wait for all CI checks (lint, typing, tests, pip-audit) to pass.
5. Merge with a merge commit.
6. Deploying to the running shadow service is a separate, deliberate step:
   verify ledgers and anchors before and after, restart via the supervisors,
   and confirm each ledger chain continues (no rewrite).
7. Releases to `main` (e.g. `v1.0`) require the acceptance criteria and owner
   approval recorded in the governance registry.

# Git Workflow

This document describes how changes move through the Project APEX repository.

## 1. Branches

| Branch | Role | Receives changes from |
| --- | --- | --- |
| `main` | Stable, reviewed baseline | Approved pull requests from `develop` (releases) |
| `develop` | Integration branch for ongoing work | Approved pull requests from topic branches |
| `feat/<description>` | Functionality and tooling | Created from `develop` |
| `research/<description>` | Research documents and records | Created from `develop` |
| `fix/<description>` | Corrections | Created from `develop` |
| `docs/<description>` | Documentation-only changes | Created from `develop` |

The initial commit was made directly on `main` because the repository had no commits and therefore no base for a pull request. After initialization, `develop` is created from `main`, and direct commits to `main` stop.

## 2. Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/) with the types listed in [CONTRIBUTING.md](../../CONTRIBUTING.md), including `research` and `security`.

- One logical change per commit.
- Summary in the imperative mood, lowercase, no trailing period.
- Explain *why* in the body when it is not obvious.

## 3. Versioning

The project follows [Semantic Versioning](https://semver.org/). Before the first ratified release the version stays below 1.0.0 (currently 0.1.0 in `pyproject.toml`). Releases are tagged on `main` as `vMAJOR.MINOR.PATCH` and recorded in [CHANGELOG.md](../../CHANGELOG.md). Wave 2 production work is integrated on `develop`; `main` remains the foundation baseline until the owner approves promotion.

## 4. Pull requests

- Topic branches open pull requests into `develop`.
- Pull requests use the template in `.github/PULL_REQUEST_TEMPLATE.md`.
- CI (Ruff lint, Ruff format check, mypy, pytest) must pass.
- The repository owner reviews and approves before merge.
- Prefer squash or rebase merges that keep history readable and Conventional Commit messages intact.

## 5. Remote repository

- Pushing to the remote repository requires explicit authorization.
- Force-pushing to `main` or `develop`, rewriting published history, and deleting remote branches without approval are not allowed.
- Never commit secrets, credentials, account data or private datasets. See [SECURITY.md](../../SECURITY.md).

## 6. Local checks before committing

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

## 7. Identity and hygiene

- Commits use the author's GitHub identity or GitHub noreply address.
- Line endings are normalized to LF through `.gitattributes`.
- Generated files, caches, virtual environments and datasets are excluded through `.gitignore`. `uv.lock` is committed.

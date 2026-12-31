# Contributing to Project APEX

Thank you for your interest in Project APEX. This is a research and engineering project with strict approval gates. Please read this guide, the [project charter](docs/project-charter.md), the [research governance](docs/governance/research-governance.md) and the [Git workflow](docs/governance/git-workflow.md) before making changes.

By contributing, you agree to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Authorization comes first

- Work only on tasks the repository owner has explicitly authorized.
- Silence is not approval.
- Do not expand the scope of a task without permission. If a requirement is ambiguous, raise the uncertainty and ask before making a consequential change.
- Strategy implementation, experiments, data acquisition, trading operations and any change to the remote repository each need their own approval.

## Contribution workflow

Every meaningful development task follows these ten steps.

1. **Understand.** Inspect the relevant repository files and existing implementation.
2. **Plan.** Explain the intended changes, affected components, dependencies and risks.
3. **Obtain authorization.** Proceed only within the scope of the owner's authorization. Silence is not approval.
4. **Implement.** Make small, focused and maintainable changes on a branch created from `develop` (never commit directly to `main`).
5. **Validate.** Execute the relevant checks and tests, and fix every failure:
   ```bash
   uv sync
   uv run ruff check .
   uv run ruff format --check .
   uv run mypy
   uv run pytest
   ```
6. **Review.** Inspect the diff, detect unintended changes, check for credentials or private data (see [SECURITY.md](SECURITY.md)) and verify consistency.
7. **Document.** Update the relevant documentation, ADRs and the CHANGELOG. Research contributions record their sources and the traceability fields in the research governance document. Never invent citations, data or results.
8. **Commit.** Use an appropriate Conventional Commit message (see below).
9. **Push.** Push only when explicitly authorized or covered by the current authorization, then open a pull request using the template. Merge only after owner approval.
10. **Report.** Provide a concise engineering report: work completed, files created or modified, tests executed and their actual results, commit hash, branch, push status, outstanding issues and the recommended next step. Never claim an operation succeeded without verification.

## Branch strategy

| Branch | Purpose |
| --- | --- |
| `main` | Stable, reviewed baseline. Changes arrive only through approved pull requests. |
| `develop` | Integration branch for ongoing work. Topic branches start here and merge back here. |
| `feat/<short-description>` | New functionality or tooling, once authorized. |
| `research/<short-description>` | Research documents, catalogues, hypotheses and experiment records. |
| `fix/<short-description>` | Corrections to code, configuration or documentation errors. |
| `docs/<short-description>` | Documentation-only changes. |

Use lowercase, hyphen-separated descriptions, for example `research/gate-1-catalogue`.

## Commit messages

Project APEX uses [Conventional Commits](https://www.conventionalcommits.org/). Format:

```
<type>(<optional scope>): <short summary in the imperative mood>

<optional body explaining what and why>

<optional footer, e.g. Refs: #12>
```

| Type | Use for |
| --- | --- |
| `feat` | A new capability or feature |
| `fix` | A bug fix |
| `docs` | Documentation only |
| `research` | Research artefacts: catalogues, literature notes, hypotheses, experiment records, validation reports |
| `test` | Adding or correcting tests |
| `refactor` | Code change that neither fixes a bug nor adds a feature |
| `perf` | Performance improvement |
| `build` | Build system, packaging or dependency changes |
| `ci` | CI configuration and scripts |
| `chore` | Maintenance that does not fit another type (for example repository initialization) |
| `style` | Formatting changes that do not affect meaning |
| `security` | Security fixes, hardening, or removal of exposed sensitive data |

Examples:

- `chore(repo): initialize project structure`
- `research(gate-1): add source catalogue for trend-following literature`
- `docs(governance): clarify pull request approval rules`
- `ci: run mypy and pytest on pull requests`

## Pull request requirements

Every pull request must:

- Target `develop` (or `main` only for an approved release from `develop`).
- Have a clear title in Conventional Commits form.
- Describe what changed and why, and link the issue or authorization it relates to.
- State which gate the change belongs to, if it is research work.
- Confirm that the local checks (`ruff check`, `ruff format --check`, `mypy`, `pytest`) pass, and that CI is green.
- List any documentation updated, or state why none was needed (see [Documentation](#documentation-is-part-of-every-change)).
- Confirm that no secrets, credentials, account data or private datasets are included.
- For research changes, include sources and distinguish reported claims from independently verified results.
- Be approved by the repository owner before merging.

## Code and documentation style

- Python is formatted and linted with Ruff, and type-checked with mypy. Public functions should carry type annotations.
- Documentation is written in Markdown. Significant design choices are recorded as ADRs in `docs/decisions/`.
- Prefer simple, explicit solutions over clever ones.

## Documentation is part of every change

The [documentation protocol](docs/governance/documentation-protocol.md) is permanent project policy. Documentation must describe what the code actually does, not what is planned.

- Every change that affects architecture, strategies, market data, agent responsibilities, decision or approval workflows, risk management, order execution, MT5 integration, broker connectivity, configuration, dependencies, installation, deployment, monitoring or recovery must update the affected documentation in the same pull request.
- [README.md](README.md) is the entry point. The [operational handbook](docs/handbook/README.md) is the single authoritative description of how to install, configure, connect, operate, monitor, stop and recover APEX. Do not describe the same procedure independently in two documents; link to the handbook instead.
- Label capabilities accurately as implemented, tested, shadow-only or not started. Never describe a strategy as profitable without supporting evidence.
- Never put credentials, account passwords or tokens in documentation, examples, screenshots or commit history. Use placeholders.
- The CI job **Documentation synchronization gate** checks internal Markdown links, checks that pull requests touching `src/apex/{risk,execution,brokers,scalping,runtime,config}` or `research/live` also change `docs/` or `CHANGELOG.md`, and validates documentation config examples. If a change genuinely needs no documentation update, add the `docs-not-needed` label to the pull request or a `Docs-Not-Needed: <reason>` trailer to a commit.

### Definition of Done

A pull request is done only when all of these hold:

- [ ] Implementation completed and reviewed.
- [ ] Tests pass.
- [ ] Security and risk implications reviewed.
- [ ] README updated if user-facing capabilities or setup changed.
- [ ] Technical documentation updated.
- [ ] Configuration examples verified.
- [ ] Installation and operational instructions remain accurate.
- [ ] Documentation checks pass in CI.

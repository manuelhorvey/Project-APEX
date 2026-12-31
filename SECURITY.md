# Security Policy

## Scope

Project APEX is at the research and foundation stage. It contains no broker connections, no execution code and no credentials. This policy applies to the repository, its documentation, its CI configuration and any future code.

## Handling secrets and sensitive data

- **Never commit secrets.** This includes broker login details, MT5 account numbers and passwords, investor passwords, API keys, tokens, private keys and certificates.
- **Use environment variables** for any secret a future component needs. Keep local values in an untracked `.env` file (ignored by Git) and load them at runtime. Do not hard-code them.
- **Never commit account data**, such as trade history, statements, balances or personal information.
- **Never commit private or licensed datasets.** Record where data came from and how to obtain it instead of storing the data itself. Datasets and data directories are excluded by `.gitignore`.
- **Never put secrets in GitHub Actions workflows.** CI uses no secrets. If a future workflow needs one, it must be stored as a GitHub Actions secret and approved by the owner.
- **Review before committing.** Check `git diff --staged` for sensitive content. If a secret is committed by mistake, treat it as compromised: revoke or rotate it immediately, then tell the owner. Removing it from the latest commit is not enough, because it remains in Git history.

## Reporting a vulnerability

Please do **not** open a public issue for a security problem, because this repository is public.

1. Report it privately to the repository owner (manuelhorvey), using GitHub's private vulnerability reporting if it is enabled for the repository, or another private channel the owner provides.
2. Include a description of the issue, the affected files or commits, the potential impact, and steps to reproduce it if relevant. Do not include real credentials or account data in the report.
3. The owner will acknowledge the report, assess it, and decide on a fix. Please allow time for investigation before any public disclosure.

## Supported versions

The project has no released versions yet. `develop` is the active integration branch, and `main` holds releases.

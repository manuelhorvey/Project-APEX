# ADR-0001: Record architecture decisions

- **Status:** Accepted
- **Date:** 2026-12-25
- **Deciders:** Repository owner (manuelhorvey)

## Context

Project APEX is a long-term research and engineering project with approval gates. Decisions about tooling, data, research methods, architecture and risk rules will be made over time, often with rejected alternatives. Without a record, the reasons behind decisions are lost, and later contributors may reopen settled questions or repeat rejected options.

## Decision

Significant decisions are recorded as Architecture Decision Records (ADRs) in `docs/decisions/`, following the lightweight format popularized by Michael Nygard.

- Files are named `NNNN-short-title.md` with a sequential four-digit number.
- Each ADR contains: title, status (Proposed, Accepted, Superseded, Deprecated), date, context, decision, consequences, and alternatives considered where useful.
- ADRs are immutable once accepted. A changed decision gets a new ADR that supersedes the old one, and the old ADR's status is updated to point to it.
- An ADR records a decision; it does not grant authorization. Authorization still comes from the owner.

## Consequences

- Decisions and their reasoning stay traceable and reviewable.
- Small overhead for each significant decision, which is accepted in exchange for traceability.
- Routine or trivial choices do not need an ADR.

## Alternatives considered

- **Rely on commit messages and pull requests only.** Lower overhead, but reasoning is scattered and hard to find.
- **A single design document.** Easier to read at one point in time, but tends to lose the history of why decisions changed.

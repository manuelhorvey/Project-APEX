# Research Governance

This document defines how research in Project APEX is recorded, classified, reviewed and approved, so that every conclusion can be traced back to its evidence.

## 1. Principles

1. Evidence over assumptions.
2. Reproducibility over undocumented experimentation.
3. Traceability over undocumented decisions.
4. Verified results over claims of success.
5. Explicit authorization over autonomous scope expansion.
6. Simplicity over unnecessary complexity.

## 2. No fabrication

- Never invent, guess or reconstruct citations, authors, titles, publication details, URLs, datasets, statistics or performance figures.
- If a source cannot be located or verified, say so and mark the item as unverified. Do not fill the gap.
- Performance figures quoted from a source must be attributed to that source and labelled as reported, not verified, until they are reproduced independently.
- Results of tests run within Project APEX must come from recorded, reproducible runs. Placeholder or illustrative numbers must never be presented as results.
- Distinguish clearly between what a source claims, what the project has verified, and what is the author's interpretation.

## 3. Traceability fields

Every catalogue entry, literature note, hypothesis and experiment record should include the following fields where applicable. Unknown fields are recorded as "unknown", not guessed.

| Field | Description |
| --- | --- |
| ID | Stable identifier, for example `SRC-0001`, `STR-0001`, `HYP-0001`, `EXP-0001` |
| Title | Name of the source, strategy, hypothesis or experiment |
| Authors / organisation | As stated by the source |
| Publication / venue | Journal, book, working paper series, institutional report, website |
| Date | Publication or last-updated date, if known |
| Source location | URL, DOI or bibliographic reference |
| Accessed | Date the source was consulted |
| Evidence class | One of the categories in section 4 |
| Strategy family | For example trend-following, momentum, breakout, mean reversion, carry, volatility, statistical arbitrage, machine learning |
| Markets and instruments | Asset classes and instruments the evidence covers |
| Timeframe / horizon | Holding period or bar frequency, if stated |
| Rules summary | Entry, exit, sizing and risk rules, as documented |
| Data and sample | Dataset, period and universe used by the source |
| Costs and assumptions | Transaction costs, slippage, financing and other assumptions, if stated |
| Reported results | Figures as reported by the source, clearly attributed |
| Limitations and biases | Known weaknesses, such as survivorship bias, look-ahead bias, overfitting or data snooping |
| Verification status | Reported only, partially checked, or independently reproduced |
| Gate | Gate at which the item was added or last reviewed |
| Reviewer notes | Assessment, open questions and decisions |
| Related IDs | Links to related sources, strategies, hypotheses or experiments |

## 4. Evidence classification

Each source or claim is assigned one primary evidence class. The class describes the nature of the evidence, not whether the strategy works.

| Class | Description | Typical weight |
| --- | --- | --- |
| A. Peer-reviewed academic research | Published in a peer-reviewed journal or equivalent scholarly venue | High, subject to replication and relevance |
| B. Academic preprints and working papers | Scholarly work not yet peer-reviewed (for example SSRN, arXiv, NBER working papers) | Moderate to high |
| C. Institutional and professional research | Research from asset managers, banks, exchanges, index providers or similar organisations, with stated methodology | Moderate to high, watch for commercial incentives |
| D. Independent replication by the project | Results reproduced within Project APEX from recorded data, code and settings | High for the tested conditions, once reviewed |
| E. Practitioner documentation | Books, technical documentation or detailed write-ups by experienced practitioners with transparent rules | Moderate |
| F. Vendor, marketing or promotional material | Claims from product sellers, signal providers or strategy vendors | Low until independently verified |
| G. Anecdotal or unverified claims | Forums, social media, unsourced statements | Very low; usable only as leads for further research |

Additional flags may be attached to any class: `conflict-of-interest`, `no-costs-reported`, `in-sample-only`, `survivorship-risk`, `look-ahead-risk`, `not-reproducible`.

## 5. Research gates

| Gate | Entry condition | Exit deliverable | Approval |
| --- | --- | --- | --- |
| 1. Global scouting | Repository foundation in place | Research catalogue and source catalogue | Owner review |
| 2. Evidence and elimination | Gate 1 approved | Evaluated shortlist with documented exclusions | Owner review |
| 3. Quantitative benchmarking | Gate 2 approved, and experiments separately authorized | Benchmark report on consistent data, costs and validation windows | Owner review |
| 4. System synthesis | Gate 3 approved | Proposed regime-aware multi-strategy design compared with its components | Owner review |
| 5. Final ratification | Gate 4 approved | Definitive specification, validation report, risk rules and implementation blueprint | Explicit owner approval |

Rules:

- A gate starts only after the previous gate's deliverable is approved.
- Approval of a gate does not authorize implementation, experiments beyond that gate, pushes, or trading.
- Negative findings are recorded. A candidate that fails is documented with the reason, not silently dropped.
- If no candidate meets the acceptance requirements, the recommendation is further research.

## 6. Experiments and reproducibility

When experiments are authorized, each one should record: the hypothesis ID, data sources and versions, date ranges, instruments, parameters, cost assumptions, code revision (commit hash), environment (lock file), random seeds where relevant, outputs and interpretation. In-sample and out-of-sample periods must be distinguished, and the number of configurations tried should be recorded to make data-snooping risk visible.

## 7. Multi-agent research orchestration

When research is carried out by several specialist agents, it follows the [multi-agent research orchestration protocol](research-orchestration.md) (adopted 2026-12-25). That protocol governs how work is delegated, reviewed and integrated. It does not change the principles, evidence rules, gates or approval requirements in this document.

## 8. Changes to this document

Changes to research governance require owner approval and are recorded in the changelog.

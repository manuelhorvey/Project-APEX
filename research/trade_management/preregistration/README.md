# Trade-management design and pre-registered evaluation plan (originals)

These two files are committed **verbatim** from the local working directory
`/workspace/apex-tm/`, where they were written on 2026-12-25 and never pushed.
They are placed on record so the original trade-management design and the
pre-registered Phase 3 evaluation plan can be checked against later work.

| File | Original path | Original mtime (UTC = GMT) | SHA-256 |
| --- | --- | --- | --- |
| `design.md` | `/workspace/apex-tm/design.md` | 2026-12-25 17:50:39 | `2827b33b8ac7ed5fe4aaa3652456e922e42d51ecd29546a98a29860d4e01f04e` |
| `PLAN.md` | `/workspace/apex-tm/eval/PLAN.md` | 2026-12-25 17:57:43 | `a5a0b8cd8abe28edb0977581c8f14bda3c1e25015e04c77b91600ddd2ed39779` |

Notes:

- `design.md` is the Phase 1 technical design cited by PR #20 and ADR-0007.
  `docs/research/trade-management-162-runner.md` and
  `research/trade_management/spec.py` describe it as never committed; it existed
  locally the whole time.
- `PLAN.md` declares itself "PRE-REGISTERED BEFORE EXECUTION" and dated
  2026-12-25. Its file timestamp (17:57:43 GMT) precedes the earliest Study B
  evaluation cache file (`/workspace/apex-tm/eval/cache/*.json`, 18:27:13 GMT)
  and the Study A harness commit of PR #27 (21:23:48 GMT).
- Committing these files on 2026-12-31 does not make them contemporaneous Git
  records. The timestamps above are filesystem metadata from the box, not
  cryptographic timestamps.
- The relationship between this plan and the harness committed in PRs #27 and
  #30 is analysed in `../reconciliation/RECONCILIATION.md`.

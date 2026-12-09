# Copilot Instructions

- Keep this project Python-only and compatible with Python 3.10+.
- Keep business rules in `src/loyalty/rules/` or domain services, not in CLI I/O.
- Use `Decimal` for rupee amounts and integer values for points. Reject float
  inputs at monetary boundaries.
- Pass dates explicitly; do not read the system clock from business logic.
- Represent every points balance change with a ledger entry. Do not assign a
  member balance directly.
- Preserve the assignment's BR-01 through BR-05 behavior. For unspecified
  policies, follow `docs/decision-log.md` and update it when assumptions change.
- Add or update focused pytest coverage for every behavior change. Run
  `python -m pytest -q` before reporting completion.
- Do not add a web UI, REST API, database framework, or Part 2 command-file and
  statement workflow without an explicit request. 
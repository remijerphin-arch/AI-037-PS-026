# Decision Log

| ID | Decision | Rationale |
| --- | --- | --- |
| D-01 | Use only the standard library at runtime; pytest is an optional test dependency. | Keeps the core small and portable for a capstone project. |
| D-02 | Store money as `Decimal`; reject floats at transaction boundaries. | Prevents binary floating-point representation errors. |
| D-03 | Partner/online rates are total rates including base earn. The accelerated component is total points minus base points after multiplier and flooring. | Allows BR-03 to cap only the category increment while leaving base earn uncapped. |
| D-04 | Apply each monthly cap as transactions are processed; refunds do not reopen cap capacity. | Preserves deterministic transaction-order cap decisions. |
| D-05 | Tier spend includes all purchase categories and is net of refunds against their original purchases. The 12-month window includes its start date and excludes the evaluation date. | The prompt does not define a separate tier-eligible category list or endpoint convention. |
| D-06 | Demotion changes to the tier implied by current spend after three consecutive monthly evaluations below the current tier threshold. Missing evaluation months reset the streak. | Makes grace-period behavior deterministic when evaluations are run late. |
| D-07 | Milestone rewards are unique per card year. A reward can be revoked within 30 days only if unsettled and wholly available; a revoked threshold is not awarded again that year. | Gives operational meaning to “unpaid” and “do not award repeatedly.” |
| D-08 | Refunds reverse ordinary points proportionally to refunded purchase value, rounded down cumulatively, only from points still available in the original earning lot. | Provides an auditable refund adjustment without permitting negative balances. |
| D-09 | Point lots expire in first-of-month batches after 36 months; redemption is FIFO from eligible lots. | Part 2 defines both the expiry period and lot-level eligibility. |
| D-10 | The CLI accepts deterministic command files and produces monthly statements. | Part 2 requires file-driven command processing and exact-comparison output. |

## Repository Review

Reviewed the three repositories named in the project prompt. Their public
documentation informed the high-level choices around exact arithmetic,
idempotency, append-only reversal entries, and separation of domain operations
from I/O. This project contains an original implementation and does not copy
their source code.

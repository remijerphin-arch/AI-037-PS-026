# AI-037-PS-026

A Python 3.10+ co-branded card loyalty points engine. Part 1 provides validated
domain models, member registration, purchase and refund processing, tier
evaluation, an append-only points ledger, and an interactive command-line
interface. It uses only the Python standard library at runtime.

## Setup

```powershell
python -m pip install -e ".[test]"
```

Run the interactive CLI with `python main.py` or, after installation, `loyalty`.
The CLI stores state in memory for the current process. Enter `help` to see the
commands; all transaction amounts use exact decimal input, and dates are
explicitly supplied as `YYYY-MM-DD`.

Run tests with `python -m pytest -q`.

## Part 2 Scope

The core supports lot-based 36-month expiry, FIFO redemptions, refunds and
negative clawback balances, disputes, member transfers, statements, and a
monthly batch.  Use `python main.py --input commands.txt --output result.txt`
for deterministic command-file processing. The batch command is `MONTHLY
YYYY-MM-01`; it evaluates tiers, expires eligible points, and then generates
statements in that fixed order.

Transfers charge a 2% fee rounded up, deducted from the sender's eligible FIFO
lots in addition to the transferred amount. Transferred lots retain their
source earning date and expiry month.

See [docs/design.md](docs/design.md) for architecture and business-rule details.

# AI-037-PS-026

A co-branded card loyalty points engine written in Python. It provides member
registration, purchase and refund processing, tier evaluation, an append-only
points ledger, and an interactive command-line interface, along with redemption,
dispute, transfer, monthly processing, and statement workflows. A Streamlit
interface is also included.

The CLI and web interface keep program state in memory; data is not persisted
after the process or browser session ends. The application uses exact decimal
arithmetic for rupee amounts and explicitly supplied dates for domain
operations.

## Features

- Register members and calculate points for eligible purchases.
- Process refunds and record point changes in the ledger.
- Evaluate member tiers and monthly earning caps.
- Redeem points, dispute purchases, and transfer points between members.
- Run monthly tier evaluation, point expiry, and statement generation.
- Use the engine through an interactive CLI, command files, or a Streamlit UI.

## Technology Stack

- Python 3.10+
- Streamlit for the web interface
- `Decimal` for monetary calculations
- pytest for automated tests

## Installation

From the project root, install the package and its test dependency:

```powershell
python -m pip install -e ".[test]"
```

This installs the `loyalty` CLI command and the dependencies declared in
`pyproject.toml`.

## Usage

### Command-line interface

Start the interactive CLI from the project root:

```powershell
python main.py
```

After installation, you can also run:

```powershell
loyalty
```

Enter `help` in the CLI to list supported commands. For example:

```text
register MEM-1001 2025-01-01 SILVER AIR-1001 CLASSIC 2025-01-01
spend TXN-1001 MEM-1001 1250.00 BASE 2025-01-02
balance MEM-1001 2025-01-02
```

Dates use `YYYY-MM-DD`. To process one command per line from a file and write
the results to another file:

```powershell
python main.py --input commands.txt --output result.txt
```

### Streamlit interface

Start the web interface from the project root:

```powershell
streamlit run app.py
```

The interface includes dashboard, member registration, transaction, points
operation, and ledger/statement views. Its state is scoped to the current
browser session.

## Testing

Run the test suite from the project root:

```powershell
python -m pytest -q
```

## Documentation

See [docs/design.md](docs/design.md) for architecture and business-rule details
and [docs/decision-log.md](docs/decision-log.md) for recorded policy decisions.

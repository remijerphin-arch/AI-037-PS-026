"""End-to-end golden regression tests against the 15-member, 40-month sample dataset."""

from datetime import date
import io
import json
from pathlib import Path

from loyalty.commands.cli import CommandLineApp
from loyalty.services.merchants import load_members_csv


DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def test_40_month_sample_dataset_matches_expected_statements_for_9_members() -> None:
    app = CommandLineApp()
    members = load_members_csv(app.members, DATA_DIR / "members.csv")
    merchants = app.merchants.load_csv(DATA_DIR / "merchant_map.csv")
    assert len(members) == 15
    assert len(merchants) == 16

    output = io.StringIO()
    with (DATA_DIR / "commands_40m.txt").open("r", encoding="utf-8") as command_stream:
        app.run(command_stream, output)

    lines = [line for line in output.getvalue().splitlines() if line.strip()]
    assert not any(line.startswith("error:") or line.startswith("invalid") for line in lines)

    expected = json.loads((DATA_DIR / "expected_statements_9_members.json").read_text(encoding="utf-8"))
    assert len(expected) == 9
    for member_id, golden_stmt in expected.items():
        actual_stmt = app.monthly.generate_statement(member_id, date(2026, 5, 1))
        serialized = json.loads(json.dumps(actual_stmt.as_dict(), sort_keys=True, default=str))
        assert serialized == golden_stmt


def test_5min_demo_walkthrough_executes_main_flow_and_two_edge_cases() -> None:
    app = CommandLineApp()
    output = io.StringIO()
    with (DATA_DIR / "demo_5min_commands.txt").open("r", encoding="utf-8") as demo_stream:
        app.run(demo_stream, output)

    text = output.getvalue()
    # Edge Case A: <90 days miles redemption blocked
    assert "error: members must be at least 90 days old to redeem miles" in text
    # Edge Case B: Negative clawback balance (-500) offset by +200 future earn -> -300
    assert "member=DEMO-CLAW available=-500 total=-500" in text
    assert "member=DEMO-CLAW available=-300 total=-300" in text

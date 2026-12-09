"""Deterministic statement and tier-history report formatters."""

from __future__ import annotations

from typing import Iterable

from loyalty.models.member import Member
from loyalty.services.monthly import Statement


def format_statement_report(statement: Statement) -> str:
    """Format a monthly member statement as a deterministic text block."""
    buckets_str = (
        ", ".join(f"{bucket}={pts}" for bucket, pts in statement.earned_points_by_bucket)
        if statement.earned_points_by_bucket
        else "NONE"
    )
    history_lines = [
        f"  - {eff_date}: {tier} ({reason})"
        for eff_date, tier, reason in statement.tier_history
    ]
    lines = [
        f"=== MONTHLY STATEMENT | Member: {statement.member_id} | Month: {statement.statement_month.strftime('%Y-%m')} ===",
        f"Tier               : {statement.tier}",
        f"Opening Balance    : {statement.opening_balance}",
        f"Earned Points      : {statement.earned_points} (Buckets: {buckets_str})",
        f"Milestone Bonuses  : {statement.milestone_bonuses}",
        f"Milestone Reversals: {statement.milestone_reversals}",
        f"Transferred In     : {statement.transferred_in_points}",
        f"Expired Points     : {statement.expired_points}",
        f"Redeemed Points    : {statement.redeemed_points}",
        f"Transferred Out    : {statement.transferred_points}",
        f"Transfer Fees      : {statement.transfer_fees}",
        f"Clawed Back Points : {statement.clawed_back_points}",
        f"Closing Balance    : {statement.closing_balance}",
        "Tier History:",
        *history_lines,
    ]
    return "\n".join(lines)


def format_tier_history(member: Member) -> str:
    """Render a member's complete chronological tier history."""
    header = f"Tier History for {member.member_id} (Current Tier: {member.tier.value}):"
    entries = [
        f"  {entry.effective_date.isoformat()} | {entry.tier.value:<8} | {entry.reason}"
        for entry in member.tier_history
    ]
    return "\n".join([header, *entries])


def format_batch_statements(statements: Iterable[Statement]) -> str:
    """Format an ordered collection of monthly statements separated by blank lines."""
    return "\n\n".join(format_statement_report(stmt) for stmt in statements)

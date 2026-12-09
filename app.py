"""Streamlit web interface for the co-branded loyalty points engine.

Run with ``streamlit run app.py``.  The screen layer deliberately delegates all
business decisions to the existing domain services in ``src/loyalty``.
"""

from __future__ import annotations

import sys
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from loyalty.exceptions import LoyaltyError
from loyalty.models.enums import MerchantCategory, RedemptionType, Tier, TransactionType
from loyalty.models.member import Member
from loyalty.models.transaction import Transaction
from loyalty.statements import format_statement_report, format_tier_history
from loyalty.web_state import ProgramState, create_program_state


st.set_page_config(page_title="Loyalty Hub", page_icon="✦", layout="wide")


def state() -> ProgramState:
    if "loyalty_state" not in st.session_state:
        st.session_state.loyalty_state = create_program_state()
    return st.session_state.loyalty_state


def amount(value: str) -> Decimal:
    """Convert UI text to an exact, positive rupee amount."""
    try:
        result = Decimal(value)
    except InvalidOperation as error:
        raise ValueError("Enter a valid decimal amount, such as 1250.00") from error
    if not result.is_finite() or result <= 0:
        raise ValueError("Amount must be greater than zero")
    return result


def member_ids(program: ProgramState) -> list[str]:
    return [member.member_id for member in program.members.all()]


def show_error(action) -> None:
    try:
        action()
    except (LoyaltyError, ValueError, KeyError) as error:
        st.error(str(error))


def dashboard(program: ProgramState) -> None:
    st.title("Loyalty Hub")
    st.caption("A co-branded card loyalty-points workspace. Data remains in this browser session.")
    members = program.members.all()
    total_points = sum(program.ledger.total_balance(member.member_id) for member in members)
    first, second, third = st.columns(3)
    first.metric("Members", len(members))
    second.metric("Points on ledger", total_points)
    third.metric("Ledger entries", len(program.ledger.entries))
    if not members:
        st.info("Register a member to begin.")
        return
    rows = []
    for member in members:
        rows.append({
            "Member": member.member_id,
            "Tier": member.tier.value,
            "Available points": program.ledger.available_balance(member.member_id),
            "Total points": program.ledger.total_balance(member.member_id),
            "Clawback debt": program.ledger.debt(member.member_id),
        })
    st.dataframe(rows, hide_index=True, use_container_width=True)


def register_member(program: ProgramState) -> None:
    st.header("Register member")
    with st.form("register-member", clear_on_submit=True):
        left, right = st.columns(2)
        member_id = left.text_input("Member ID", placeholder="MEM-1001")
        partner_id = right.text_input("Partner membership ID", placeholder="AIR-1001")
        join_date = left.date_input("Join date", value=date.today())
        card_year_start = right.date_input("Card year start", value=date.today())
        tier = left.selectbox("Starting tier", list(Tier), format_func=lambda item: item.value)
        card_variant = right.text_input("Card variant", value="CLASSIC")
        submitted = st.form_submit_button("Register member", type="primary")
    if submitted:
        def register() -> None:
            member = Member(member_id, join_date, tier, partner_id, card_variant, card_year_start)
            program.members.register(member)
            st.success(f"Registered {member.member_id} as {member.tier.value}.")
        show_error(register)


def transactions(program: ProgramState) -> None:
    st.header("Transactions")
    ids = member_ids(program)
    if not ids:
        st.info("Register a member first.")
        return
    purchase_tab, refund_tab = st.tabs(["Purchase", "Refund"])
    with purchase_tab:
        with st.form("purchase", clear_on_submit=True):
            transaction_id = st.text_input("Transaction ID", placeholder="TXN-1001")
            member_id = st.selectbox("Member", ids, key="purchase-member")
            value = st.text_input("Amount (₹)", placeholder="1250.00")
            category = st.selectbox("Category", list(MerchantCategory), format_func=lambda item: item.value)
            when = st.date_input("Transaction date", value=date.today(), key="purchase-date")
            submitted = st.form_submit_button("Record purchase", type="primary")
        if submitted:
            def purchase() -> None:
                result = program.processor.process(Transaction(transaction_id, member_id, when, amount(value), category))
                st.success(f"Recorded {transaction_id}: {result.awarded_points:,} points at {result.tier_used.value} tier.")
            show_error(purchase)
    with refund_tab:
        purchases = [
            processed.transaction.transaction_id for processed in program.processor.transactions.values()
            if processed.transaction.transaction_type is TransactionType.PURCHASE
        ]
        if not purchases:
            st.info("Record a purchase before creating a refund.")
            return
        with st.form("refund", clear_on_submit=True):
            transaction_id = st.text_input("Refund transaction ID", placeholder="REF-1001")
            purchase_id = st.selectbox("Original purchase", purchases)
            original = program.processor.transactions[purchase_id].transaction
            st.caption(f"Member: {original.member_id} · Original amount: ₹{original.amount}")
            value = st.text_input("Refund amount (₹)", placeholder="250.00")
            when = st.date_input("Refund date", value=date.today())
            submitted = st.form_submit_button("Record refund", type="primary")
        if submitted:
            def refund() -> None:
                result = program.processor.process(Transaction(
                    transaction_id, original.member_id, when, amount(value), TransactionType.REFUND,
                    reference_transaction_id=purchase_id,
                ))
                st.success(f"Recorded {transaction_id}: reversed {result.reversed_points:,} points.")
            show_error(refund)


def operations(program: ProgramState) -> None:
    st.header("Points operations")
    ids = member_ids(program)
    if not ids:
        st.info("Register a member first.")
        return
    redeem_tab, dispute_tab, transfer_tab, monthly_tab = st.tabs(
        ["Redeem", "Disputes", "Transfer", "Monthly batch"]
    )
    with redeem_tab:
        with st.form("redeem", clear_on_submit=True):
            member_id = st.selectbox("Member", ids, key="redeem-member")
            kind = st.selectbox("Reward", list(RedemptionType), format_func=lambda item: item.value)
            points = st.number_input("Points", min_value=1, step=100)
            redemption_id = st.text_input("Redemption ID", placeholder="RED-1001")
            when = st.date_input("Redemption date", value=date.today())
            submitted = st.form_submit_button("Redeem points", type="primary")
        if submitted:
            def redeem() -> None:
                result = program.redemptions.redeem(member_id, kind, int(points), redemption_id, when)
                st.success(f"Redeemed {result.points:,} points. Reward value: {result.value}")
            show_error(redeem)
    with dispute_tab:
        purchases = [
            processed.transaction.transaction_id
            for processed in program.processor.transactions.values()
            if processed.transaction.transaction_type is TransactionType.PURCHASE
        ]
        if not purchases:
            st.info("Record a purchase before opening a dispute.")
        else:
            with st.form("open-dispute", clear_on_submit=True):
                dispute_id = st.text_input("Dispute ID", placeholder="DSP-1001")
                purchase_id = st.selectbox("Disputed purchase", purchases)
                disputed_tx = program.processor.transactions[purchase_id].transaction
                st.caption(f"Member: {disputed_tx.member_id} · Purchase amount: ₹{disputed_tx.amount}")
                when = st.date_input("Dispute date", value=date.today(), key="dispute-date")
                open_submitted = st.form_submit_button("Freeze disputed points", type="primary")
            if open_submitted:
                def open_dispute() -> None:
                    program.disputes.dispute(dispute_id, disputed_tx.member_id, purchase_id, when)
                    st.success(f"Opened dispute {dispute_id} and froze points for {purchase_id}.")
                show_error(open_dispute)
        open_disputes = [d_id for d_id, d in program.disputes.disputes.items() if not d.resolved]
        if open_disputes:
            with st.form("resolve-dispute", clear_on_submit=True):
                resolve_id = st.selectbox("Open dispute to resolve", open_disputes)
                outcome = st.selectbox("Resolution outcome", ["FOR_MEMBER", "AGAINST_MEMBER"])
                resolve_when = st.date_input("Resolution date", value=date.today(), key="resolve-date")
                resolve_submitted = st.form_submit_button("Resolve dispute")
            if resolve_submitted:
                def resolve_dispute() -> None:
                    rev = program.disputes.resolve(resolve_id, outcome == "FOR_MEMBER", resolve_when)
                    st.success(f"Resolved {resolve_id} ({outcome}); reversed points: {rev:,}.")
                show_error(resolve_dispute)
    with transfer_tab:
        with st.form("transfer", clear_on_submit=True):
            transfer_id = st.text_input("Transfer ID", placeholder="TRF-1001")
            sender = st.selectbox("Sender", ids)
            recipient = st.selectbox("Recipient", ids, index=min(1, len(ids) - 1))
            points = st.number_input("Points to transfer", min_value=1, step=100, key="transfer-points")
            when = st.date_input("Transfer date", value=date.today())
            submitted = st.form_submit_button("Transfer points", type="primary")
        if submitted:
            def transfer() -> None:
                if sender == recipient:
                    raise ValueError("Sender and recipient must be different members")
                fee = program.transfers.transfer(transfer_id, sender, recipient, int(points), when)
                st.success(f"Transferred {int(points):,} points; fee: {fee:,} points.")
            show_error(transfer)
    with monthly_tab:
        month = st.date_input("First day of the processing month", value=date.today().replace(day=1))
        if st.button("Run monthly processing", type="primary"):
            def run_monthly() -> None:
                statements = program.monthly.run(month)
                st.success(f"Processed {len(statements)} member statement(s).")
            show_error(run_monthly)


def ledger_view(program: ProgramState) -> None:
    st.header("Ledger & statements")
    ids = member_ids(program)
    if not ids:
        st.info("Register a member first.")
        return
    member_id = st.selectbox("Member", ids, key="ledger-member")
    as_of = st.date_input("Settle balance as of", value=date.today(), key="balance-date")
    program.ledger.settle_due(as_of)
    first, second, third = st.columns(3)
    first.metric("Available", f"{program.ledger.available_balance(member_id):,} pts")
    second.metric("Total", f"{program.ledger.total_balance(member_id):,} pts")
    third.metric("Debt", f"{program.ledger.debt(member_id):,} pts")
    entries = [entry for entry in program.ledger.entries if entry.member_id == member_id]
    if entries:
        st.subheader("Entries")
        st.dataframe([{
            "Date": entry.occurred_on, "Type": entry.entry_type.value, "Points": entry.points_delta,
            "Frozen": entry.frozen_delta, "Transaction": entry.transaction_id, "Lot": entry.lot_id,
        } for entry in reversed(entries)], hide_index=True, use_container_width=True)
    st.subheader("Statement & Tier History")
    st.code(format_tier_history(program.members.get(member_id)), language="text")
    statement_month = st.date_input("Statement month (first day)", value=date.today().replace(day=1))
    if st.button("Generate statement"):
        def statement() -> None:
            result = program.monthly.generate_statement(member_id, statement_month)
            st.code(format_statement_report(result), language="text")
            st.json(result.as_dict())
        show_error(statement)


program = state()
with st.sidebar:
    st.title("✦ Loyalty Hub")
    page = st.radio("Navigate", ["Dashboard", "Members", "Transactions", "Operations", "Ledger"])
    st.divider()
    if st.button("Start a new session"):
        st.session_state.loyalty_state = create_program_state()
        st.rerun()

if page == "Dashboard":
    dashboard(program)
elif page == "Members":
    register_member(program)
elif page == "Transactions":
    transactions(program)
elif page == "Operations":
    operations(program)
else:
    ledger_view(program)

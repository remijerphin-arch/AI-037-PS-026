"""Interactive and file-driven command processor for the loyalty engine."""

import argparse
import json
import shlex
import sys
from datetime import date
from decimal import Decimal
from typing import TextIO

from loyalty.exceptions import LoyaltyError
from loyalty.ledger.ledger import Ledger
from loyalty.models.enums import MerchantCategory, RedemptionType, Tier, TransactionType
from loyalty.models.member import Member
from loyalty.models.transaction import Transaction
from loyalty.services.members import MemberRegistry
from loyalty.services.merchants import (
    MerchantDirectory,
    MerchantProfile,
    load_members_csv,
    parse_bool_flag,
)
from loyalty.services.monthly import MonthlyJob
from loyalty.services.operations import DisputeService, RedemptionService, TransferService
from loyalty.services.tiers import TierManager
from loyalty.services.transactions import TransactionProcessor


HELP_TEXT = """Commands:
  register <member_id> <join_date> <tier> <partner_id> <card_variant> <card_year_start>
  merchant <merchant_id> <category> <is_partner:true|false> [name]
  spend <transaction_id> <member_id> <amount> <category_or_merchant> <date> [partner_flag]
  refund <transaction_id> <member_id> <amount> <purchase_id> <date>
  redeem <member_id> <AIRLINE_MILES|VOUCHER|STATEMENT_CREDIT> <points> <redemption_id> <date>
  dispute <dispute_id> <member_id> <purchase_id> <date>
  resolve <dispute_id> <FOR_MEMBER|AGAINST_MEMBER> <date>
  transfer <transfer_id> <sender_id> <recipient_id> <points> <date>
  monthly <first_of_month>
  statement <member_id> <first_of_month>
  statement_report <member_id> <first_of_month>
  tier_history <member_id>
  help
  exit

Dates use YYYY-MM-DD. Categories: BASE, PARTNER, ONLINE, FUEL, RENT,
WALLET_LOAD, EMI_CONVERSION, GOVERNMENT.
"""


class CommandLineApp:
    def __init__(self) -> None:
        self.members = MemberRegistry()
        self.merchants = MerchantDirectory()
        self.ledger = Ledger()
        self.processor = TransactionProcessor(self.members, self.ledger)
        self.tiers = TierManager(self.ledger)
        self.redemptions = RedemptionService(self.members, self.ledger)
        self.disputes = DisputeService(self.processor)
        self.transfers = TransferService(self.members, self.ledger)
        self.monthly = MonthlyJob(self.members, self.ledger, self.processor, self.tiers)

    def run(self, input_stream: TextIO = sys.stdin, output_stream: TextIO = sys.stdout) -> None:
        for line in input_stream:
            result = self.execute(line)
            if result is None:
                break
            if result:
                print(result, file=output_stream)

    def execute(self, line: str) -> str | None:
        try:
            parts = shlex.split(line, comments=True)
            if not parts:
                return ""
            command, *args = parts
            command = command.lower()
            if command == "exit":
                return None
            if command == "help":
                return HELP_TEXT.rstrip()
            if command == "register" and len(args) in (6, 7):
                programme_id = args[6] if len(args) == 7 else "DEFAULT"
                member = Member(
                    args[0],
                    date.fromisoformat(args[1]),
                    Tier(args[2].upper()),
                    args[3],
                    args[4],
                    date.fromisoformat(args[5]),
                    programme_id=programme_id,
                )
                self.members.register(member)
                return f"registered {member.member_id} tier={member.tier.value}"
            if command == "merchant" and len(args) in (3, 4):
                merchant = MerchantProfile(
                    merchant_id=args[0],
                    category=MerchantCategory(args[1].upper()),
                    is_partner=parse_bool_flag(args[2]),
                    name=args[3] if len(args) == 4 else "",
                )
                self.merchants.register(merchant)
                return (
                    f"registered merchant {merchant.merchant_id} "
                    f"effective_category={merchant.effective_category.value}"
                )
            if command in ("purchase", "spend") and len(args) in (5, 6):
                partner_flag = parse_bool_flag(args[5]) if len(args) == 6 else None
                resolved_category = self.merchants.resolve_category(
                    args[3], partner_flag=partner_flag
                )
                result = self.processor.process(
                    Transaction(
                        args[0],
                        args[1],
                        date.fromisoformat(args[4]),
                        Decimal(args[2]),
                        resolved_category,
                    )
                )
                return f"processed {args[0]} points={result.awarded_points} tier={result.tier_used.value}"
            if command == "refund" and len(args) == 5:
                result = self.processor.process(
                    Transaction(
                        args[0],
                        args[1],
                        date.fromisoformat(args[4]),
                        Decimal(args[2]),
                        transaction_type=TransactionType.REFUND,
                        reference_transaction_id=args[3],
                    )
                )
                return f"processed {args[0]} reversed_points={result.reversed_points}"
            if command == "redeem" and len(args) == 5:
                result = self.redemptions.redeem(
                    args[0],
                    RedemptionType(args[1].upper()),
                    int(args[2]),
                    args[3],
                    date.fromisoformat(args[4]),
                )
                return f"redeemed {result.points} points for {result.member_id} value={result.value}"
            # Part 1's generic form remains supported for old command files.
            if command == "redeem" and len(args) == 4:
                when = date.fromisoformat(args[3])
                self.processor.available_balance(args[0], when)
                self.ledger.redeem(args[0], int(args[1]), args[2], when)
                return f"redeemed {args[1]} points for {args[0]}"
            if command == "evaluate" and len(args) == 2:
                member = self.members.get(args[0])
                history = [item.transaction for item in self.processor.transactions.values()]
                tier = self.tiers.evaluate(member, date.fromisoformat(args[1]), history)
                return f"evaluated {member.member_id} tier={tier.value}"
            if command == "balance" and len(args) == 2:
                available = self.processor.available_balance(args[0], date.fromisoformat(args[1]))
                total = self.ledger.total_balance(args[0])
                return f"member={args[0]} available={available} total={total}"
            if command == "dispute" and len(args) == 4:
                self.disputes.dispute(args[0], args[1], args[2], date.fromisoformat(args[3]))
                return f"disputed {args[2]}"
            if command == "resolve" and len(args) == 3:
                outcome = args[1].upper()
                if outcome not in ("FOR_MEMBER", "AGAINST_MEMBER"):
                    raise ValueError("resolution must be FOR_MEMBER or AGAINST_MEMBER")
                reversed_points = self.disputes.resolve(
                    args[0], outcome == "FOR_MEMBER", date.fromisoformat(args[2])
                )
                return f"resolved {args[0]} reversed_points={reversed_points}"
            if command == "transfer" and len(args) == 5:
                fee = self.transfers.transfer(
                    args[0], args[1], args[2], int(args[3]), date.fromisoformat(args[4])
                )
                return f"transferred {args[3]} points fee={fee}"
            if command == "monthly" and len(args) == 1:
                statements = self.monthly.run(date.fromisoformat(args[0]))
                return f"monthly processed statements={len(statements)}"
            if command == "statement" and len(args) == 2:
                statement = self.monthly.generate_statement(args[0], date.fromisoformat(args[1]))
                return json.dumps(
                    statement.as_dict(), sort_keys=True, default=str, separators=(",", ":")
                )
            if command == "statement_report" and len(args) == 2:
                from loyalty.statements import format_statement_report

                statement = self.monthly.generate_statement(args[0], date.fromisoformat(args[1]))
                return format_statement_report(statement)
            if command == "tier_history" and len(args) == 1:
                from loyalty.statements import format_tier_history

                member = self.members.get(args[0])
                return format_tier_history(member)
            return "invalid command or arguments; enter 'help' for usage"
        except (LoyaltyError, ValueError, KeyError) as error:
            return f"error: {error}"


def main() -> int:
    parser = argparse.ArgumentParser(description="Co-branded card loyalty points engine")
    parser.add_argument("--version", action="version", version="AI-037-PS-026 0.1.0")
    parser.add_argument("--members", help="optional CSV file of initial member registrations")
    parser.add_argument("--merchants", help="optional CSV file mapping merchant IDs to categories")
    parser.add_argument("--input", type=argparse.FileType("r"), help="command file (one command per line)")
    parser.add_argument("--output", type=argparse.FileType("w"), help="output file")
    args = parser.parse_args()
    app = CommandLineApp()
    if args.members:
        load_members_csv(app.members, args.members)
    if args.merchants:
        app.merchants.load_csv(args.merchants)
    app.run(args.input or sys.stdin, args.output or sys.stdout)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

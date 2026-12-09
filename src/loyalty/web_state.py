"""Shared in-memory service graph used by the Streamlit interface."""

from dataclasses import dataclass, field

from loyalty.ledger.ledger import Ledger
from loyalty.services.members import MemberRegistry
from loyalty.services.merchants import MerchantDirectory
from loyalty.services.monthly import MonthlyJob
from loyalty.services.operations import DisputeService, RedemptionService, TransferService
from loyalty.services.tiers import TierManager
from loyalty.services.transactions import TransactionProcessor


@dataclass(slots=True)
class ProgramState:
    members: MemberRegistry
    ledger: Ledger
    processor: TransactionProcessor
    tiers: TierManager
    redemptions: RedemptionService
    disputes: DisputeService
    transfers: TransferService
    monthly: MonthlyJob
    merchants: MerchantDirectory = field(default_factory=MerchantDirectory)


def create_program_state() -> ProgramState:
    """Build all existing services over one shared registry and ledger."""
    members = MemberRegistry()
    merchants = MerchantDirectory()
    ledger = Ledger()
    processor = TransactionProcessor(members, ledger)
    tiers = TierManager(ledger)
    redemptions = RedemptionService(members, ledger)
    disputes = DisputeService(processor)
    transfers = TransferService(members, ledger)
    monthly = MonthlyJob(members, ledger, processor, tiers)
    return ProgramState(
        members,
        ledger,
        processor,
        tiers,
        redemptions,
        disputes,
        transfers,
        monthly,
        merchants,
    )

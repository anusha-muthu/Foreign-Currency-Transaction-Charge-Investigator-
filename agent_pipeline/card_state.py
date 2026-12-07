from typing import TypedDict

from pydantic import BaseModel, Field


class CardCaseState(TypedDict, total=False):
    # Collected from the customer
    purchase_amount: str
    purchase_currency: str
    account_currency: str
    purchase_date: str
    posting_date: str
    actual_amount: str
    actual_currency: str
    transaction_status: str
    card_product: str
    issuer: str
    merchant_converted: bool
    latest_user_message: str
    clarification_question: str
    next_step: str
    processing_date: str
    fee_rules: dict
    processing_date_unknown: bool
    
    # Filled by workflow nodes
    missing_details: list[str]
    policy_evidence: list[dict]
    conversion_date: str
    rate_result: dict
    calculation_result: dict
    final_response: str
    calculation_error: str


REQUIRED_FIELDS = (
    "purchase_amount",
    "purchase_currency",
    "account_currency",
    "purchase_date",
    "actual_amount",
    "actual_currency",
    "transaction_status",
)


def find_missing_details(state: CardCaseState) -> list[str]:
    return [
        field
        for field in REQUIRED_FIELDS
        if not state.get(field)
        or (
            isinstance(state.get(field), str)
            and not state[field].strip()
        )
    ]


class TransactionIntake(BaseModel):
    purchase_amount: str | None = Field(
        default=None, description="Purchase amount, only if stated"
    )
    purchase_currency: str | None = Field(
        default=None, description="Purchase currency, only if stated"
    )
    account_currency: str | None = Field(
        default=None, description="Billing/account currency, only if stated"
    )
    purchase_date: str | None = Field(
        default=None, description="Purchase date as YYYY-MM-DD, only if clear"
    )
    processing_date: str | None = Field(
    default=None,
    description="Network processing date as YYYY-MM-DD, only if explicitly stated",
    )
    posting_date: str | None = Field(default=None)
    actual_amount: str | None = Field(default=None)
    actual_currency: str | None = Field(default=None)
    transaction_status: str | None = Field(default=None)
    card_product: str | None = Field(default=None)
    issuer: str | None = Field(default=None)
    merchant_converted: bool | None = Field(
        default=None,
        description="True only if the customer says the merchant or ATM converted the amount",
    )
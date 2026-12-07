from copy import deepcopy
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4


class CardDiscrepancySession:
    """One card-transaction investigation. Records are held in memory."""

    ALLOWED_FIELDS = {
        "purchase_amount",
        "purchase_currency",
        "account_currency",
        "purchase_date",
        "posting_date",
        "actual_deducted_amount",
        "actual_currency",
        "card_product",
        "card_network",
        "transaction_status",
        "dcc_used",
    }

    REQUIRED_FIELDS = {
        "purchase_amount",
        "purchase_currency",
        "account_currency",
        "purchase_date",
        "actual_deducted_amount",
        "actual_currency",
        "transaction_status",
    }

    def __init__(self):
        self.reset()

    def reset(self):
        self.transaction = {}
        self.rate_result = None
        self.policy_result = None
        self.calculation_result = None
        self.additional_missing_information = []
        self.summaries = []

    def set_transaction(self, details):
        """Store allowed transaction details; reject unknown or sensitive fields."""
        unknown = set(details) - self.ALLOWED_FIELDS
        if unknown:
            raise ValueError(
                f"Unsupported transaction fields: {sorted(unknown)}"
            )

        normalized = {}

        for field, value in details.items():
            if value is None or value == "":
                continue

            if field in {"purchase_amount", "actual_deducted_amount"}:
                try:
                    amount = Decimal(str(value))
                except InvalidOperation:
                    raise ValueError(f"{field} must be a valid amount.")

                if not amount.is_finite() or amount < 0:
                    raise ValueError(f"{field} must be a non-negative amount.")

                # Keep monetary values as strings to avoid float rounding.
                normalized[field] = format(amount, "f")

            elif field in {
                "purchase_currency",
                "account_currency",
                "actual_currency",
            }:
                currency = str(value).upper()
                if len(currency) != 3 or not currency.isalpha():
                    raise ValueError(f"{field} must be a 3-letter currency code.")
                normalized[field] = currency

            elif field == "transaction_status":
                status = str(value).upper()
                if status not in {"PENDING", "POSTED", "REVERSED", "REFUNDED"}:
                    raise ValueError("Unsupported transaction status.")
                normalized[field] = status

            else:
                normalized[field] = value

        self.transaction.update(normalized)

    def set_rate_result(self, result):
        """Store the structured result returned by the approved rate tool."""
        self.rate_result = deepcopy(result)

    def set_policy_result(self, result):
        """Store the matching policy rule and its citation."""
        self.policy_result = deepcopy(result)

    def set_calculation_result(self, result):
        """Store the deterministic calculator's breakdown and comparison."""
        self.calculation_result = deepcopy(result)

    def add_missing_information(self, item):
        if item not in self.additional_missing_information:
            self.additional_missing_information.append(item)

    def prepare_summary(self):
        if not self.transaction:
            return {
                "status": "REJECTED",
                "reason": "No transaction details have been recorded.",
            }

        missing = [
            field
            for field in sorted(self.REQUIRED_FIELDS)
            if field not in self.transaction
        ]
        missing.extend(self.additional_missing_information)

        if self.calculation_result is None:
            missing.append(
                "A validated rate, matching card policy, and calculation result"
            )

        draft = {
            "summary_id": "card-case-" + uuid4().hex[:12],
            "status": "DRAFT",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "transaction": deepcopy(self.transaction),
            "rate_evidence": deepcopy(self.rate_result),
            "policy_evidence": deepcopy(self.policy_result),
            "calculation": deepcopy(self.calculation_result),
            "missing_information": list(dict.fromkeys(missing)),
            "explanation_status": (
                "NEEDS_INFORMATION" if missing else "READY_FOR_REVIEW"
            ),
            "root_cause": "Not established unless supported by the evidence.",
            "dispute_submitted": False,
        }

        self.summaries.append(draft)

        return {
            "status": "DRAFT_PREPARED",
            "summary_id": draft["summary_id"],
            "explanation_status": draft["explanation_status"],
            "missing_information": draft["missing_information"],
            "dispute_submitted": False,
        }


def format_summary(draft):
    lines = [
        "Card transaction review — DRAFT",
        f"Summary ID: {draft['summary_id']}",
        f"Created: {draft['created_at']}",
        "",
        "Transaction details:",
    ]

    for field, value in draft["transaction"].items():
        lines.append(f"- {field}: {value}")

    lines.extend(["", "Rate evidence:", str(draft["rate_evidence"])])
    lines.extend(["", "Card policy evidence:", str(draft["policy_evidence"])])
    lines.extend(["", "Calculation:", str(draft["calculation"])])

    lines.extend(["", "Information still needed:"])
    if draft["missing_information"]:
        lines.extend(f"- {item}" for item in draft["missing_information"])
    else:
        lines.append("- None identified.")

    lines.extend([
        "",
        f"Root cause: {draft['root_cause']}",
        "No dispute has been submitted.",
    ])

    return "\n".join(lines)
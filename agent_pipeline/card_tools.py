import asyncio
import json
from typing import Literal

from pydantic import BaseModel, Field
from iat_agent.lambdas.lambda_type import LambdaFunction

from agent_pipeline.card_discrepancy_session import CardDiscrepancySession
from agent_pipeline.card_calculations import calculate_expected_deduction
from retrieval_pipeline.card_retrieval import (
    search_card_policy,
    get_card_fee_rules,
    get_card_policy_section,
)
from retrieval_pipeline.exchange_rates import get_exchange_rate


def to_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def save_session_result(session, method_name: str, result) -> None:
    if isinstance(session, CardDiscrepancySession):
        setter = getattr(session, method_name, None)
        if callable(setter):
            setter(result)


class SearchCardPolicyInput(BaseModel):
    question: str = Field(
        min_length=1,
        description="Question about card fees, conversion rules, or policy scope.",
    )


class CardPolicySectionInput(BaseModel):
    document_id: str = Field(min_length=1)
    original_page: int = Field(ge=1)


class CardFeeRulesInput(BaseModel):
    card_product: str = Field(min_length=1)
    transaction_type: str = Field(min_length=1)
    policy_date: str = Field(
        min_length=1,
        description="Date used to select the effective policy, in YYYY-MM-DD format.",
    )


class ExchangeRateInput(BaseModel):
    from_currency: str = Field(min_length=3, max_length=3)
    to_currency: str = Field(min_length=3, max_length=3)
    conversion_date: str = Field(min_length=1)
    card_network: str = Field(min_length=1)


class CalculateDeductionInput(BaseModel):
    purchase_amount: str
    exchange_rate: str
    fee_percent: str
    fee_basis: str
    fixed_fee: str
    other_fees: str
    actual_deducted_amount: str
    rounding_rule: str


class SearchCardPolicy(LambdaFunction):
    def __call__(self, question: str) -> str:
        result = asyncio.run(search_card_policy(question=question, limit=3))

        if result.get("status") != "CANDIDATES":
            return to_json(result)

        passages = []
        for passage in result.get("results", []):
            passages.append({
                "text": passage.get("text"),
                "document_id": passage.get("document_id"),
                "original_page": passage.get("original_page"),
                "source_reference": passage.get("source_reference"),
                "title": passage.get("document_title") or passage.get("title"),
                "product_name": passage.get("product_name"),
                "effective_from": passage.get("effective_from"),
                "effective_to": passage.get("effective_to"),
            })

        return to_json({
            "status": result["status"],
            "results": passages,
        })


class GetCardPolicySection(LambdaFunction):
    def __call__(self, document_id: str, original_page: int) -> str:
        result = get_card_policy_section(
            document_id=document_id,
            original_page=original_page,
        )
        return to_json({"status": "FOUND", **result})


class GetCardFeeRules(LambdaFunction):
    def __call__(
        self,
        card_product: str,
        transaction_type: str,
        policy_date: str,
    ) -> str:
        result = get_card_fee_rules(
            card_product=card_product,
            transaction_type=transaction_type,
            policy_date=policy_date,
        )
        save_session_result(self.config, "set_policy_result", result)
        return to_json(result)


class GetExchangeRate(LambdaFunction):
    def __call__(
        self,
        from_currency: str,
        to_currency: str,
        conversion_date: str,
        card_network: str,
    ) -> str:
        result = asyncio.run(
            get_exchange_rate(
                from_currency=from_currency,
                to_currency=to_currency,
                conversion_date=conversion_date,
                card_network=card_network,
            )
        )
        save_session_result(self.config, "set_rate_result", result)
        return to_json(result)


class CalculateExpectedDeduction(LambdaFunction):
    def __call__(
        self,
        purchase_amount: str,
        exchange_rate: str,
        fee_percent: str,
        fee_basis: str,
        fixed_fee: str,
        other_fees: str,
        actual_deducted_amount: str,
        rounding_rule: str,
    ) -> str:
        # Pass strings to the calculator so it can validate malformed values
        # and return its own useful error message.
        result = calculate_expected_deduction(
            purchase_amount=purchase_amount,
            exchange_rate=exchange_rate,
            fee_percent=fee_percent,
            fee_basis=fee_basis,
            fixed_fee=fixed_fee,
            other_fees=other_fees,
            actual_deducted_amount=actual_deducted_amount,
            rounding_rule=rounding_rule,
        )
        save_session_result(
            self.config,
            "set_calculation_result",
            result,
        )
        return to_json(result)


class PrepareCardInvestigationSummary(LambdaFunction):
    def __call__(self) -> str:
        if not isinstance(self.config, CardDiscrepancySession):
            raise RuntimeError(
                "The summary tool has no card investigation session."
            )

        return to_json(self.config.prepare_summary())
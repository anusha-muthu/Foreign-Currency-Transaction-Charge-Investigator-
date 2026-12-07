from agent_pipeline.card_calculations import calculate_expected_deduction
from agent_pipeline.card_state import CardCaseState


def card_calculation_node(state: CardCaseState) -> dict:
    rate = state.get("rate_result", {})
    fee = state.get("fee_rules", {})

    if not all(rate.get(key) for key in ("rate", "effective_date", "source_reference")):
        return {"calculation_result": {}, "next_step": "rate_unavailable"}

    if not all(fee.get(key) is not None for key in (
        "fee_percent", "fee_basis", "fixed_fee", "rounding_rule"
    )):
        return {"calculation_result": {}, "next_step": "fee_rule_unavailable"}

    try:
        calculation = calculate_expected_deduction(
            purchase_amount=state["purchase_amount"],
            exchange_rate=rate["rate"],
            fee_percent=fee["fee_percent"],
            fee_basis=fee["fee_basis"],
            fixed_fee=fee["fixed_fee"],
            other_fees=fee.get("other_fees", "0"),
            actual_deducted_amount=state["actual_amount"],
            rounding_rule=fee["rounding_rule"],
        )
    except (KeyError, TypeError, ValueError) as error:
        print("[Calculation input error]", repr(error))
        return {
            "calculation_result": {},
            "calculation_error": str(error),
            "next_step": "calculation_input_invalid",
        }

    calculation["currency"] = state["account_currency"]
    return {
        "calculation_result": calculation,
        "next_step": "explain",
    }
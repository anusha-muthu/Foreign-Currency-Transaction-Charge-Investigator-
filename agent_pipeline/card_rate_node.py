from agent_pipeline.card_state import CardCaseState
from retrieval_pipeline.exchange_rates import get_exchange_rate


async def card_rate_node(state: CardCaseState) -> dict:
    conversion_date = state.get("conversion_date")

    if not conversion_date:
        return {
            "rate_result": {},
            "next_step": "conversion_date_unknown",
        }

    result = await get_exchange_rate(
        from_currency=state["purchase_currency"],
        to_currency=state["account_currency"],
        conversion_date=conversion_date,
    )

    if result.get("status") != "FOUND":
        return {
            "rate_result": result,
            "next_step": "rate_unavailable",
        }

    # ExchangeRate-API provides a reference rate, not the card's
    # confirmed issuer or network settlement rate.
    result["rate_type"] = "reference_estimate"

    return {
        "rate_result": result,
        "next_step": "calculate",
    }
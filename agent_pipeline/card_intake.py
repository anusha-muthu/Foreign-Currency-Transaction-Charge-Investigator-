import re

from agent_pipeline.card_state import (
    CardCaseState,
    TransactionIntake,
    find_missing_details,
)


FIELD_LABELS = {
    "purchase_amount": "purchase amount and currency",
    "purchase_currency": "purchase currency",
    "account_currency": "account currency",
    "purchase_date": "purchase date, including year",
    "actual_amount": "amount deducted",
    "actual_currency": "currency deducted",
    "card_product": "card product",
    "transaction_status": "whether the transaction is pending or posted",
}


def clean_amount(value):
    if value is None:
        return None

    match = re.search(r"\d[\d,]*(?:\.\d+)?", str(value))
    return match.group(0).replace(",", "") if match else None

async def intake_node(state: CardCaseState, intake_llm) -> dict:
    message = state.get("latest_user_message", "").strip()
    if not message:
        raise ValueError("No customer message was provided.")

    extractor = intake_llm.with_structured_output(TransactionIntake)
    previous_question = state.get("clarification_question", "")

    extracted = await extractor.ainvoke([
        (
            "system",
            "Extract transaction details explicitly stated in the current reply. "
            "Use the previous assistant question to understand what the reply "
            "refers to. If the assistant asked for the processing date and the "
            "customer gives a date, set processing_date to YYYY-MM-DD. Do not "
            "assign that date to purchase_date unless the customer says it is "
            "the purchase date. Do not infer missing values.",
        ),
        (
            "user",
            f"Previous assistant question: {previous_question}\n"
            f"Current customer reply: {message}",
        ),
    ])

    updates = {
        key: value
        for key, value in extracted.model_dump().items()
        if value is not None
    }

    previous_question = state.get("clarification_question", "").casefold()
    reply = message.casefold().strip()
    normalized_reply = re.sub(r"[.!?]+$", "", reply).strip()

    unknown_replies = {
        "no",
        "i don't know",
        "i do not know",
        "don't know",
        "not sure",
        "i'm not sure",
        "unknown",
    }

    if (
        "processing date" in previous_question
        and (
            normalized_reply in unknown_replies
            or normalized_reply.startswith("no,")
        )
    ):
        updates["processing_date_unknown"] = True

    for field in ("purchase_amount", "actual_amount"):
        if field in updates:
            updates[field] = clean_amount(updates[field])

    merged = {**state, **updates}
    missing = find_missing_details(merged)

    if missing:
        labels = [FIELD_LABELS.get(name, name) for name in missing]
        return {
            **updates,
            "missing_details": missing,
            "next_step": "ask_customer",
            "clarification_question": (
                "To check this, please provide your "
                + ", ".join(labels)
                + "."
            ),
        }

    return {
        **updates,
        "missing_details": [],
        "next_step": "policy_lookup",
        "clarification_question": "",
    }
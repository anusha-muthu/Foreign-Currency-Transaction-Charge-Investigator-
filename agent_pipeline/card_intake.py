import re
from datetime import date, datetime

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


def normalize_iso_date(value):
    """Convert common unambiguous date formats to YYYY-MM-DD."""
    text = str(value).strip()
    text = re.sub(r"(?<=\d)(st|nd|rd|th)\b", "", text, flags=re.IGNORECASE)
    text = text.replace(",", " ")
    text = " ".join(text.split())

    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        pass

    for date_format in (
        "%d %B %Y",  # 20 November 2026
        "%d %b %Y",  # 20 Nov 2026
        "%B %d %Y",  # November 20 2026
        "%b %d %Y",  # Nov 20 2026
    ):
        try:
            return datetime.strptime(text, date_format).date().isoformat()
        except ValueError:
            continue

    raise ValueError(f"Could not understand date: {value!r}")


async def intake_node(state: CardCaseState, intake_llm) -> dict:
    message = state.get("latest_user_message", "").strip()
    if not message:
        raise ValueError("No customer message was provided.")

    # General evidence questions should reach policy retrieval without
    # requiring the customer to provide transaction details first.
    message_lower = message.casefold()
    evidence_question = (
        "evidence" in message_lower
        and any(
            word in message_lower
            for word in ("what", "which", "required", "need")
        )
    )

    if evidence_question:
        return {
            "next_step": "evidence_question",
            "clarification_question": "",
        }

    previous_question = state.get("clarification_question", "")

    extractor = intake_llm.with_structured_output(TransactionIntake)
    extracted = await extractor.ainvoke([
        (
            "system",
            "Extract transaction details explicitly stated in the current reply. "
            "Use the previous assistant question to understand the reply. "
            "Normalize clear dates to YYYY-MM-DD. If the assistant asked for "
            "the processing date and the customer gives a date, set "
            "processing_date to that date. Do not assign it to purchase_date "
            "unless the customer says it is the purchase date. Do not infer "
            "missing values.",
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

    normalized_reply = re.sub(r"[.!?]+$", "", message.casefold().strip())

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
        "processing date" in previous_question.casefold()
        and (
            normalized_reply in unknown_replies
            or normalized_reply.startswith("no,")
        )
    ):
        updates["processing_date_unknown"] = True

    for field in ("purchase_amount", "actual_amount"):
        if field in updates:
            updates[field] = clean_amount(updates[field])

    invalid_date_fields = []

    for field in ("purchase_date", "posting_date", "processing_date"):
        value = updates.get(field)
        if value:
            try:
                updates[field] = normalize_iso_date(value)
            except ValueError:
                # Empty value overrides any stale value in the saved state.
                updates[field] = ""
                invalid_date_fields.append(field)

    if invalid_date_fields:
        labels = [
            FIELD_LABELS.get(field, field.replace("_", " "))
            for field in invalid_date_fields
        ]
        return {
            **updates,
            "next_step": "ask_customer",
            "clarification_question": (
                "I couldn’t understand the "
                + " and ".join(labels)
                + ". Please enter it with the day, month, and year, "
                  "for example, 20 November 2026."
            ),
        }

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
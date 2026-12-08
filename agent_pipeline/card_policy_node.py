import json

from langchain_core.messages import HumanMessage, SystemMessage

from agent_pipeline.card_intake import normalize_iso_date
from agent_pipeline.card_state import CardCaseState
from retrieval_pipeline.card_retrieval import (
    get_card_fee_rules,
    get_card_policy_section,
    search_card_policy,
)


async def card_evidence_node(state: CardCaseState) -> dict:
    """Answer an evidence question using retrieved policy text."""
    question = state.get("latest_user_message", "").strip()

    result = await search_card_policy(
        question=question
        or "What evidence is required to check an international card transaction?"
    )

    if not isinstance(result, dict) or result.get("status") != "CANDIDATES":
        return {
            "final_response": (
                "I couldn’t find an approved policy section that answers "
                "which transaction evidence is required."
            ),
            "next_step": "done",
        }

    # Fetch complete pages for the top retrieved chunks and deduplicate pages.
    pages = {}
    for item in result.get("results", [])[:3]:
        document_id = item.get("document_id")
        page_number = item.get("original_page")

        if (
            not document_id
            or isinstance(page_number, bool)
            or not isinstance(page_number, int)
        ):
            continue

        key = (document_id, page_number)
        if key not in pages:
            pages[key] = get_card_policy_section(
                document_id=document_id,
                original_page=page_number,
            )

    if not pages:
        return {
            "final_response": (
                "I found policy search results, but couldn’t retrieve "
                "a complete cited page."
            ),
            "next_step": "done",
        }

    evidence = [
        {
            "title": page.get("document_title"),
            "document_id": page.get("document_id"),
            "page": page.get("original_page"),
            "effective_from": page.get("effective_from"),
            "effective_to": page.get("effective_to"),
            "source_reference": page.get("source_reference"),
            "text": page.get("text"),
        }
        for page in pages.values()
    ]

    # Keep this node's model argument supplied by the graph builder.
    explanation_llm = state.get("explanation_llm")
    if explanation_llm is None:
        return {
            "final_response": (
                "I found relevant policy pages, but the evidence-answer "
                "model is not configured."
            ),
            "next_step": "done",
        }

    answer = await explanation_llm.ainvoke([
        SystemMessage(content=(
            "Answer the customer's question using only the retrieved policy "
            "pages supplied by the user message. Summarize the evidence the "
            "policy says to collect. Cite the policy title, document ID, page, "
            "effective dates, and source reference from those pages. If the "
            "pages do not answer the question, say so. Do not add requirements "
            "that are not stated in the retrieved text."
        )),
        HumanMessage(content=json.dumps(evidence, ensure_ascii=False)),
    ])

    response = answer.content
    if not isinstance(response, str) or not response.strip():
        raise RuntimeError("The evidence answer model returned no text.")

    return {
        "policy_evidence": evidence,
        "final_response": response.strip(),
        "next_step": "done",
    }


def build_evidence_answer_node(explanation_llm):
    """Bind the explanation model to the policy-evidence node."""

    async def run(state: CardCaseState) -> dict:
        # Pass the model separately rather than storing it in graph state.
        return await _answer_evidence_question(state, explanation_llm)

    return run


async def _answer_evidence_question(
    state: CardCaseState,
    explanation_llm,
) -> dict:
    """Retrieve relevant policy pages and answer from their text."""
    question = state.get("latest_user_message", "").strip()

    result = await search_card_policy(
        question=question
        or "What evidence is required to check an international card transaction?"
    )

    if not isinstance(result, dict) or result.get("status") != "CANDIDATES":
        return {
            "final_response": (
                "I couldn’t find an approved policy section that answers "
                "which transaction evidence is required."
            ),
            "next_step": "done",
        }

    pages = {}
    for item in result.get("results", [])[:3]:
        document_id = item.get("document_id")
        page_number = item.get("original_page")

        if (
            not document_id
            or isinstance(page_number, bool)
            or not isinstance(page_number, int)
        ):
            continue

        key = (document_id, page_number)
        if key not in pages:
            pages[key] = get_card_policy_section(
                document_id=document_id,
                original_page=page_number,
            )

    if not pages:
        return {
            "final_response": (
                "I found policy search results, but couldn’t retrieve "
                "a complete cited page."
            ),
            "next_step": "done",
        }

    evidence = [
        {
            "title": page.get("document_title"),
            "document_id": page.get("document_id"),
            "page": page.get("original_page"),
            "effective_from": page.get("effective_from"),
            "effective_to": page.get("effective_to"),
            "source_reference": page.get("source_reference"),
            "text": page.get("text"),
        }
        for page in pages.values()
    ]

    answer = await explanation_llm.ainvoke([
        SystemMessage(content=(
            "Answer the customer's question using only the retrieved policy "
            "pages supplied by the user message. Summarize the evidence the "
            "policy says to collect. Cite the policy title, document ID, page, "
            "effective dates, and source reference from those pages. If the "
            "pages do not answer the question, say so. Do not add requirements "
            "that are not stated in the retrieved text."
        )),
        HumanMessage(content=json.dumps(evidence, ensure_ascii=False)),
    ])

    response = answer.content
    if not isinstance(response, str) or not response.strip():
        raise RuntimeError("The evidence answer model returned no text.")

    return {
        "policy_evidence": evidence,
        "final_response": response.strip(),
        "next_step": "done",
    }


async def card_policy_node(state: CardCaseState) -> dict:
    """Find the applicable policy and fee rule for a purchase."""
    question = (
        "Find the foreign transaction conversion-date and fee rules for "
        f"{state.get('issuer', '')} {state.get('card_product', '')}. "
        f"Purchase date: {state.get('purchase_date')}. "
        f"Purchase currency: {state.get('purchase_currency')}; "
        f"account currency: {state.get('account_currency')}."
    )

    search_result = await search_card_policy(question=question)
    if not isinstance(search_result, dict):
        return {
            "policy_evidence": [],
            "next_step": "policy_not_found",
        }

    print("[Policy search status]", search_result.get("status"))

    if search_result.get("status") != "CANDIDATES":
        return {
            "policy_evidence": [],
            "next_step": "policy_not_found",
        }

    evidence = [
        {
            **item,
            # This URL is for the fictional demo PDF served by this app.
            "source_url": (
                "/sources/demo-card-policy.pdf"
                f"#page={item.get('original_page', 1)}"
            ),
        }
        for item in search_result.get("results", [])
    ]

    if not evidence:
        return {
            "policy_evidence": [],
            "next_step": "policy_not_found",
        }

    raw_product = (state.get("card_product") or "").casefold()
    products = evidence[0].get("card_products", [])

    canonical_product = next(
        (
            product
            for product in products
            if product.casefold() in raw_product
        ),
        None,
    )

    if not canonical_product:
        return {
            "policy_evidence": evidence,
            "next_step": "policy_unclear",
        }

    try:
        policy_date = normalize_iso_date(state.get("purchase_date", ""))
    except (TypeError, ValueError):
        return {
            "policy_evidence": evidence,
            "clarification_question": (
                "Please provide the purchase date with the day, month, "
                "and year—for example, 20 November 2026."
            ),
            "next_step": "ask_customer",
        }

    fee_rules = get_card_fee_rules(
        card_product=canonical_product,
        transaction_type="INTERNATIONAL_PURCHASE",
        policy_date=policy_date,
    )

    print("[Fee rule lookup]", repr(fee_rules))

    if not isinstance(fee_rules, dict) or fee_rules.get("status") != "FOUND":
        return {
            "policy_evidence": evidence,
            "fee_rules": fee_rules if isinstance(fee_rules, dict) else {},
            "next_step": "policy_unclear",
        }

    # Read the complete pages, rather than relying only on short search chunks.
    full_pages = []
    for item in evidence:
        page = get_card_policy_section(
            document_id=item["document_id"],
            original_page=item["original_page"],
        )
        full_pages.append(page)

    policy_text = "\n".join(
        page.get("text", "") for page in full_pages
    ).casefold()

    date_rule_found = (
        "processing date" in policy_text
        and "determines the rate" in policy_text
    )

    print("[Processing-date rule found]", date_rule_found)

    if not date_rule_found:
        return {
            "policy_evidence": evidence,
            "fee_rules": fee_rules,
            "next_step": "policy_unclear",
        }

    processing_date = state.get("processing_date")

    if not processing_date:
        if state.get("processing_date_unknown"):
            return {
                "policy_evidence": evidence,
                "fee_rules": fee_rules,
                "conversion_date": "",
                "clarification_question": "",
                "next_step": "conversion_date_unknown",
            }

        return {
            "policy_evidence": evidence,
            "fee_rules": fee_rules,
            "clarification_question": (
                "The demo policy uses the network processing date for the "
                "exchange rate, which may differ from the posting date. "
                "Do you know the processing date?"
            ),
            "next_step": "ask_customer",
        }

    try:
        conversion_date = normalize_iso_date(processing_date)
    except (TypeError, ValueError):
        return {
            "policy_evidence": evidence,
            "fee_rules": fee_rules,
            "clarification_question": (
                "Please provide the network processing date with the day, "
                "month, and year."
            ),
            "next_step": "ask_customer",
        }

    return {
        "policy_evidence": evidence,
        "fee_rules": fee_rules,
        "conversion_date": conversion_date,
        "clarification_question": "",
        "next_step": "rate_lookup",
    }
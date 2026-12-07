from agent_pipeline.card_state import CardCaseState
from retrieval_pipeline.card_retrieval import (
    get_card_fee_rules,
    get_card_policy_section,
    search_card_policy,
)


async def card_policy_node(state: CardCaseState) -> dict:
    question = (
        "Find the foreign transaction conversion-date and fee rules for "
        f"{state.get('issuer', '')} {state.get('card_product', '')}. "
        f"Purchase date: {state.get('purchase_date')}. "
        f"Purchase currency: {state.get('purchase_currency')}; "
        f"account currency: {state.get('account_currency')}."
    )

    search_result = await search_card_policy(question=question)
    print("[Policy search status]", search_result.get("status"))

    if search_result.get("status") != "CANDIDATES":
        return {
            "policy_evidence": [],
            "next_step": "policy_not_found",
        }

    evidence = [
        {
            **item,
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

    # Match the supplied card name to a canonical product from the policy.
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

    print("[DEBUG purchase date]", repr(state.get("purchase_date")))
    print("[DEBUG card product]", repr(state.get("card_product")))
    print("[DEBUG canonical product]", repr(canonical_product))

    if not canonical_product:
        return {
            "policy_evidence": evidence,
            "next_step": "policy_unclear",
        }

    fee_rules = get_card_fee_rules(
        card_product=canonical_product,
        transaction_type="INTERNATIONAL_PURCHASE",
        policy_date=state["purchase_date"],
    )
    print("[DEBUG fee rule result]", repr(fee_rules))

    if fee_rules.get("status") != "FOUND":
        return {
            "policy_evidence": evidence,
            "fee_rules": fee_rules,
            "next_step": "policy_unclear",
        }

    # Retrieve complete cited pages and verify the processing-date rule.
    full_pages = []
    for item in evidence:
        page = get_card_policy_section(
            document_id=item["document_id"],
            original_page=item["original_page"],
        )
        full_pages.append(page)

    policy_text = "\n".join(
        page["text"] for page in full_pages
    ).casefold()

    date_rule_found = "processing date determines the rate" in policy_text
    print("[DEBUG processing-date rule found]", date_rule_found)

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

    return {
        "policy_evidence": evidence,
        "fee_rules": fee_rules,
        "conversion_date": processing_date,
        "clarification_question": "",
        "next_step": "rate_lookup",
    }
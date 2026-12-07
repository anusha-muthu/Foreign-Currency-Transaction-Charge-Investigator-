import json

from langchain_core.messages import HumanMessage, SystemMessage

from agent_pipeline.card_state import CardCaseState


FAILURE_MESSAGES = {
    "policy_not_found": (
        "I couldn’t find an applicable card policy in the reviewed documents."
    ),
    "policy_unclear": (
        "I found policy information, but couldn’t confirm a unique fee rule "
        "for this card."
    ),
    "conversion_date_unknown": (
        "The policy uses the network processing date for conversion. "
        "That date is unavailable, so I can’t confirm the applicable rate."
    ),
    "rate_unavailable": (
        "The rate lookup didn’t return a usable rate for the applicable date."
    ),
    "fee_rule_unavailable": (
        "I couldn’t retrieve the applicable fee rule, so I can’t complete "
        "the calculation."
    ),
    "fee_basis_unknown": "The policy doesn’t specify a usable fee basis.",
    "rounding_rule_unknown": (
        "The policy doesn’t specify a usable rounding rule."
    ),
    "calculation_input_invalid": (
        "I couldn’t complete the calculation because an input value is invalid. "
        "Please check the transaction amounts and policy fee values."
    ),
}


def build_answer_checklist(state: CardCaseState) -> dict:
    calculation = state.get("calculation_result") or {}
    rate = state.get("rate_result") or {}
    fee = state.get("fee_rules") or {}

    policy_citations = []
    for item in state.get("policy_evidence", []):
        policy_citations.append({
            "title": item.get("document_title"),
            "document_id": item.get("document_id"),
            "policy_id": item.get("policy_id"),
            "page": item.get("original_page"),
            "effective_from": item.get("effective_from"),
            "effective_to": item.get("effective_to"),
            "source_reference": item.get("source_reference"),
            "source_url": item.get("source_url"),
        })

    evidence_needed = []

    if not state.get("processing_date"):
        evidence_needed.append(
            "Issuer/network processing date; the posting date alone does not "
            "confirm the conversion date."
        )

    if not state.get("transaction_record"):
        evidence_needed.append(
            "Issuer/network transaction record confirming the posted amount "
            "and itemized fees or other charges."
        )

    if rate.get("rate_type") == "fictional_demo_fixture":
        evidence_needed.append(
            "Actual issuer/network conversion rate; the supplied rate is only "
            "a fictional demo fixture."
        )

    return {
        "original_amount": {
            "amount": state.get("purchase_amount"),
            "currency": state.get("purchase_currency"),
        },
        "account_currency": state.get("account_currency"),
        "rate": {
            "value": rate.get("rate"),
            "effective_date": rate.get("effective_date"),
            "type": rate.get("rate_type"),
            "source_reference": rate.get("source_reference"),
        },
        "conversion_calculation": {
            "formula": "original amount × exchange rate",
            "converted_amount": calculation.get("converted_amount"),
        },
        "fee": {
            "percent": fee.get("fee_percent"),
            "basis": fee.get("fee_basis"),
            "percentage_fee": calculation.get("percentage_fee"),
            "fixed_fee": calculation.get("fixed_fee"),
            "other_fees": calculation.get("other_fees"),
            "rounding_rule": fee.get("rounding_rule"),
        },
        "expected_total": calculation.get("expected_total"),
        "actual_deduction": {
            "amount": state.get("actual_amount"),
            "currency": state.get("actual_currency"),
            "source": (
                "transaction record"
                if state.get("transaction_record")
                else "customer-provided; unverified"
            ),
        },
        "difference_actual_minus_expected": calculation.get(
            "difference_actual_minus_expected"
        ),
        "policy_citations": policy_citations,
        "rate_citation": rate.get("source_reference"),
        "evidence_still_needed": evidence_needed,
    }


def build_explanation_node(explanation_llm):
    async def card_explanation_node(state: CardCaseState) -> dict:
        calculation = state.get("calculation_result") or {}
        next_step = state.get("next_step", "")

        if not calculation:
            if next_step == "calculation_input_invalid":
                detail = state.get("calculation_error")
                message = FAILURE_MESSAGES[next_step]
                if detail:
                    message += f" Calculation detail: {detail}"
            else:
                message = (
                    state.get("clarification_question")
                    or FAILURE_MESSAGES.get(
                        next_step,
                        "I can’t complete the comparison with the available evidence.",
                    )
                )

            return {
                "final_response": message,
                "next_step": "done",
            }

        answer_fields = build_answer_checklist(state)

        evidence = {
            "answer_fields": answer_fields,
            "transaction": {
                "purchase_date": state.get("purchase_date"),
                "processing_date": state.get("processing_date"),
                "posting_date": state.get("posting_date"),
                "card_product": state.get("card_product"),
                "issuer": state.get("issuer"),
                "transaction_status": state.get("transaction_status"),
                "transaction_record": state.get("transaction_record"),
            },
            "policy_evidence": state.get("policy_evidence", []),
            "fee_rules": state.get("fee_rules", {}),
            "rate": state.get("rate_result", {}),
            "calculation": calculation,
        }

        result = await explanation_llm.ainvoke([
            SystemMessage(content=(
                "Write a concise, evidence-based explanation using only the supplied "
                "evidence and calculation. Include all available transaction, rate, "
                "conversion, fee, total, difference, citation, and missing-evidence details. "
                "If a value is null or absent, say it is unavailable. Never guess or omit "
                "an unavailable field.\n\n"

                "Output plain text only. Do not use Markdown, bold markers, JSON, or "
                "internal field names such as 'answer_fields'. Use short labeled lines "
                "in this order:\n"
                "Original transaction\n"
                "Exchange rate and rate date/type\n"
                "Conversion calculation\n"
                "Fee rule and fee calculation\n"
                "Expected total\n"
                "Actual deduction and its source\n"
                "Difference\n"
                "Policy and rate citations\n"
                "Evidence still needed\n\n"

                "Use the supplied rate_type exactly. If it is 'fictional_demo_fixture', "
                "call it a fictional demo fixture and state that it is not a real "
                "historical or card-network rate. If it is 'reference_estimate', label "
                "it as an estimate. Never present either as a confirmed issuer rate. "
                "Describe fixture-based calculations as illustrative.\n\n"

                "The policy says the network processing date determines the conversion "
                "rate. Use processing_date only when transaction evidence supplies it. "
                "A posting date does not prove the processing date. If the processing "
                "date is unavailable or unconfirmed, say so and state that the applicable "
                "conversion date and rate cannot be confirmed.\n\n"

                "Treat the actual deduction as customer-provided and unverified unless "
                "the supplied evidence identifies it as coming from a transaction record. "
                "Describe the difference as a comparison based on the amount provided. "
                "If the amounts differ, say the difference is unexplained by the available "
                "evidence. Do not guess its cause or claim the charge is incorrect.\n\n"

                "For an unexplained difference, identify the evidence needed to investigate "
                "it: the issuer/network transaction record showing the processing date, "
                "applied conversion rate, converted amount, and itemized fees or other "
                "charges.\n\n"

                "Cite the policy title, document ID, policy ID if supplied, page, effective "
                "dates, and source reference. Cite the rate source and effective date. "
                "Do not invent facts, dates, rates, fees, or citations."
            )),
            HumanMessage(content=json.dumps(evidence, ensure_ascii=False)),
        ])

        response = result.content
        if not isinstance(response, str) or not response.strip():
            raise RuntimeError("The explanation model returned no text.")

        response = response.strip()

        policy_links = {}
        for item in state.get("policy_evidence", []):
            document_id = item.get("document_id")
            if document_id and document_id not in policy_links:
                policy_links[document_id] = {
                    "title": item.get("document_title", "Card policy"),
                    "url": "/sources/demo-card-policy.pdf",
                }

        if policy_links:
            links_text = "\n".join(
                f"{item['title']} ({document_id}): {item['url']}"
                for document_id, item in policy_links.items()
            )
            response += "\n\nPolicy PDF:\n" + links_text

        return {
            "final_response": response.strip(),
            "next_step": "done",
        }

    return card_explanation_node
from langgraph.graph import END, START, StateGraph

from agent_pipeline.card_state import CardCaseState
from agent_pipeline.card_intake import intake_node
from agent_pipeline.card_policy_node import (
    card_policy_node,
    build_evidence_answer_node,
)
from agent_pipeline.card_rate_node import card_rate_node
from agent_pipeline.card_calculation_node import card_calculation_node
from agent_pipeline.card_explanation_node import build_explanation_node


def build_card_graph(intake_llm, explanation_llm):
    graph = StateGraph(CardCaseState)

    async def run_intake(state: CardCaseState) -> dict:
        return await intake_node(state, intake_llm)

    async def run_policy(state: CardCaseState) -> dict:
        update = await card_policy_node(state)

        if not isinstance(update, dict):
            raise RuntimeError(
                f"card_policy_node must return a dict; got {type(update).__name__}."
            )

        if "next_step" not in update:
            raise RuntimeError(
                "card_policy_node did not return a next_step value."
            )

        print(
            "[Policy routing]",
            "returned =", repr(update.get("next_step")),
            "incoming =", repr(state.get("next_step")),
            "update keys =", sorted(update.keys()),
        )
        return update

    graph.add_node("intake", run_intake)
    graph.add_node("policy", run_policy)
    graph.add_node("evidence", build_evidence_answer_node(explanation_llm))
    graph.add_node("rate", card_rate_node)
    graph.add_node("calculate", card_calculation_node)
    graph.add_node("explain", build_explanation_node(explanation_llm))

    graph.add_edge(START, "intake")

    graph.add_conditional_edges(
        "intake",
        lambda state: state.get("next_step"),
        {
            "ask_customer": END,
            "policy_lookup": "policy",
            "evidence_question": "evidence",
        },
    )

    graph.add_conditional_edges(
        "policy",
        lambda state: state.get("next_step"),
        {
            "ask_customer": END,
            "rate_lookup": "rate",
            "conversion_date_unknown": "explain",
            "policy_not_found": "explain",
            "policy_unclear": "explain",
        },
    )

    graph.add_conditional_edges(
        "rate",
        lambda state: state.get("next_step"),
        {
            "calculate": "calculate",
            "rate_unavailable": "explain",
            "conversion_date_unknown": "explain",
        },
    )

    graph.add_conditional_edges(
        "calculate",
        lambda state: state.get("next_step"),
        {
            "explain": "explain",
            "fee_rule_unavailable": "explain",
            "fee_basis_unknown": "explain",
            "rounding_rule_unknown": "explain",
            "rate_unavailable": "explain",
            "calculation_input_invalid": "explain",
        },
    )

    graph.add_edge("explain", END)
    graph.add_edge("evidence", END)

    return graph.compile()
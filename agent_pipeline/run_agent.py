import asyncio

from langchain_openai import ChatOpenAI

from agent_pipeline.card_graph import build_card_graph


def build_local_model() -> ChatOpenAI:
    return ChatOpenAI(
        model="qwen3:1.7b",
        base_url="http://127.0.0.1:11434/v1",
        api_key="ollama",
        temperature=0,
        timeout=300,
        max_retries=0,
        max_tokens=1024,
        extra_body={"think": False},
    )

async def build_card_agent():
    model = build_local_model()
    return build_card_graph(
        intake_llm=model,
        explanation_llm=model,
    )

async def main() -> None:
    model = build_local_model()
    graph = build_card_graph(
        intake_llm=model,
        explanation_llm=model,
    )
    case_state = {}

    print("Card payment assistant. Type /reset or /exit.")

    while True:
        try:
            message = input("\nYou: ").strip()
        except EOFError:
            break

        if message.lower() == "/exit":
            break

        if message.lower() == "/reset":
            case_state = {}
            print("Started a new case.")
            continue

        if not message:
            continue

        next_state = {
            **case_state,
            "latest_user_message": message,
        }

        try:
            result = await graph.ainvoke(next_state)
        except Exception as error:
            print(f"\n[Error] {type(error).__name__}: {error}")
            continue

        if not isinstance(result, dict):
            print("\n[Error] The graph returned an unexpected result.")
            continue

        case_state = result

        clarification = case_state.get("clarification_question")
        final_response = case_state.get("final_response")

        if clarification:
            print("\nAssistant:\n" + clarification)
        elif final_response:
            print("\nAssistant:\n" + final_response)
        else:
            print(
                "\nAssistant: I couldn’t complete this step. "
                "Please try again or type /reset to start over."
            )


if __name__ == "__main__":
    asyncio.run(main())



# import asyncio
# import yaml
# from pathlib import Path
# from uuid import uuid4

# from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

# from iat_agent.interfaces.interfaces import ConfigCrate, InputCrate
# from iat_agent.pipelines.pipeline import IATAgentPipeline

# from agent_pipeline.card_tools import (
#     SearchCardPolicyInput,
#     CardPolicySectionInput,
#     CardFeeRulesInput,
#     ExchangeRateInput,
#     CalculateDeductionInput,
# )
# from agent_pipeline.card_graph import build_card_graph

# CONFIG_PATH = Path(__file__).resolve().parent / "agent_config.yaml"
# RUNTIME_GRAPH_LABEL = "card_discrepancy_graph"

# TOOL_SCHEMAS = {
#     "search_card_policy": SearchCardPolicyInput,
#     "get_card_policy_section": CardPolicySectionInput,
#     "get_card_fee_rules": CardFeeRulesInput,
#     "get_exchange_rate": ExchangeRateInput,
#     "calculate_expected_deduction": CalculateDeductionInput,
# }


# async def build_agent():
#     with CONFIG_PATH.open("r", encoding="utf-8") as file:
#         config = ConfigCrate(**yaml.safe_load(file))

#     for name, schema in TOOL_SCHEMAS.items():
#         if name not in config.lambdas:
#             raise RuntimeError(f"Tool is missing from agent_config.yaml: {name}")
#         config.lambdas[name].lambda_schema = schema

#     return await IATAgentPipeline.instantiate(config)


# async def run_turn(pipeline, history, question):
#     human = HumanMessage(content=question, id=uuid4().hex)
#     inputs = [*history, human]

#     result = await pipeline.lowcode_pipeline_async(
#         pipeline_input=InputCrate(
#             pipeline_placeholders={"messages": inputs}
#         ),
#         predefined_runtime_graph_label=RUNTIME_GRAPH_LABEL,
#         framework_config={"recursion_limit": 8},
#     )

#     messages = result.output.get("messages", [])
#     if not messages:
#         raise RuntimeError("The agent returned no messages.")

#     requested_tools = set()
#     executed_tools = set()

#     for message in messages:
#         if isinstance(message, AIMessage):
#             for call in message.tool_calls or []:
#                 name = call.get("name")
#                 if name:
#                     requested_tools.add(name)
#                     print("AI requested tool:", name)

#         elif isinstance(message, ToolMessage):
#             if message.name:
#                 executed_tools.add(message.name)
#             print("Tool result:", message.name)

#     print("Tools requested:", sorted(requested_tools))
#     print("Tools executed:", sorted(executed_tools))

#     final = messages[-1]
#     if not isinstance(final, AIMessage) or final.tool_calls:
#         raise RuntimeError("The agent did not return a completed answer.")

#     finish_reason = (final.response_metadata or {}).get("finish_reason")
#     if finish_reason == "length":
#         print("Finish reason:", finish_reason)
#         print("Usage:", final.usage_metadata)
#         print("Tools requested:", sorted(requested_tools))
#         print("Tools executed:", sorted(executed_tools))
#         raise RuntimeError(
#             "The model response was truncated; no answer was displayed."
#         )

#     if not isinstance(final.content, str) or not final.content.strip():
#         raise RuntimeError("The agent returned an empty answer.")

#     answer = final.content.strip()
#     print("\nAssistant:\n" + answer)

#     history.extend([
#         human,
#         AIMessage(content=answer, id=uuid4().hex),
#     ])
#     return history[-4:]

# async def main():
#     graph = build_card_graph(intake_llm, explanation_llm)
#     case_state = {}

#     print("Card payment assistant. Type /reset or /exit.")

#     while True:
#         message = input("\nYou: ").strip()

#         if message.lower() == "/exit":
#             break
#         if message.lower() == "/reset":
#             case_state = {}
#             print("Started a new case.")
#             continue
#         if not message:
#             continue

#         case_state["latest_user_message"] = message
#         case_state = await graph.ainvoke(case_state)

#         if case_state.get("clarification_question"):
#             print("\nAssistant:\n" + case_state["clarification_question"])
#         elif case_state.get("final_response"):
#             print("\nAssistant:\n" + case_state["final_response"])


# if __name__ == "__main__":
#     asyncio.run(main())
import asyncio
import sys

from retrieval_pipeline.card_retrieval import search_card_policy


async def main():
    question = " ".join(sys.argv[1:]).strip()

    if not question:
        question = input("Policy search question: ").strip()

    if not question:
        raise ValueError("Enter a search question.")

    result = await search_card_policy(question=question, limit=5)

    print("\nStatus:", result.get("status"))
    passages = result.get("results", [])

    if not passages:
        print("No approved card-policy passages were retrieved.")
        return

    for number, passage in enumerate(passages, start=1):
        print(f"\n--- Result {number} ---")
        print("Document:", passage.get("document_id"))
        print("Title:", passage.get("document_title"))
        print("Page:", passage.get("original_page"))
        print("Score:", passage.get("similarity_score"))
        print("Source:", passage.get("source_reference"))
        print("Text:", passage.get("text"))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as error:
        print(f"[Retrieval error] {type(error).__name__}: {error}")
        raise SystemExit(1)
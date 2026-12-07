import asyncio
import httpx
from pydantic import ValidationError

from service_pipeline import app as api


def offline_check():
    route = api.app.openapi().get("paths", {}).get("/chat", {})
    assert "post" in route, "POST /chat is not registered"

    try:
        request = api.CardChatRequest.model_validate({
            "question": "  Test message  ",
        })
        assert request.message == "Test message"
    except (ValidationError, AssertionError) as error:
        raise AssertionError(
            "CardChatRequest must accept and trim the question field."
        ) from error

    print("[PASS] POST /chat is registered")
    print("[PASS] Request accepts question and trims whitespace")


async def verify_live(base_url="http://127.0.0.1:8001"):
    async with httpx.AsyncClient(
        base_url=base_url.rstrip("/"),
        timeout=600,
        trust_env=False,
    ) as client:
        specification = await client.get("/openapi.json")
        specification.raise_for_status()
        assert "post" in (
            specification.json().get("paths", {}).get("/chat", {})
        ), "The running server has no POST /chat route"

        response = await client.post("/chat", json={
            "question": (
                "I paid USD 100 on 20 November 2026 using my "
                "Northstar Demo Bank Travel Credit card. My account "
                "currency is INR. The transaction posted on "
                "22 November 2026, and INR 9,200.00 was deducted. "
                "The merchant did not convert the amount."
            )
        })
        if response.is_error:
            print("Chat API error response:", response.text)
            response.raise_for_status()
        data = response.json()
        api.CardChatResponse.model_validate(data)

        assert data["status"] == "COMPLETE", data
        assert isinstance(data["answer"], str) and data["answer"].strip(), data
        assert data["conversation_id"].startswith("conv-"), data
        assert data["request_id"].startswith("req-"), data

        print("[PASS] Card chat returned an answer and conversation ID")
        print("\nAnswer from the service:\n")
        print(data["answer"])


if __name__ == "__main__":
    offline_check()
    asyncio.run(verify_live())
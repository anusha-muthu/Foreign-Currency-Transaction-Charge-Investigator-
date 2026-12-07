import json
from pathlib import Path


FIXTURE_PATH = (
    Path(__file__).resolve().parents[1]
    / "knowledge-base"
    / "demo_exchange_rates.json"
)


async def get_exchange_rate(
    from_currency: str,
    to_currency: str,
    conversion_date: str,
) -> dict:
    fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    for item in fixture["rates"]:
        if (
            item["from_currency"] == from_currency.upper()
            and item["to_currency"] == to_currency.upper()
            and item["conversion_date"] == conversion_date
        ):
            return {
                "status": "FOUND",
                "rate": item["rate"],
                "effective_date": item["conversion_date"],
                "source_reference": item["source_reference"],
                "rate_type": "fictional_demo_fixture",
            }

    return {
        "status": "INSUFFICIENT_EVIDENCE",
        "reason": "No matching rate exists in the fictional demo fixture.",
    }
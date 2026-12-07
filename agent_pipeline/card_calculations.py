# agent_pipeline/card_calculations.py

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re


CENT = Decimal("0.01")


def _decimal(value, field_name):
    text = str(value).strip()
    # text = re.sub(r"^[A-Z]{3}\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^[A-Z]{3}\s*", "", text, flags=re.IGNORECASE)

    pattern = r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?"
    if not re.fullmatch(pattern, text):
        raise ValueError(
            f"{field_name} must be numeric; provide the amount without extra text."
        )

    try:
        result = Decimal(text.replace(",", ""))
    except (InvalidOperation, ValueError) as error:
        raise ValueError(f"{field_name} must be a valid number.") from error

    if not result.is_finite():
        raise ValueError(f"{field_name} must be finite.")

    return result


def _money(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def calculate_expected_deduction(
    purchase_amount,
    exchange_rate,
    fee_percent,
    fee_basis,
    fixed_fee,
    other_fees,
    actual_deducted_amount,
    rounding_rule,
):
    purchase = _decimal(purchase_amount, "purchase_amount")
    rate = _decimal(exchange_rate, "exchange_rate")
    percent = _decimal(fee_percent, "fee_percent")
    fixed = _decimal(fixed_fee, "fixed_fee")
    additional = _decimal(other_fees, "other_fees")
    actual = _decimal(actual_deducted_amount, "actual_deducted_amount")

    if purchase < 0 or actual < 0 or fixed < 0 or additional < 0:
        raise ValueError("Amounts and fees must not be negative.")
    if rate <= 0:
        raise ValueError("exchange_rate must be greater than zero.")
    if percent < 0:
        raise ValueError("fee_percent must not be negative.")
    if fee_basis != "converted_amount":
        raise ValueError(
            "This calculator only supports fee_basis='converted_amount'."
        )
    if rounding_rule != "HALF_UP_2DP":
        raise ValueError(
            "Unsupported rounding rule; expected 'HALF_UP_2DP'."
        )

    converted = _money(purchase * rate)
    percentage_fee = _money(converted * percent / Decimal("100"))
    fixed_fee_amount = _money(fixed)
    other_fee_amount = _money(additional)

    expected = _money(
        converted + percentage_fee + fixed_fee_amount + other_fee_amount
    )
    difference = _money(actual - expected)

    return {
        "status": "CALCULATED",
        "converted_amount": str(converted),
        "fee_percent": str(percent),
        "percentage_fee": str(percentage_fee),
        "fixed_fee": str(fixed_fee_amount),
        "other_fees": str(other_fee_amount),
        "expected_total": str(expected),
        "actual_deducted_amount": str(_money(actual)),
        "difference_actual_minus_expected": str(difference),
        "actual_higher_than_expected": difference > 0,
        "rounding_rule": rounding_rule,
        "fee_basis": fee_basis,
    }
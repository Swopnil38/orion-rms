def test_nepal_rupee_formatting_uses_rs_symbol() -> None:
    from apps.payments.receipts import format_money

    assert format_money(123450, "NPR") == "Rs 1234.50"
    assert format_money(-500, "NPR") == "-Rs 5.00"

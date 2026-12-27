from apfel_mcp.common.budget import truncate_to


def test_truncation_with_eight_digit_body_length() -> None:
    cap = 10_000_100
    text = "x" * (cap + 1)
    result, truncated = truncate_to(text, cap)
    assert truncated
    assert len(result) <= cap
    body, suffix = result.split("\n\n")
    assert suffix == f"[... truncated at {len(body)} chars]"

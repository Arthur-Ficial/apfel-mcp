"""Offline checks for the date and time tool, including the stdio entry point."""

from __future__ import annotations

import io
import json
from datetime import datetime, timezone

import pytest

from apfel_mcp.common.date_time import format_datetime
from apfel_mcp.datetime_server import HARD_CAP, _handle_tool_call, main


@pytest.mark.parametrize(
    ("when", "expected"),
    [
        ("yesterday", "2024-02-28"),
        ("today", "2024-02-29"),
        ("TOMORROW", "2024-03-01"),
        ("now", "2024-02-29T00:15:00+05:45"),
    ],
)
def test_relative_dates_use_the_requested_calendar(when, expected):
    now = datetime(2024, 2, 28, 18, 30, tzinfo=timezone.utc)
    assert format_datetime(when, "Asia/Kathmandu", now=now) == f"{expected} [Asia/Kathmandu]"


def test_no_arguments_uses_the_local_clock():
    result = _handle_tool_call("datetime", {})
    assert not result.is_error
    stamp, label = result.text.split()
    assert label == "[local]"
    assert datetime.fromisoformat(stamp).tzinfo is not None


@pytest.mark.parametrize(
    ("stamp", "offset"),
    [("2024-11-03T05:30:00Z", "-04:00"), ("2024-11-03T07:30+01:00", "-05:00")],
)
def test_repeated_hour_keeps_the_correct_offset(stamp, offset):
    result = _handle_tool_call("datetime", {"time": stamp, "tz": "America/New_York"})
    assert not result.is_error
    assert result.text == f"2024-11-03T01:30:00{offset} [America/New_York]"


def test_single_argument_never_fills_both_fields():
    zone_only = _handle_tool_call("datetime", {"timezone": "UTC"})
    assert not zone_only.is_error
    assert zone_only.text.endswith("+00:00 [UTC]")
    day_only = _handle_tool_call("datetime", {"when": "today"})
    assert not day_only.is_error
    assert day_only.text.endswith(" [local]")


def test_conversion_aliases_do_not_silently_fall_back_to_now_or_local():
    args = {"from": "2025-12-31T23:15Z", "target_tz": "Asia/Tokyo"}
    result = _handle_tool_call("datetime", args)
    assert not result.is_error
    assert result.text == "2026-01-01T08:15:00+09:00 [Asia/Tokyo]"


@pytest.mark.parametrize(
    "args",
    [{"when": "2025-12-31T23:15Z"}, {"from": "2026-01-01T00:15:00+01:00"}],
)
def test_timestamp_needs_an_explicit_destination(args):
    result = _handle_tool_call("datetime", args)
    assert result.is_error
    assert "timezone" in result.text
    assert "[local]" not in result.text
    assert len(result.text) <= HARD_CAP


def test_timestamp_can_request_local_explicitly():
    stamp = "2025-12-31T23:15:00+00:00"
    result = _handle_tool_call("datetime", {"when": stamp, "timezone": "local"})
    assert not result.is_error
    assert result.text == f"{datetime.fromisoformat(stamp).astimezone().isoformat()} [local]"


def test_tomorrow_on_a_25_hour_day():
    # In New York the day of the fall transition lasts 25 hours.
    now = datetime(2024, 11, 3, 4, 30, tzinfo=timezone.utc)
    assert format_datetime("tomorrow", "America/New_York", now=now) == (
        "2024-11-04 [America/New_York]"
    )


@pytest.mark.parametrize(
    "args",
    [
        {"when": "2024-11-03T01:30"},
        {"when": "2025-02-29T12:00Z"},
        {"when": "2024-01-01T00:00+05:90"},
        {"when": "next Friday"},
        {"when": 42},
        {"timezone": "Not/AZone"},
        {"timezone": "A" * 5000},
        {"timezone": "../outside"},
        {"timezone": ""},
        {"timezon": "Asia/Tokyo", "when": "today"},
        {"timezone": "UTC", "when": "now", "time": "yesterday"},
        {"when": "9999-12-31T23:00Z", "timezone": "Asia/Tokyo"},
    ],
)
def test_invalid_inputs_return_bounded_tool_errors(args):
    result = _handle_tool_call("datetime", args)
    assert result.is_error
    assert 0 < len(result.text) <= HARD_CAP == 256


def test_stdio_lists_one_tool_and_recovers_after_an_error(monkeypatch):
    stamp = "2025-12-31T23:15Z"

    def call(**args):
        return {"name": "datetime", "arguments": args}

    messages = [
        ("initialize", {}),
        ("tools/list", {}),
        ("tools/call", call(when=stamp)),
        ("tools/call", call(when=stamp, timezone="Asia/Tokyo")),
    ]
    lines = [
        json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
        for i, (method, params) in enumerate(messages)
    ]
    output = io.StringIO()
    monkeypatch.setattr("sys.stdin", io.StringIO("\n".join(lines) + "\n"))
    monkeypatch.setattr("sys.stdout", output)
    main()
    info, listing, error, ok = [
        json.loads(line)["result"] for line in output.getvalue().splitlines()
    ]
    assert info["serverInfo"]["name"] == "apfel-mcp-datetime"
    assert [t["name"] for t in listing["tools"]] == ["datetime"]
    assert error["isError"]
    assert "timezone" in error["content"][0]["text"]
    assert not ok["isError"]
    assert ok["content"][0]["text"] == "2026-01-01T08:15:00+09:00 [Asia/Tokyo]"

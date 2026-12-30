"""Tests for the apfel manual-page MCP handler and stdio protocol."""

from __future__ import annotations

import io
import json
from unittest.mock import patch

from apfel_mcp.common.man import HARD_CAP, ManError
from apfel_mcp.man_server import SERVER_NAME, TOOLS, _handle_tool_call, main


def test_schema_is_one_bounded_readonly_lookup():
    assert SERVER_NAME == "apfel-mcp-man"
    assert len(TOOLS) == 1
    assert TOOLS[0]["name"] == "man_page"
    assert TOOLS[0]["inputSchema"]["required"] == ["page"]
    assert str(HARD_CAP) in TOOLS[0]["description"]


def test_tolerates_page_alias_and_section_as_number():
    with patch("apfel_mcp.man_server.read_man_page", return_value="PRINTF") as read:
        result = _handle_tool_call("man_page", {"command": "printf", "section": 3, "limit": 250})
    read.assert_called_once_with("printf", "3", max_chars=250)
    assert not result.is_error
    assert result.text == "PRINTF"


def test_section_without_page_is_not_reinterpreted():
    with patch("apfel_mcp.man_server.read_man_page") as read:
        result = _handle_tool_call("man_page", {"section": "3"})
    assert result.is_error
    assert "page" in result.text
    read.assert_not_called()


def test_failure_diagnostics_stay_bounded():
    with patch("apfel_mcp.man_server.read_man_page", side_effect=ManError("x" * 10_000)):
        result = _handle_tool_call("man_page", {"page": "ls"})
    assert result.is_error
    assert len(result.text) <= HARD_CAP


def test_round_trip_through_stdio(monkeypatch):
    request = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": "man_page", "arguments": {"page": "ls"}},
    }
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(request) + "\n"))
    output = io.StringIO()
    monkeypatch.setattr("sys.stdout", output)
    with patch("apfel_mcp.man_server.read_man_page", return_value="LS(1)"):
        main()
    response = json.loads(output.getvalue())
    assert response["id"] == 1
    assert response["result"]["content"][0]["text"] == "LS(1)"

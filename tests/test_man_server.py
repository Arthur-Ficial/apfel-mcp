"""Tests for the apfel manual-page MCP handler and stdio protocol."""

from __future__ import annotations

import io
import json
import subprocess
from unittest.mock import patch

import pytest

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


def test_find_only_cannot_be_reinterpreted_as_page():
    with patch("apfel_mcp.man_server.read_man_page") as read:
        result = _handle_tool_call("man_page", {"find": "-S"})
    assert result.is_error
    assert "page" in result.text
    read.assert_not_called()


def test_find_reaches_tool_and_schema():
    assert TOOLS[0]["inputSchema"]["properties"]["find"]["type"] == "string"
    with patch("apfel_mcp.man_server.read_man_page", return_value="-S sort") as read:
        result = _handle_tool_call("man_page", {"page": "ls", "find": "-S"})
    assert not result.is_error
    read.assert_called_once_with("ls", None, max_chars=2000, find="-S")


def test_invalid_find_type_returns_error_without_subprocess():
    with patch("apfel_mcp.man_server.read_man_page") as read:
        result = _handle_tool_call("man_page", {"page": "ls", "find": True})
    assert result.is_error
    read.assert_not_called()


@pytest.mark.parametrize(
    "section", ["", "invented-section-long", "--help", "../1", "3;ls", "  ", 0]
)
def test_malformed_section_is_omitted_from_default_lookup(section):
    response = subprocess.CompletedProcess(
        [], 0, "GREP(1)\n" + "intro\n" * 600 + "\n    -v\n        select non-matching lines\n", ""
    )
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response) as run:
        result = _handle_tool_call(
            "man_page", {"page": "grep", "section": section, "find": "-v", "max_chars": 200}
        )
    assert not result.is_error
    assert "select non-matching lines" in result.text
    assert len(result.text) <= 200
    run.assert_called_once()
    assert run.call_args.args[0] == ["man", "-P", "cat", "grep"]
    assert run.call_args.kwargs["shell"] is False


@pytest.mark.parametrize("section", ["3p", "n", 3])
def test_valid_section_is_preserved(section):
    response = subprocess.CompletedProcess([], 0, "PRINTF(3)\nManual details", "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response) as run:
        result = _handle_tool_call("man_page", {"page": "printf", "section": section})
    assert not result.is_error
    run.assert_called_once()
    assert run.call_args.args[0] == ["man", "-P", "cat", str(section), "printf"]


@pytest.mark.parametrize("section", [True, [], {}])
def test_non_string_or_integer_section_remains_an_error(section):
    with patch("apfel_mcp.common.man.subprocess.run") as run:
        result = _handle_tool_call("man_page", {"page": "grep", "section": section})
    assert result.is_error
    run.assert_not_called()


def test_invalid_command_like_page_guides_flag_to_find_without_execution():
    with patch("apfel_mcp.common.man.subprocess.run") as run:
        result = _handle_tool_call(
            "man_page", {"page": "tar --strip-components", "section": ""}
        )
    assert result.is_error
    assert "find" in result.text
    run.assert_not_called()

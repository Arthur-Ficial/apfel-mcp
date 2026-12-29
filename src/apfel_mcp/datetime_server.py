"""apfel-mcp-datetime: one offline date and time tool over MCP stdio."""

from __future__ import annotations

from typing import Any

from apfel_mcp import __version__
from apfel_mcp.common.arg_tolerance import extract_string
from apfel_mcp.common.budget import truncate_to
from apfel_mcp.common.date_time import format_datetime
from apfel_mcp.common.mcp_protocol import ToolResult, run_server

SERVER_NAME = "apfel-mcp-datetime"
HARD_CAP = 256
TOOLS: list[dict[str, Any]] = [
    {
        "name": "datetime",
        "description": (
            "Get the current time, a calendar date or an instant in another timezone. "
            "Offline, local by default. No free-form dates or timestamps without offsets. "
            f"Output capped at {HARD_CAP} characters."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "when": {
                    "type": "string",
                    "description": (
                        "now (default), today, yesterday, tomorrow, or an ISO timestamp "
                        "with Z or an offset, e.g. 2025-01-02T15:00+01:00."
                    ),
                },
                "timezone": {
                    "type": "string",
                    "description": "Target IANA zone, e.g. Asia/Tokyo, UTC, or local (default).",
                },
            },
        },
    }
]

_WHEN = ("when", "time", "date", "timestamp", "datetime", "from")
_ZONE = ("timezone", "time_zone", "tz", "zone", "to", "target_tz", "target_timezone")


def _argument(args: dict[str, Any], keys: tuple[str, ...], default: str) -> str:
    # extract_string's fallback would otherwise use the timezone as the timestamp.
    supplied = {key: args[key] for key in keys if key in args}
    if not supplied:
        return default
    if len(supplied) > 1:
        raise ValueError(f"Pass just one value for '{keys[0]}'.")
    value = extract_string(supplied, keys)
    if not value or len(value) > 128:
        raise ValueError(f"Expected a short, non-empty string for '{keys[0]}'.")
    return value


def _handle_tool_call(name: str, args: dict[str, Any]) -> ToolResult:
    try:
        if name != "datetime":
            raise ValueError("Unknown tool. Use datetime.")
        if not isinstance(args, dict) or any(k not in _WHEN + _ZONE for k in args):
            raise ValueError("Use 'when' for the date or time and 'timezone' for the target zone.")
        when = _argument(args, _WHEN, "now")
        zone = _argument(args, _ZONE, "local")
        text = format_datetime(when, zone)
    except ValueError as exc:
        return ToolResult(text=truncate_to(str(exc), HARD_CAP)[0], is_error=True)
    return ToolResult(text=truncate_to(text, HARD_CAP)[0])


def main() -> None:
    """Entry point for apfel-mcp-datetime."""
    run_server(
        server_name=SERVER_NAME,
        server_version=__version__,
        tools=TOOLS,
        tool_handler=_handle_tool_call,
    )


if __name__ == "__main__":
    main()

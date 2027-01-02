"""apfel-mcp-man: read a bounded excerpt of an installed local manual page."""

from __future__ import annotations

from typing import Any

from apfel_mcp import __version__
from apfel_mcp.common.arg_tolerance import extract_int, extract_string
from apfel_mcp.common.budget import truncate_to
from apfel_mcp.common.man import (
    DEFAULT_MAX_CHARS,
    HARD_CAP,
    ManError,
    is_valid_section,
    read_man_page,
)
from apfel_mcp.common.mcp_protocol import ToolResult, run_server

SERVER_NAME = "apfel-mcp-man"
SERVER_VERSION = __version__
TOOLS: list[dict[str, Any]] = [
    {
        "name": "man_page",
        "description": (
            "Read a plain-text excerpt of an installed local manual page. "
            "Read-only; does not run the named command, fetch documentation from "
            "the web, or accept paths or command flags as page names. "
            "Use optional find to locate a flag or keyword beyond the initial excerpt. "
            f"Requires man on PATH; output hard cap {HARD_CAP} characters. "
            "Omit section unless known; malformed sections are ignored, "
            "and an unreadable section falls back to the default page. "
            "Example: man_page(page='ls', find='-S')."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "page": {"type": "string", "description": "Manual page name, e.g. ls"},
                "section": {
                    "type": "string",
                    "description": "Optional known manual section; malformed values are ignored",
                },
                "find": {
                    "type": "string",
                    "description": (
                        "Optional literal search in the entire page, e.g. -S or sort; "
                        "flags are case-sensitive, other terms ignore case (max 128 chars)"
                    ),
                },
                "max_chars": {
                    "type": "integer",
                    "description": (
                        f"Soft output cap, default {DEFAULT_MAX_CHARS}, hard cap {HARD_CAP}"
                    ),
                },
            },
            "required": ["page"],
        },
    }
]


def _handle_tool_call(name: str, args: dict[str, Any]) -> ToolResult:
    """Find an argument-tolerant page and return a bounded result or error."""
    if name != "man_page":
        return ToolResult(text="unknown tool", is_error=True)
    section = args.get("section")
    if section is not None:
        if not isinstance(section, (str, int)) or isinstance(section, bool):
            return ToolResult(text="Invalid section: use a string or integer.", is_error=True)
        section = str(section)
        if not is_valid_section(section):
            # A guessed optional section must not prevent a valid page lookup.
            section = None

    page = extract_string(
        {key: value for key, value in args.items() if key not in ("section", "find")},
        ("page", "command", "name", "topic", "manual"),
    )
    if not page:
        return ToolResult(text="man_page: missing 'page' argument.", is_error=True)

    find = args.get("find")
    if find is not None and not isinstance(find, str):
        return ToolResult(text="Invalid find: use a string.", is_error=True)

    max_chars = min(extract_int(args, ("max_chars",), DEFAULT_MAX_CHARS), HARD_CAP)
    try:
        if find is None:
            text = read_man_page(page, section, max_chars=max_chars)
        else:
            text = read_man_page(page, section, max_chars=max_chars, find=find)
    except ManError as exc:
        return ToolResult(text=truncate_to(str(exc), HARD_CAP)[0], is_error=True)
    return ToolResult(text=text)


def main() -> None:
    """Entry point declared in pyproject.toml as apfel-mcp-man."""
    run_server(
        server_name=SERVER_NAME,
        server_version=SERVER_VERSION,
        tools=TOOLS,
        tool_handler=_handle_tool_call,
    )


if __name__ == "__main__":
    main()

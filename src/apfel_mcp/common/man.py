"""Read-only, bounded lookup of a page from the local man database."""

from __future__ import annotations

import os
import re
import subprocess

from apfel_mcp.common.budget import truncate_to

HARD_CAP = 3000
DEFAULT_MAX_CHARS = 2000
TIMEOUT = 5
_PAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}\Z", re.ASCII)
_SECTION = re.compile(r"(?:[1-9][A-Za-z0-9]{0,7}|[nl])\Z", re.ASCII)
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_OVERSTRIKE = re.compile(r".\x08")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")


class ManError(Exception):
    """A local manual page could not be read."""


def read_man_page(
    page: str,
    section: str | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
) -> str:
    """Return a bounded plain-text excerpt for an installed man page.

    Only named pages (and optionally a conventional manual section) are
    allowed, not paths, flags or shell commands. The trusted system man
    executable and its normal manual database are used; none are installed
    or downloaded here.
    """
    if not _PAGE.fullmatch(page):
        raise ManError("Invalid page name: use a short name such as ls or printf, not a path.")
    if section is not None and not _SECTION.fullmatch(section):
        raise ManError("Invalid section: use a manual section such as 1, 3, 3p or n.")
    command = ["man", "-P", "cat"]
    if section is not None:
        command.append(section)
    command.append(page)

    env = os.environ.copy()
    for key in ("MANOPT", "MANROFFOPT", "MAN_KEEP_FORMATTING"):
        env.pop(key, None)
    env.update(MANPAGER="cat", PAGER="cat", MANWIDTH="80")

    try:
        result = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT,
            env=env,
            check=False,
            shell=False,
        )
    except FileNotFoundError as exc:
        raise ManError("man is not installed or is not on PATH.") from exc
    except subprocess.TimeoutExpired as exc:
        raise ManError("Manual-page lookup timed out.") from exc
    except OSError as exc:
        raise ManError("The local man program could not start.") from exc

    if result.returncode or not result.stdout.strip():
        raise ManError("No readable manual page found for that name and section.")

    # BSD man/nroff may emit overstrikes; strip the formatting and controls.
    text = _OVERSTRIKE.sub("", _ANSI.sub("", result.stdout))
    text = _CONTROL.sub("", text)
    cap = max(1, min(max_chars, HARD_CAP))
    return truncate_to(text, cap)[0]

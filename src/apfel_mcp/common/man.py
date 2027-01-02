"""Read-only, bounded lookup of a page from the local man database."""

from __future__ import annotations

import os
import re
import subprocess
import time

from apfel_mcp.common.budget import truncate_to

HARD_CAP = 3000
DEFAULT_MAX_CHARS = 2000
TIMEOUT = 5
_PAGE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,127}\Z", re.ASCII)
_SECTION = re.compile(r"(?:[1-9][A-Za-z0-9]{0,7}|[nl])\Z", re.ASCII)
_ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_OVERSTRIKE = re.compile(r".\x08")
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")
_FLAG = re.compile(r"-{1,2}[A-Za-z0-9][A-Za-z0-9_-]*\Z")
_FIND_MAX = 128
_CONTEXT_CHARS = 600
_TRUNCATION_HINT = '\n\n[... truncated; more text exists. Use find="term".]'


class ManError(Exception):
    """A local manual page could not be read."""


def is_valid_section(section: str) -> bool:
    """Whether a section can be passed as a literal manual lookup argument."""
    return bool(_SECTION.fullmatch(section))


def read_man_page(
    page: str,
    section: str | None = None,
    max_chars: int = DEFAULT_MAX_CHARS,
    find: str | None = None,
) -> str:
    """Return a bounded plain-text excerpt for an installed man page.

    Only named pages (and optionally a conventional manual section) are
    allowed, not paths, flags or shell commands. The trusted system man
    executable and its normal manual database are used; none are installed
    or downloaded here. The optional find string is searched only in the
    normalized stdout, never included in the command or environment.
    """
    if not _PAGE.fullmatch(page):
        raise ManError(
            "Invalid page name: use a short name such as ls or printf, not a path or command. "
            "Put flags in find."
        )
    if section is not None and not is_valid_section(section):
        raise ManError("Invalid section: use a manual section such as 1, 3, 3p or n.")
    if find is not None:
        if (
            not isinstance(find, str)
            or not find.strip()
            or len(find) > _FIND_MAX
            or not find.isprintable()
        ):
            raise ManError("Invalid find: use a short printable search string (1-128 chars).")
        find = find.strip()
    env = os.environ.copy()
    for key in ("MANOPT", "MANROFFOPT", "MAN_KEEP_FORMATTING"):
        env.pop(key, None)
    env.update(MANPAGER="cat", PAGER="cat", MANWIDTH="80")

    deadline = time.monotonic() + TIMEOUT

    def lookup(selected_section: str | None) -> subprocess.CompletedProcess[str]:
        command = ["man", "-P", "cat"]
        if selected_section is not None:
            command.append(selected_section)
        command.append(page)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ManError("Manual-page lookup timed out.")
        try:
            return subprocess.run(
                command,
                stdin=subprocess.DEVNULL,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=remaining,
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

    result = lookup(section)
    fallback = section is not None and (result.returncode != 0 or not result.stdout.strip())
    if fallback:
        result = lookup(None)
    if result.returncode or not result.stdout.strip():
        raise ManError("No readable manual page found for that name and section.")

    # BSD man/nroff may emit overstrikes; strip the formatting and controls.
    text = _OVERSTRIKE.sub("", _ANSI.sub("", result.stdout))
    text = _CONTROL.sub("", text)
    cap = max(1, min(max_chars, HARD_CAP))
    prefix = ""
    if fallback:
        # Identify the actual default page using its header when available.
        # Do not infer a section when the formatter does not supply one.
        title = re.match(
            r"\s*(" + re.escape(page) + r"\([A-Za-z0-9]+\))(?=\s|$)",
            text,
            flags=re.IGNORECASE,
        )
        actual = title.group(1) if title else page
        prefix = f"[{page}({section}) unavailable; using default manual: {actual}.]\n\n"
        if len(prefix) >= cap:
            return truncate_to(prefix, cap)[0]
        cap -= len(prefix)
    if find is not None:
        return prefix + _find_passages(text, find, cap)
    if len(text) <= cap:
        return prefix + text
    if cap <= len(_TRUNCATION_HINT):
        return prefix + truncate_to(text, cap)[0]
    return prefix + text[: cap - len(_TRUNCATION_HINT)] + _TRUNCATION_HINT


def _find_passages(text: str, query: str, cap: int) -> str:
    """Find literal context in the complete, already normalized page.

    For option-shaped queries match whole, case-sensitive flags and prefer
    definition lines over incidental references in examples or the synopsis.
    Other literal keywords are case-insensitive. Each match gets bounded
    context, including a few following wrapped lines, without crossing the
    next option or blank paragraph. The shared truncator caps the result.
    """
    is_flag = bool(_FLAG.fullmatch(query))
    if is_flag:
        pattern = re.compile(r"(?<![\w-])" + re.escape(query) + r"(?![\w-])")
    else:
        pattern = re.compile(re.escape(query), re.IGNORECASE)
    lines = text.splitlines()
    hits = []
    for index, line in enumerate(lines):
        match = pattern.search(line)
        if match:
            definition = is_flag and line.lstrip().startswith("-")
            hits.append((not definition, index, match.start(), match.end()))
    if not hits:
        return truncate_to("No matches found in the manual page.", cap)[0]
    hits.sort()
    passages = []
    covered: set[int] = set()
    used = 0
    for _, index, start, end in hits:
        if index in covered:
            continue
        line = lines[index]
        # Keep a hit visible even when a single source line is very long.
        budget = min(_CONTEXT_CHARS, cap)
        before = min(start, max(0, (budget - (end - start)) // 4))
        left = start - before
        right = max(end, left + max(1, budget - 2))
        excerpt = ("…" if left else "") + line[left:right]
        if right < len(line):
            excerpt += "…"
        covered.add(index)
        for following in range(index + 1, min(index + 5, len(lines))):
            candidate = lines[following]
            if not candidate.strip() or candidate.lstrip().startswith("-"):
                break
            # Preserve a following line if it contains another match by
            # letting it get its own excerpt; avoid duplicate context.
            if pattern.search(candidate):
                break
            remaining = budget - len(excerpt) - 1
            if remaining <= 0:
                break
            excerpt += "\n" + candidate[:remaining]
            covered.add(following)
            if len(candidate) > remaining:
                excerpt += "…"
                break
        passages.append(excerpt)
        used += len(excerpt) + 2
        if used >= cap:
            # Include an omission marker if later matches cannot be shown.
            if len(passages) < len(hits):
                passages.append("[More matching passages omitted.]")
            break
    return truncate_to("\n\n".join(passages), cap)[0]

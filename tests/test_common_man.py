"""Tests for a bounded local manual-page lookup."""

from __future__ import annotations

import subprocess
from unittest.mock import patch

import pytest

from apfel_mcp.common.man import HARD_CAP, ManError, read_man_page


def test_looks_up_page_in_selected_section_without_shell(monkeypatch):
    monkeypatch.setenv("MANOPT", "--unsafe-overrides")
    response = subprocess.CompletedProcess([], 0, "PRINTF(3)\n\nDESCRIPTION\n", "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response) as run:
        result = read_man_page("printf", "3")
    command, = run.call_args.args
    assert command == ["man", "-P", "cat", "3", "printf"]
    kwargs = run.call_args.kwargs
    assert not kwargs.get("shell", False)
    assert kwargs["timeout"] <= 10
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert kwargs["env"]["MANPAGER"] == "cat"
    assert "MANOPT" not in kwargs["env"]
    assert "PRINTF(3)" in result


@pytest.mark.parametrize("page", ["--help", "../file", "/tmp/f", "a;whoami", "a b", ""])
def test_rejects_path_option_or_shell_text(page):
    with patch("apfel_mcp.common.man.subprocess.run") as run, pytest.raises(ManError):
        read_man_page(page)
    run.assert_not_called()


@pytest.mark.parametrize("section", ["--help", "../1", "3;ls", "1 2", "", "123456789"])
def test_rejects_invalid_section(section):
    with patch("apfel_mcp.common.man.subprocess.run") as run, pytest.raises(ManError):
        read_man_page("ls", section)
    run.assert_not_called()


def test_output_is_hard_capped_with_visible_truncation():
    response = subprocess.CompletedProcess([], 0, "x" * 20_000, "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response):
        assert len(read_man_page("ls", max_chars=99_999)) <= HARD_CAP
        assert "truncated" in read_man_page("ls", max_chars=300)
        assert len(read_man_page("ls", max_chars=300)) <= 300


@pytest.mark.parametrize(
    ("exc", "expected"),
    [
        (FileNotFoundError(), "not installed"),
        (subprocess.TimeoutExpired(["man"], 10), "timed out"),
        (OSError(), "could not"),
    ],
)
def test_subprocess_failures_become_clear_errors(exc, expected):
    with (
        patch("apfel_mcp.common.man.subprocess.run", side_effect=exc),
        pytest.raises(ManError, match=expected),
    ):
        read_man_page("ls")


def test_missing_manual_becomes_helpful_error():
    response = subprocess.CompletedProcess([], 16, "", "No manual entry for missing")
    with (
        patch("apfel_mcp.common.man.subprocess.run", return_value=response),
        pytest.raises(ManError, match="manual page"),
    ):
        read_man_page("missing")


def test_removes_backspace_formatting_and_ansi_sequences():
    response = subprocess.CompletedProcess([], 0, "\x1b[1mN\x08NAME\x1b[0m\n", "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response):
        assert read_man_page("ls") == "NAME\n"


@pytest.mark.parametrize(
    ("page", "find", "offset", "answer"),
    [
        ("ls", "-S", 3500, "sort by file size"),
        ("grep", "-v", 9200, "select non-matching lines"),
        ("tar", "--strip-components", 27600, "remove leading path components"),
    ],
)
def test_search_reaches_options_beyond_the_initial_budget(page, find, offset, answer):
    initial = "NAME\n" + "Other option descriptions. " * 2000
    # Actual offsets are approximate, with the requested flag well past the initial cap.
    text = initial[:offset] + f"\n\n    {find}\n        {answer}\n\nOTHER\n"
    response = subprocess.CompletedProcess([], 0, text, "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response) as run:
        assert answer not in read_man_page(page, max_chars=3000)
        result = read_man_page(page, max_chars=3000, find=find)
    assert find in result and answer in result
    assert len(result) <= HARD_CAP
    assert run.call_args.args[0] == ["man", "-P", "cat", page]


def test_flag_search_is_case_sensitive_and_uses_normalized_text():
    text = "    -s\n        lowercase option\n\n    -\x1b[1mS\x1b[0m\n        sort by size\n"
    response = subprocess.CompletedProcess([], 0, text, "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response):
        result = read_man_page("ls", find="-S")
    assert "sort by size" in result
    assert "lowercase option" not in result


def test_search_missing_reports_no_matches_not_page_prefix():
    response = subprocess.CompletedProcess([], 0, "NAME\nls manual\n", "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response):
        result = read_man_page("ls", find="--made-up")
    assert "no match" in result.lower()
    assert "ls manual" not in result


def test_truncated_page_has_search_hint_within_budget():
    response = subprocess.CompletedProcess([], 0, "x" * 20000, "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response):
        result = read_man_page("ls", max_chars=300)
    assert "find" in result and "truncated" in result
    assert len(result) <= 300


@pytest.mark.parametrize("size", [1, 16, 100, 300, 3000, 99999])
def test_search_respects_soft_and_hard_cap(size):
    text = "x" * 12000 + "\n\n    -S\n        " + "sort " * 2000
    response = subprocess.CompletedProcess([], 0, text, "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response):
        result = read_man_page("ls", max_chars=size, find="-S")
    assert len(result) <= min(size, HARD_CAP)
    if size >= 100:
        assert "-S" in result


@pytest.mark.parametrize("find", ["", "   ", "\n", "x\x00y", "x" * 129])
def test_invalid_find_rejected_before_subprocess(find):
    with patch("apfel_mcp.common.man.subprocess.run") as run, pytest.raises(ManError):
        read_man_page("ls", find=find)
    run.assert_not_called()


def test_exact_flag_definition_precedes_incidental_references():
    text = (
        "SYNOPSIS\n    ls -S\n\n"
        + "Earlier section\n" * 1000
        + "\n    -SS\n        unrelated flag\n\n"
        + "    -s\n        show blocks\n\n"
        + "    -S\n        sort by size\n\n"
    )
    response = subprocess.CompletedProcess([], 0, text, "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response):
        result = read_man_page("ls", find="-S", max_chars=100)
    assert result.index("sort by size") < result.index("ls -S")
    assert "unrelated flag" not in result and "show blocks" not in result


def test_term_search_treats_regex_metacharacters_literally_and_ignores_case():
    response = subprocess.CompletedProcess(
        [], 0, "SPECIAL\n    aXb\n\n    A.B is an actual literal.\n", ""
    )
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response):
        result = read_man_page("example", find="a.b")
    assert "A.B is an actual literal." in result
    assert "aXb" not in result


def test_search_context_includes_hit_in_long_single_line():
    response = subprocess.CompletedProcess([], 0, "x" * 10000 + " -v select lines", "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response):
        result = read_man_page("grep", find="-v", max_chars=200)
    assert "-v select lines" in result and len(result) <= 200


def test_long_alias_definition_preferred_over_synopsis():
    text = (
        "SYNOPSIS\n    grep --invert-match PATTERN\n\n"
        + "irrelevant\n" * 1000
        + "\n    -v, --invert-match\n        select non-matching lines\n"
    )
    response = subprocess.CompletedProcess([], 0, text, "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=response):
        result = read_man_page("grep", find="--invert-match", max_chars=100)
    assert result.startswith("    -v, --invert-match")
    assert "select non-matching lines" in result


@pytest.mark.parametrize(("page", "section", "flag", "answer"), [
    ("grep", "3", "-v", "select non-matching lines"),
    ("ls", "2", "-S", "sort by size"),
    ("tar", "8", "--strip-components", "remove leading components"),
])
def test_wrong_section_falls_back_to_default_and_identifies_it(page, section, flag, answer):
    missing = subprocess.CompletedProcess([], 16, "", "No manual entry")
    found = subprocess.CompletedProcess(
        [], 0, f"{page.upper()}(1)\n" + "intro\n" * 500 + f"\n    {flag}\n        {answer}\n", ""
    )
    with patch("apfel_mcp.common.man.subprocess.run", side_effect=[missing, found]) as run:
        result = read_man_page(page, section, find=flag, max_chars=200)
    assert [c.args[0] for c in run.call_args_list] == [
        ["man", "-P", "cat", section, page], ["man", "-P", "cat", page]
    ]
    assert all(c.kwargs["timeout"] <= 5 and not c.kwargs["shell"] for c in run.call_args_list)
    assert f"{page}({section})" in result and f"{page.upper()}(1)" in result
    assert "default" in result and answer in result and len(result) <= 200


def test_section_fallback_preserves_cap_and_search_hint():
    missing = subprocess.CompletedProcess([], 1, "", "No manual entry")
    found = subprocess.CompletedProcess([], 0, "LS(1)\n" + "x" * 5000, "")
    with patch("apfel_mcp.common.man.subprocess.run", side_effect=[missing, found]):
        result = read_man_page("ls", "2", max_chars=150)
    assert len(result) <= 150 and "LS(1)" in result and "find" in result


def test_fallback_without_recognizable_title_does_not_guess_section():
    missing = subprocess.CompletedProcess([], 0, " ", "")
    found = subprocess.CompletedProcess([], 0, "DESCRIPTION\nDetails\n", "")
    with patch("apfel_mcp.common.man.subprocess.run", side_effect=[missing, found]):
        result = read_man_page("ls", "2")
    assert "default" in result and "DESCRIPTION" in result
    assert "ls(1)" not in result.lower()


def test_both_section_and_default_missing_returns_error():
    missing = subprocess.CompletedProcess([], 16, "", "No manual entry")
    with (
        patch("apfel_mcp.common.man.subprocess.run", return_value=missing) as run,
        pytest.raises(ManError, match="manual page"),
    ):
        read_man_page("unknown", "3")
    assert run.call_count == 2


def test_fallback_uses_only_remaining_timeout():
    missing = subprocess.CompletedProcess([], 16, "", "")
    found = subprocess.CompletedProcess([], 0, "GREP(1)\n", "")
    with (
        patch("apfel_mcp.common.man.time.monotonic", side_effect=[100, 100, 104]),
        patch("apfel_mcp.common.man.subprocess.run", side_effect=[missing, found]) as run,
    ):
        read_man_page("grep", "3")
    assert [c.kwargs["timeout"] for c in run.call_args_list] == [5, 1]


def test_timeout_with_explicit_section_does_not_retry():
    with (
        patch(
            "apfel_mcp.common.man.subprocess.run",
            side_effect=subprocess.TimeoutExpired("man", 5),
        ) as run,
        pytest.raises(ManError, match="timed out"),
    ):
        read_man_page("grep", "3")
    run.assert_called_once()


def test_existing_section_without_find_match_does_not_retry():
    existing = subprocess.CompletedProcess([], 0, "PRINTF(3)\nExisting page", "")
    with patch("apfel_mcp.common.man.subprocess.run", return_value=existing) as run:
        result = read_man_page("printf", "3", find="missing")
    assert "No matches" in result
    run.assert_called_once()

def test_fallback_does_not_start_after_timeout_budget_exhausted():
    missing = subprocess.CompletedProcess([], 16, "", "")
    with (
        patch("apfel_mcp.common.man.time.monotonic", side_effect=[100, 100, 105]),
        patch("apfel_mcp.common.man.subprocess.run", return_value=missing) as run,
        pytest.raises(ManError, match="timed out"),
    ):
        read_man_page("grep", "3")
    run.assert_called_once()

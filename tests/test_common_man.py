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

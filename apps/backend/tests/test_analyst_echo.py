"""A script's trailing bare expression is printed, as in a notebook (no DB)."""

import contextlib
import io

import pytest

from backend.analyst.tools import echo_last_expression


def _run(code: str) -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        exec(echo_last_expression(code), {})
    return out.getvalue()


def test_a_trailing_name_is_printed():
    code = "issues = [[], ['negative slope']]\nissues"
    assert _run(code) == "[[], ['negative slope']]\n"


def test_a_multi_line_expression_is_printed():
    code = "x = 2\n(\n    x\n    + 3\n)"
    assert _run(code) == "5\n"


def test_an_expression_after_a_semicolon_is_printed():
    assert _run("a = 4; a * 2") == "8\n"


@pytest.mark.parametrize(
    "code",
    [
        "x = 1\nprint(x)",  # already printed
        "x = [3, 1]\nx.sort()",  # returns None
        "x = 1",  # no trailing expression
    ],
)
def test_nothing_extra_is_printed(code):
    assert _run(code) == ("1\n" if "print" in code else "")


def test_code_that_does_not_parse_is_left_for_the_sandbox_to_report():
    assert echo_last_expression("def broken(:") == "def broken(:"

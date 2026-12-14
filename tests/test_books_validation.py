"""The check that fails `make validate-epub` on an epubveri warning (qslex.books.validation), against reports in the shape epubveri 0.58.0 writes with `--format json`. None of these tests runs epubveri, which `make check` does not download."""

import io
import json
import subprocess
import sys
from pathlib import Path

import pytest

from qslex.books import validation

REPO = Path(__file__).resolve().parent.parent


def report(*summaries: dict[str, object]) -> dict[str, object]:
    return {
        "tool": "epubveri",
        "tool_version": "0.58.0+b1bf131",
        "convention": "0.7",
        "status": "ok",
        "inputs": [
            {
                "path": f"book-{number}.epub",
                "status": "ok",
                "summary": summary,
                "items": [],
            }
            for number, summary in enumerate(summaries, 1)
        ],
    }


def counts(**changed: object) -> dict[str, object]:
    summary: dict[str, object] = {
        "fatal": 0,
        "error": 0,
        "warning": 0,
        "info": 0,
        "usage": 0,
        "suppressed": ["usage"],
    }
    summary.update(changed)
    return summary


def test_a_report_with_no_findings_passes() -> None:
    assert validation.failures(report(counts(), counts())) == []


def test_a_warning_fails_and_names_the_epub() -> None:
    assert validation.failures(report(counts(), counts(warning=2))) == [
        "book-2.epub: 2 warning"
    ]


def test_errors_and_fatal_errors_fail_too() -> None:
    assert validation.failures(report(counts(fatal=1, error=3, warning=1))) == [
        "book-1.epub: 1 fatal, 3 error, 1 warning"
    ]


def test_info_and_usage_findings_do_not_fail() -> None:
    assert validation.failures(report(counts(info=4, usage=7))) == []


@pytest.mark.parametrize(
    "broken",
    [
        {},
        [],
        {"inputs": []},
        {"inputs": "book.epub"},
        {"inputs": ["book.epub"]},
        {"inputs": [{"path": "book.epub"}]},
        report({"fatal": 0, "error": 0}),
        report(counts(warning="0")),
        report(counts(warning=None)),
        report(counts(warning=True)),
        report(counts(warning=-1)),
    ],
)
def test_a_report_in_another_shape_is_an_error_and_not_a_pass(broken: object) -> None:
    with pytest.raises(validation.ReportError):
        validation.failures(broken)


def test_the_exit_status_is_0_1_or_2(capsys: pytest.CaptureFixture[str]) -> None:
    assert validation.main(io.StringIO(json.dumps(report(counts())))) == 0
    assert capsys.readouterr().err == ""
    assert validation.main(io.StringIO(json.dumps(report(counts(warning=1))))) == 1
    assert capsys.readouterr().err == "epubveri: book-1.epub: 1 warning\n"
    # epubveri prints nothing on standard output when it cannot run.
    assert validation.main(io.StringIO("")) == 2
    assert "cannot be read" in capsys.readouterr().err
    assert validation.main(io.StringIO("{}")) == 2
    assert "lists no inputs" in capsys.readouterr().err


def test_the_command_runs_with_no_packages_installed() -> None:
    # The Pages workflow runs it with a Python from actions/setup-python: -S leaves out site-packages, and -I the environment's paths.
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-c",
            "import sys; sys.path.insert(0, sys.argv[1]); "
            "from qslex.books.validation import main; sys.exit(main())",
            str(REPO / "src"),
        ],
        input=json.dumps(report(counts(warning=1))),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 1
    assert result.stderr == "epubveri: book-1.epub: 1 warning\n"

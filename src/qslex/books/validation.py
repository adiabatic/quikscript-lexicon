"""Fails when epubveri's JSON report counts a warning for an EPUB (docs/books.md#validating-the-epubs).

epubveri's exit status is 0 for an EPUB that has warnings and no errors, and it has no option that changes this. `make validate-epub` therefore runs epubveri a second time with `--format json` and gives the report to `python -m qslex.books.validation` on standard input. This module needs only the standard library, because the Pages workflow runs it with a Python that has no packages installed.
"""

import json
import sys
from typing import TextIO

# epubveri's own exit status covers fatal and error. They are counted here as well, so this command's exit status is right when it is given a report by itself.
FAILING = ("fatal", "error", "warning")

FOUND = 1
UNREADABLE = 2


class ReportError(ValueError):
    """An epubveri JSON report that does not have the shape `failures()` reads."""


def failures(report: object) -> list[str]:
    """One line for each input of an epubveri JSON report that has a fatal error, an error or a warning: its path and the count of each.

    Raises ReportError when the report has no inputs, or an input has no summary with a whole-number count for each of those severities. A release of epubveri that changes the report's format then fails the check, where reading a missing count as 0 would pass every EPUB."""
    inputs = report.get("inputs") if isinstance(report, dict) else None
    if not isinstance(inputs, list) or not inputs:
        raise ReportError("the report lists no inputs")
    lines: list[str] = []
    for entry in inputs:
        if not isinstance(entry, dict):
            raise ReportError("an input is not an object")
        path = entry.get("path")
        summary = entry.get("summary")
        if not isinstance(summary, dict):
            raise ReportError(f"{path}: the input has no summary")
        found: list[str] = []
        for severity in FAILING:
            count = summary.get(severity)
            # bool is a subclass of int, and true is not a count.
            if not isinstance(count, int) or isinstance(count, bool) or count < 0:
                raise ReportError(
                    f"{path}: the summary has no count of {severity} findings"
                )
            if count:
                found.append(f"{count} {severity}")
        if found:
            lines.append(f"{path}: {', '.join(found)}")
    return lines


def main(stream: TextIO | None = None) -> int:
    """Read an epubveri JSON report from `stream`, by default standard input, and return the exit status: 0 when no input has a fatal error, an error or a warning, 1 when one has, and 2 when the report cannot be read."""
    try:
        lines = failures(json.load(stream if stream is not None else sys.stdin))
    except (json.JSONDecodeError, ReportError) as error:
        print(f"epubveri's JSON report cannot be read: {error}", file=sys.stderr)
        return UNREADABLE
    for line in lines:
        print(f"epubveri: {line}", file=sys.stderr)
    return FOUND if lines else 0


if __name__ == "__main__":
    sys.exit(main())

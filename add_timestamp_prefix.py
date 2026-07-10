#!/usr/bin/env python3

"""
Prefix filenames with a standardized "YYYY-MM-DD HH-MM " timestamp.

Dates are recognized in any of these forms: "YYYY-MM-DD", "YYYYMMDD",
"D.M.YYYY" (day and month may be one or two digits, with or without a
leading zero), or "DMMMYYYY" with an English three-letter month name
(e.g. "1jan2025", "07dec2022"; the month is case-insensitive). A match
is only accepted when its year lies within a plausible range (2000-2035),
which guards against stray digit runs being misread as dates. Whatever
the input form, the emitted prefix is always standardized to
"YYYY-MM-DD".

The date is resolved from the first available source, in priority order:

1. The filename ("title"). If a date appears anywhere in the name, it is
   removed from its original position and re-emitted, standardized, at the
   front. This never doubles an existing date.
2. The file's text content. The OLDEST date found in the text is used.
3. The file's creation/birth time, falling back to the modification time
   when no birth time is recorded.

The time is coupled to the date's source: it is only used when it comes
from the same place as the date.

- Title date  -> a time adjacent to that date in the filename.
- Content date -> a time adjacent to that same date occurrence (i.e. on
  its own line), never a time from another line.
- Birth/mtime -> the time component of that timestamp.

When a date is found without a same-source time, the prefix is date-only
("YYYY-MM-DD "); no time is invented.

Files are matched with shell-style patterns such as "*.md", searched
non-recursively unless --recursive is given.

Note: On Linux the birth/creation time is only available when the
filesystem and kernel support it (statx). Otherwise the modification
time is used.
"""

from __future__ import annotations

import argparse
import glob
import os
import re
import sys
from datetime import date, datetime, time
from pathlib import Path
from typing import Optional


# A date optionally followed by an adjacent time. Four date shapes are
# accepted (tried in this order): ISO "YYYY-MM-DD", compact "YYYYMMDD",
# German-style "D.M.YYYY" (day and month may be one or two digits, with or
# without a leading zero), and "DMMMYYYY" with an English three-letter
# month name (e.g. "1jan2025"; case-insensitive). The date is guarded
# against being part of a longer run of digits. The time must be separated
# from the date by a short run of common separators and must use an
# explicit hour/minute separator.
DATE_TIME_PATTERN = re.compile(
    r"""
    (?<!\d)
    (?P<date>
        \d{4}-\d{2}-\d{2}
      | \d{8}
      | \d{1,2}\.\d{1,2}\.\d{4}
      | \d{1,2}(?i:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\d{4}
    )
    (?!\d)
    (?:
        [ T_.,;/-]{1,3}
        (?P<hour>\d{2})
        [-:h.]
        (?P<minute>\d{2})
        (?!\d)
    )?
    """,
    re.VERBOSE,
)

# strptime formats matching, in order, the date shapes in DATE_TIME_PATTERN.
# %m/%d accept both zero-padded and unpadded values; %b is case-insensitive.
DATE_FORMATS = ("%Y-%m-%d", "%Y%m%d", "%d.%m.%Y", "%d%b%Y")

# Plausible year range for a note's date. Matches whose year falls outside
# this range are rejected, which guards against stray digit runs (IDs,
# amounts, phone numbers) being misread as dates.
MIN_YEAR = 2000
MAX_YEAR = 2035

# Cap how much of a file is scanned for content dates.
CONTENT_READ_LIMIT = 2_000_000


class RenameError(Exception):
    pass


def _parse_date(text: str) -> Optional[date]:
    for date_format in DATE_FORMATS:
        try:
            parsed = datetime.strptime(text, date_format).date()
        except ValueError:
            continue

        if MIN_YEAR <= parsed.year <= MAX_YEAR:
            return parsed

        return None

    return None


def _parse_time(hour: Optional[str], minute: Optional[str]) -> Optional[time]:
    if hour is None or minute is None:
        return None

    hour_value, minute_value = int(hour), int(minute)
    if 0 <= hour_value <= 23 and 0 <= minute_value <= 59:
        return time(hour=hour_value, minute=minute_value)

    return None


def find_date_time(
    text: str,
    oldest: bool,
) -> Optional[tuple[date, Optional[time], tuple[int, int]]]:
    """
    Search text for a date with an optional adjacent time.

    With oldest=True the earliest valid date is returned (used for file
    content). Otherwise the first valid date is returned (used for the
    filename). Returns (date, time_or_None, match_span) or None.
    """

    best: Optional[tuple[date, Optional[time], tuple[int, int]]] = None

    for match in DATE_TIME_PATTERN.finditer(text):
        date_value = _parse_date(match.group("date"))
        if date_value is None:
            continue

        time_value = _parse_time(match.group("hour"), match.group("minute"))
        candidate = (date_value, time_value, match.span())

        if not oldest:
            return candidate

        if best is None or date_value < best[0]:
            best = candidate

    return best


def creation_timestamp(path: Path) -> tuple[datetime, str]:
    """
    Return the file's timestamp and its source.

    Prefers the birth/creation time and falls back to the modification
    time when no creation time is recorded.
    """

    stat = path.stat()

    birth = getattr(stat, "st_birthtime", None)
    if birth:
        return datetime.fromtimestamp(birth), "creation"

    return datetime.fromtimestamp(stat.st_mtime), "modification"


def content_date_time(
    path: Path,
) -> Optional[tuple[date, Optional[time], tuple[int, int]]]:
    """Return the oldest date (and its adjacent time) in the file's text."""

    try:
        with path.open("rb") as handle:
            data = handle.read(CONTENT_READ_LIMIT)
    except OSError:
        return None

    text = data.decode("utf-8", errors="ignore")
    return find_date_time(text, oldest=True)


def format_prefix(date_value: date, time_value: Optional[time]) -> str:
    if time_value is None:
        return f"{date_value:%Y-%m-%d}"

    return f"{date_value:%Y-%m-%d} {time_value.hour:02d}-{time_value.minute:02d}"


def strip_span(stem: str, span: tuple[int, int]) -> str:
    """Remove a matched span from a filename stem and tidy separators."""

    start, end = span
    remainder = stem[:start] + stem[end:]
    remainder = re.sub(r"\s{2,}", " ", remainder)
    return remainder.strip(" -_")


def resolve_prefix(source: Path) -> tuple[str, str, str]:
    """
    Work out the standardized prefix for a file.

    Returns (prefix, remaining_stem, source_kind). The remaining stem is
    what should follow the prefix: for a title date the date is stripped
    out; otherwise the whole stem is kept.
    """

    stem = source.stem

    title = find_date_time(stem, oldest=False)
    if title is not None:
        date_value, time_value, span = title
        return format_prefix(date_value, time_value), strip_span(stem, span), "title"

    content = content_date_time(source)
    if content is not None:
        date_value, time_value, _ = content
        return format_prefix(date_value, time_value), stem, "content"

    stamp, kind = creation_timestamp(source)
    return format_prefix(stamp.date(), stamp.time()), stem, kind


def rename_file(source: Path, dry_run: bool) -> tuple[Optional[Path], str]:
    """
    Rename one file. Returns the destination (or None if skipped) and a
    short status describing the outcome.
    """

    prefix, remainder, source_kind = resolve_prefix(source)

    new_stem = f"{prefix} {remainder}".strip() if remainder else prefix
    new_name = new_stem + source.suffix

    if new_name == source.name:
        return None, f"already standardized ({source_kind})"

    destination = source.with_name(new_name)
    if destination.exists():
        raise RenameError(f"target already exists: {destination}")

    if not dry_run:
        source.rename(destination)

    return destination, source_kind


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Prefix filenames with a 'YYYY-MM-DD HH-MM ' timestamp.",
        epilog=(
            "examples:\n"
            "  add_timestamp_prefix.py '*.md'\n"
            "  add_timestamp_prefix.py '*.txt' '*.md'\n"
            "  add_timestamp_prefix.py -r '*.txt'      # all *.txt in all subfolders\n"
            "  add_timestamp_prefix.py --dry-run '*'   # preview every file here"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "patterns",
        nargs="*",
        help="File patterns to process, e.g. '*.md'. At least one required.",
    )
    parser.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="Search subfolders recursively",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned renames without changing files",
    )

    arguments = parser.parse_args()

    if not arguments.patterns:
        parser.print_help()
        return 1

    files = expand_patterns(arguments.patterns, arguments.recursive)

    if not files:
        print("No matching files found.")
        return 0

    failures = 0

    for source in files:
        try:
            destination, status = rename_file(source, arguments.dry_run)

            if destination is None:
                print(f"Skipped: {source} [{status}]")
                continue

            action = "Would rename" if arguments.dry_run else "Renamed"
            print(f"{action}: {source} -> {destination} [date from {status}]")

        except Exception as error:
            failures += 1
            print(f"Failed: {source}: {error}", file=sys.stderr)

    if failures:
        print(f"{failures} file(s) could not be renamed.", file=sys.stderr)
        return 1

    return 0


def expand_patterns(patterns: list[str], recursive: bool) -> list[Path]:
    """Expand shell-style patterns into a sorted, de-duplicated file list."""

    seen: set[Path] = set()
    files: list[Path] = []

    for pattern in patterns:
        if recursive and "**" not in pattern:
            head, tail = os.path.split(pattern)
            pattern = os.path.join(head, "**", tail) if head else os.path.join("**", tail)

        for match in glob.glob(pattern, recursive=recursive):
            path = Path(match)

            if not path.is_file() or path.is_symlink():
                continue

            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            files.append(path)

    return sorted(files, key=lambda path: str(path).casefold())


if __name__ == "__main__":
    raise SystemExit(main())

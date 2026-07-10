#!/usr/bin/env python3

"""
Prefix filenames with a "YYYY-MM-DD HH-MM " timestamp.

Rules:
1. Files whose name already begins with a YYYY-MM-DD date are left alone.
2. The prefix is taken from the file's creation/birth time.
3. When no creation time is available, the last modification time is used.
4. Files are matched with shell-style patterns such as "*.md".
5. Patterns are searched non-recursively unless --recursive is given.

Examples:
    notes.md            -> 2025-04-18 14-35 notes.md
    2025-04-18 old.md   -> unchanged (already dated)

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
from datetime import datetime
from pathlib import Path
from typing import Optional


# A leading YYYY-MM-DD date means the file is considered already prefixed.
LEADING_DATE_PATTERN = re.compile(r"^\d{4}-\d{2}-\d{2}")


class RenameError(Exception):
    pass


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


def already_prefixed(name: str) -> bool:
    return LEADING_DATE_PATTERN.match(name) is not None


def target_path(source: Path, timestamp: datetime) -> Path:
    prefix = timestamp.strftime("%Y-%m-%d %H-%M")
    return source.with_name(f"{prefix} {source.name}")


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


def rename_file(source: Path, dry_run: bool) -> tuple[Optional[Path], str]:
    """
    Rename one file. Returns the destination (or None if skipped) and a
    short status describing what happened.
    """

    if already_prefixed(source.name):
        return None, "already prefixed"

    timestamp, source_kind = creation_timestamp(source)
    destination = target_path(source, timestamp)

    if destination.exists():
        raise RenameError(f"target already exists: {destination}")

    if not dry_run:
        source.rename(destination)

    return destination, source_kind


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Prefix filenames with a 'YYYY-MM-DD HH-MM ' timestamp.",
    )
    parser.add_argument(
        "patterns",
        nargs="*",
        default=["*"],
        help="File patterns to process, e.g. '*.md'. Default: everything",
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
            print(f"{action}: {source} -> {destination} [{status} time]")

        except Exception as error:
            failures += 1
            print(f"Failed: {source}: {error}", file=sys.stderr)

    if failures:
        print(f"{failures} file(s) could not be renamed.", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

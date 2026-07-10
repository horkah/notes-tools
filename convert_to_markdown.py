#!/usr/bin/env python3

"""
Convert every .txt and .md file in a folder to UTF-8 Markdown.

Rules:
1. file.txt becomes file.md.
2. file.md is first renamed to file.md.old, then converted back to file.md.
3. Existing .md.old files are not overwritten unless --overwrite-old is used.
4. Filenames beginning with YYYY-MM-DD determine the file date.
5. The default time is 00:01.
6. When the date is followed by a time in HH-MM, HH:MM, or HHhMM form,
   that time is used for the modification time.
7. Linux creation/birth time cannot normally be changed. Access and
   modification times are set instead.

Files are selected with shell-style patterns such as "*.md" and are
processed non-recursively unless --recursive is specified.
"""

from __future__ import annotations

import argparse
import codecs
import glob
import locale
import os
import re
import shutil
import sys
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Optional


DATE_TIME_PATTERN = re.compile(
    r"""
    ^
    (?P<date>\d{4}-\d{2}-\d{2})
    (?:
        [\s_.-]*
        (?P<hour>\d{2})
        (?P<separator>[-:hH])
        (?P<minute>\d{2})
    )?
    """,
    re.VERBOSE,
)

BOM_ENCODINGS = (
    (codecs.BOM_UTF8, "utf-8-sig"),
    (codecs.BOM_UTF32_LE, "utf-32-le"),
    (codecs.BOM_UTF32_BE, "utf-32-be"),
    (codecs.BOM_UTF16_LE, "utf-16-le"),
    (codecs.BOM_UTF16_BE, "utf-16-be"),
)

FALLBACK_ENCODINGS = (
    "utf-8",
    "cp1252",
    "windows-1250",
    "windows-1251",
    "windows-1253",
    "windows-1254",
    "windows-1255",
    "windows-1256",
    "windows-1257",
    "windows-1258",
    "iso-8859-1",
    "iso-8859-2",
    "iso-8859-5",
    "iso-8859-7",
    "iso-8859-9",
    "iso-8859-15",
    "mac-roman",
    "cp437",
    "cp850",
)


class ConversionError(Exception):
    pass


def decode_bytes(data: bytes) -> tuple[str, str]:
    """Decode bytes and return text plus the selected encoding."""

    if not data:
        return "", "utf-8"

    for bom, encoding in BOM_ENCODINGS:
        if data.startswith(bom):
            try:
                return data.decode(encoding), encoding
            except UnicodeDecodeError:
                pass

    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        pass

    try:
        from charset_normalizer import from_bytes

        matches = from_bytes(data)
        best = matches.best()

        if best is not None and best.encoding:
            text = str(best)

            # Reject highly suspicious guesses where possible.
            chaos = getattr(best, "chaos", 0.0)
            if chaos is None or chaos <= 0.30:
                return text, best.encoding
    except ImportError:
        pass
    except Exception:
        pass

    preferred = locale.getpreferredencoding(False)
    candidates = []

    if preferred:
        candidates.append(preferred)

    candidates.extend(FALLBACK_ENCODINGS)

    seen = set()
    for encoding in candidates:
        normalized = encoding.lower().replace("_", "-")
        if normalized in seen:
            continue
        seen.add(normalized)

        try:
            return data.decode(encoding), encoding
        except (UnicodeDecodeError, LookupError):
            continue

    raise ConversionError("No suitable text encoding could be determined")


def timestamp_from_filename(filename: str) -> Optional[datetime]:
    """
    Return a timestamp derived from a filename.

    Examples:
        2025-04-18 notes.md       -> 2025-04-18 00:01
        2025-04-18 14-35.md       -> 2025-04-18 14:35
        2025-04-18_14:35.md       -> 2025-04-18 14:35
        2025-04-18-14h35.md       -> 2025-04-18 14:35
    """

    match = DATE_TIME_PATTERN.match(filename)
    if match is None:
        return None

    hour = int(match.group("hour") or 0)
    minute = int(match.group("minute") or 1)

    if not 0 <= hour <= 23:
        raise ConversionError(f"Invalid hour in filename: {hour:02d}")

    if not 0 <= minute <= 59:
        raise ConversionError(f"Invalid minute in filename: {minute:02d}")

    try:
        date_value = datetime.strptime(match.group("date"), "%Y-%m-%d")
    except ValueError as error:
        raise ConversionError(
            f"Invalid date in filename: {match.group('date')}"
        ) from error

    return date_value.replace(hour=hour, minute=minute, second=0, microsecond=0)


def set_file_times(path: Path, timestamp: datetime) -> None:
    """
    Set access and modification times.

    Python and standard Linux filesystem APIs do not provide a portable,
    supported way to modify the filesystem birth/creation time.
    """

    epoch = timestamp.timestamp()
    os.utime(path, (epoch, epoch), follow_symlinks=False)


def collect_files(patterns: list[str], recursive: bool) -> list[Path]:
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
            if path.suffix.lower() not in {".txt", ".md"}:
                continue
            if path.name.lower().endswith(".old"):
                continue

            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            files.append(path)

    return sorted(files, key=lambda path: str(path).casefold())


def check_output_collisions(files: list[Path]) -> None:
    outputs: dict[Path, list[Path]] = defaultdict(list)

    for source in files:
        destination = source.with_suffix(".md")
        outputs[destination].append(source)

    collisions = {
        destination: sources
        for destination, sources in outputs.items()
        if len(sources) > 1
    }

    if not collisions:
        return

    messages = []
    for destination, sources in collisions.items():
        source_list = ", ".join(str(source) for source in sources)
        messages.append(f"{destination}: {source_list}")

    raise ConversionError(
        "Several source files would produce the same Markdown file:\n"
        + "\n".join(messages)
    )


def convert_file(
    source: Path,
    overwrite_old: bool,
    dry_run: bool,
) -> tuple[Path, str, Optional[datetime]]:
    destination = source.with_suffix(".md")

    # Both .txt and .md originals are preserved as <name>.old before writing.
    backup = source.with_name(source.name + ".old")

    if backup.exists():
        if not overwrite_old:
            raise ConversionError(f"Backup already exists: {backup}")

        if backup.is_dir():
            raise ConversionError(f"Backup path is a directory: {backup}")

    timestamp = timestamp_from_filename(source.name)

    # Capture the original times so they can be preserved when the filename
    # carries no date. Writing a new file otherwise resets them to "now".
    original_stat = source.stat()

    if dry_run:
        data = source.read_bytes()
        _, encoding = decode_bytes(data)
        return destination, encoding, timestamp

    if backup.exists():
        backup.unlink()
    source.rename(backup)
    input_path = backup

    try:
        data = input_path.read_bytes()
        text, encoding = decode_bytes(data)

        temporary = destination.with_name(
            f".{destination.name}.{os.getpid()}.tmp"
        )

        try:
            temporary.write_text(
                text,
                encoding="utf-8",
                newline="",
            )

            shutil.copymode(input_path, temporary)
            os.replace(temporary, destination)
        finally:
            if temporary.exists():
                temporary.unlink()

        if timestamp is not None:
            set_file_times(destination, timestamp)
        else:
            # No date in the filename: keep the original file's times.
            os.utime(
                destination,
                (original_stat.st_atime, original_stat.st_mtime),
                follow_symlinks=False,
            )

        return destination, encoding, timestamp

    except Exception:
        # Restore the original file if conversion failed.
        if backup.exists() and not source.exists():
            backup.rename(source)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Convert .txt and .md files to UTF-8 Markdown."
    )
    parser.add_argument(
        "patterns",
        nargs="+",
        help="Files to process, e.g. '*.md' or a specific file name.",
    )
    parser.add_argument(
        "-r",
        "--recursive",
        action="store_true",
        help="Process subfolders recursively",
    )
    parser.add_argument(
        "--overwrite-old",
        action="store_true",
        help="Overwrite existing .md.old backup files",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show planned conversions without changing files",
    )

    arguments = parser.parse_args()

    try:
        files = collect_files(arguments.patterns, arguments.recursive)
        check_output_collisions(files)
    except ConversionError as error:
        print(f"Error: {error}", file=sys.stderr)
        return 2

    if not files:
        print("No .txt or .md files found.")
        return 0

    failures = 0

    for source in files:
        try:
            destination, encoding, timestamp = convert_file(
                source=source,
                overwrite_old=arguments.overwrite_old,
                dry_run=arguments.dry_run,
            )

            action = "Would convert" if arguments.dry_run else "Converted"
            time_text = (
                timestamp.strftime("%Y-%m-%d %H:%M")
                if timestamp is not None
                else "unchanged"
            )

            print(
                f"{action}: {source} -> {destination} "
                f"[source encoding: {encoding}; file time: {time_text}]"
            )

        except Exception as error:
            failures += 1
            print(f"Failed: {source}: {error}", file=sys.stderr)

    if failures:
        print(
            f"{failures} file(s) could not be converted.",
            file=sys.stderr,
        )
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

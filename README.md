# notes-tools

A small collection of command-line tools for wrangling plain-text notes written
across different platforms, editors, and operating systems.

Notes tend to pile up in mismatched formats: some are `.txt`, some are `.md`,
and — depending on the app that created them — they can be encoded in anything
from UTF-8 to Windows-1252 to an ancient Mac codepage. These tools help bring
that mess into a clean, consistent state.

## Requirements

- Python **3.14+**
- [`charset-normalizer`](https://pypi.org/project/charset-normalizer/) (for
  robust encoding detection)

The project uses [uv](https://github.com/astral-sh/uv) for dependency
management, but plain `pip` works too.

## Installation

Using uv:

```bash
git clone <repo-url>
cd notes-tools
uv sync
```

Or with pip:

```bash
pip install charset-normalizer
```

## Tools

### `convert_to_markdown.py`

Converts every `.txt` and `.md` file in a folder to clean, UTF-8-encoded
Markdown, and can restore a note's timestamp from its filename.

**What it does**

- Detects the source encoding automatically (BOM sniffing → UTF-8 →
  `charset-normalizer` → a broad list of legacy Windows, ISO-8859, and Mac
  codepages) and rewrites the file as UTF-8.
- Converts `file.txt` to `file.md`, keeping the original as `file.txt.old`.
- Re-encodes an existing `file.md` in place, keeping a backup as `file.md.old`.
  Existing `.old` backups are never clobbered unless you ask, and `.old` files
  are themselves never processed.
- Reads a date (and optional time) from the start of the filename and uses it to
  set the file's modification time.

**Filename timestamps**

If a filename begins with a `YYYY-MM-DD` date, that date is applied to the
file's access and modification times. An optional time may follow in several
formats:

| Filename                    | Resulting file time   |
| --------------------------- | --------------------- |
| `2025-04-18 notes.md`       | `2025-04-18 00:01`    |
| `2025-04-18 14-35.md`       | `2025-04-18 14:35`    |
| `2025-04-18_14:35.md`       | `2025-04-18 14:35`    |
| `2025-04-18-14h35.md`       | `2025-04-18 14:35`    |

When no time is given, `00:01` is used. Files without a leading date keep their
existing timestamps.

> **Note:** On Linux the filesystem birth/creation time cannot be changed
> portably, so only the access and modification times are set.

**Usage**

```bash
# Convert the Markdown files in the current folder
./convert_to_markdown.py "*.md"

# Convert both .txt and .md files
./convert_to_markdown.py "*.txt" "*.md"

# Convert a single file
./convert_to_markdown.py notes.txt

# Recurse into subfolders
./convert_to_markdown.py "*.md" --recursive

# Preview what would happen, without touching any files
./convert_to_markdown.py "*.md" --dry-run

# Allow overwriting existing .md.old backups
./convert_to_markdown.py "*.md" --overwrite-old
```

A file argument is required; running with no arguments is a usage error. Quote
patterns so the tool expands them itself, which is what `--recursive` needs.

**Options**

| Option              | Description                                     |
| ------------------- | ----------------------------------------------- |
| `patterns`          | Files to process, e.g. `*.md` (required)        |
| `-r`, `--recursive` | Process subfolders recursively                  |
| `--dry-run`         | Show planned conversions without changing files |
| `--overwrite-old`   | Overwrite existing `.md.old` backup files       |

**Safety**

- Runs a collision check first and refuses to start if two source files (e.g.
  `note.txt` and `note.md`) would resolve to the same output.
- Writes to a temporary file and atomically replaces the target, preserving the
  original file mode.
- If a conversion fails midway, the original Markdown file is restored from its
  backup.
- Symlinks and existing `.old` files are skipped.

Exit codes: `0` success, `1` one or more files failed to convert, `2` bad
arguments.

### `add_timestamp_prefix.py`

Prefixes filenames with a standardized `YYYY-MM-DD HH-MM ` timestamp, choosing
the date from the best available source.

**Where the date comes from**

The date is resolved from the first source that yields one, in priority order:

1. **The filename.** If a date appears anywhere in the name, it is pulled out of
   its original position and re-emitted, standardized, at the front — so an
   existing date is never duplicated.
2. **The file's text content.** The *oldest* date found in the text is used.
3. **The file's creation/birth time**, falling back to the last modification
   time when no birth time is recorded.

The time is tied to the date's source, and is only used when it comes from the
same place as the date:

- A **filename** date uses a time adjacent to it in the name.
- A **content** date uses a time on that same line — never a time from another
  line.
- A **birth/mtime** date uses the time component of that timestamp.

When a date is found without a same-source time, the prefix is date-only
(`YYYY-MM-DD `) — no time is invented.

**Examples**

| Filename / content                          | Result                                 |
| ------------------------------------------- | -------------------------------------- |
| `meeting 2025-03-04 notes.txt`              | `2025-03-04 meeting notes.txt`         |
| `log 2025-03-04 14-35 shift.txt`            | `2025-03-04 14-35 log shift.txt`       |
| `2025-03-04 14-35 notes.md` (already dated) | unchanged                              |
| text contains `2020-07-01 08-15 …`          | `2020-07-01 08-15 <name>`              |
| no date anywhere                            | birth (or modification) time is used   |

Files are matched with shell-style patterns such as `*.md`, and it is safe to
re-run: standardized names are left alone.

> **Note:** On Linux the birth/creation time is only available when the
> filesystem and kernel support it (statx). Otherwise the modification time is
> used.

**Usage**

```bash
# Prefix every Markdown file in the current folder
./add_timestamp_prefix.py "*.md"

# Recurse into subfolders
./add_timestamp_prefix.py "*.md" -r

# Preview what would happen, without touching any files
./add_timestamp_prefix.py "*.md" --dry-run
```

**Options**

| Option              | Description                                     |
| ------------------- | ----------------------------------------------- |
| `patterns`          | File patterns to process (default: everything)  |
| `-r`, `--recursive` | Search subfolders recursively                   |
| `--dry-run`         | Show planned renames without changing files     |

Exit codes: `0` success, `1` one or more files could not be renamed.

## License

No license has been specified yet.

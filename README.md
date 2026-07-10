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
# Convert files in the current folder
./convert_to_markdown.py

# Convert a specific folder
./convert_to_markdown.py ~/notes

# Recurse into subfolders
./convert_to_markdown.py ~/notes --recursive

# Preview what would happen, without touching any files
./convert_to_markdown.py ~/notes --dry-run

# Allow overwriting existing .md.old backups
./convert_to_markdown.py ~/notes --overwrite-old
```

**Options**

| Option              | Description                                     |
| ------------------- | ----------------------------------------------- |
| `folder`            | Folder to process (default: current folder)     |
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
arguments or an invalid folder.

### `add_timestamp_prefix.py`

Prefixes filenames with a `YYYY-MM-DD HH-MM ` timestamp taken from the file's
own metadata.

**What it does**

- Reads the file's creation/birth time and, when that is unavailable, falls back
  to the last modification time.
- Renames `notes.md` to `2025-04-18 14-35 notes.md`.
- Leaves files whose name already begins with a `YYYY-MM-DD` date untouched, so
  it is safe to run repeatedly.
- Matches files with shell-style patterns such as `*.md`, and can recurse into
  subfolders.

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

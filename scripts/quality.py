"""Check every new/changed Python file without reformatting legacy files.

The repository-wide Ruff debt is documented separately. No lint rule or error
code is suppressed. Use --all to see and enforce the entire legacy scope.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def git(*arguments: str) -> bytes:
    return subprocess.check_output(["git", *arguments], cwd=ROOT)


def python_files(base: str, *, all_files: bool = False) -> list[str]:
    if all_files:
        tracked = git("ls-files", "-z", "--", "*.py")
    else:
        if not base or set(base) == {"0"}:
            # Initial push has no predecessor: enforce every Python file.
            tracked = git("ls-files", "-z", "--", "*.py")
        else:
            merge_base = git("merge-base", "HEAD", base).decode().strip()
            tracked = git(
                "diff", "--name-only", "-z", "--diff-filter=ACMR", merge_base, "--", "*.py"
            )
    untracked = git("ls-files", "--others", "--exclude-standard", "-z", "--", "*.py")
    return sorted(
        {
            path
            for path in (tracked + untracked).decode().split("\0")
            if path and (ROOT / path).is_file()
        }
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["lint", "format-check", "format"])
    parser.add_argument("--base", default=os.environ.get("QUALITY_BASE", "origin/main"))
    parser.add_argument(
        "--all",
        action="store_true",
        help="Enforce all Python files, including reported legacy debt",
    )
    arguments = parser.parse_args()
    files = python_files(arguments.base, all_files=arguments.all)
    print(
        f"Quality scope: {'all' if arguments.all else 'new/changed'} Python files ({len(files)})",
        flush=True,
    )
    if not files:
        print("No Python changes in this scope; legacy baseline is not asserted clean.")
        return 0
    if arguments.action == "lint":
        command = [sys.executable, "-m", "ruff", "check", *files]
    else:
        command = [sys.executable, "-m", "ruff", "format"]
        if arguments.action == "format-check":
            command.append("--check")
        command.extend(files)
    return subprocess.run(command, cwd=ROOT, check=False).returncode


if __name__ == "__main__":
    raise SystemExit(main())

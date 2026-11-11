"""Select CI work without leaving required checks pending on documentation changes."""

import fnmatch
import os
from pathlib import Path
import re
import subprocess


WINDOWS_PATHS = (
    "**/*.ps1", "*.ps1", "**/*.iss", "**/*.spec", "*.spec",
    "native/**", "packaging/windows/**", "src/windows*", "src/gui/**",
    "src/gui.rs", "build.rs", "build_fingerprints.rs", "Cargo.toml", "Cargo.lock",
)


def select_work(paths, event, ref=""):
    # A release tag or an explicit manual run must work even without a code diff.
    if event == "workflow_dispatch" or ref.startswith("refs/tags/"):
        return True, True
    if paths is None:
        return True, True  # Missing history must run checks, never silently skip them.
    code = any(not p.lower().endswith(".md") or p.startswith(".github/") for p in paths)
    windows = code and (event != "pull_request" or any(
        fnmatch.fnmatchcase(p, pattern) for p in paths for pattern in WINDOWS_PATHS
    ))
    return code, windows


def changed_paths(base, head):
    if not all(re.fullmatch(r"[0-9a-fA-F]{40,64}", sha or "") and set(sha) != {"0"}
               for sha in (base, head)):
        return None
    try:
        result = subprocess.run(
            ["git", "diff", "--no-renames", "--name-only", "-z", base, head, "--"],
            check=True, capture_output=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return [p.decode("utf-8", errors="surrogateescape") for p in result.stdout.split(b"\0") if p]


def main():
    code, full = select_work(
        changed_paths(os.environ.get("CI_BASE"), os.environ.get("CI_HEAD")),
        os.environ.get("GITHUB_EVENT_NAME", ""), os.environ.get("GITHUB_REF", ""),
    )
    values = f"code={str(code).lower()}\nfull={str(full).lower()}\n"
    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as output:
        output.write(values)
    print(values, end="")


if __name__ == "__main__":
    main()

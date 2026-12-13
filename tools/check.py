"""Run every automatic check of the definition of done (AGENTS.md) in one go.

    python tools/check.py          # tests, conventions, flake8, plus reminders from your unpushed changes
    python tools/check.py --ci     # the same without the git reminders (GitHub Actions)

Exit code 1 when a check FAILs. WARN lines are steps a script cannot judge (screenshots, tests for a
behaviour change): do them, or say in your report why they do not apply. Paste the output in your report.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
results = []   # (status, name, detail)


def run(name, cmd):
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    out = (p.stdout + p.stderr).strip()
    if p.returncode == 0:
        n = sum(1 for line in out.splitlines() if line.startswith("ok"))
        results.append(("PASS", name, f"{n} passed" if n else ""))
    else:
        bad = [line for line in out.splitlines() if line.startswith("FAIL") or ":" in line][:15]
        results.append(("FAIL", name, "\n".join(bad) or out[-1500:]))


def git(*args):
    p = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    return p.stdout.split() if p.returncode == 0 else None


def changed_files():
    """Files changed since the remote branch (unpushed commits) plus uncommitted changes."""
    base = git("merge-base", "HEAD", "@{upstream}") or git("rev-parse", "HEAD~1")
    if base is None:
        return None
    files = set(git("diff", "--name-only", base[0]) or [])
    files |= set(git("ls-files", "--others", "--exclude-standard") or [])
    return files


def reminders(files):
    code = {f for f in files if f.startswith("FlightDeck/") and f.endswith(".py")}
    if not code:
        return

    def touched(prefix):
        return any(f.startswith(prefix) for f in files)

    if "CHANGELOG.md" not in files:
        results.append(("FAIL", "changelog", "FlightDeck/ changed but CHANGELOG.md did not (DoD step 4)"))
    if "FlightDeck/exo_core.py" in files and not touched("tests/"):
        results.append(("WARN", "tests", "exo_core.py changed without a test change: add a test for new "
                        "behaviour (DoD step 1), or say why it is a pure refactor"))
    if code & {"FlightDeck/load.py", "FlightDeck/softraster.py"} and not touched("docs/screenshots/"):
        results.append(("WARN", "screenshots", "load.py/softraster.py changed without new screenshots: "
                        "regenerate them (DoD step 3) if anything visible changed; "
                        "'python tools/canvas_snapshot.py --base <last pushed commit>' shows whether it did"))
    if "FlightDeck/load.py" in files and "README.md" not in files:
        results.append(("WARN", "readme", "load.py changed without a README change: update the tile tables, "
                        "short-label legend or settings list if they are affected (DoD step 2)"))


def main():
    ci = "--ci" in sys.argv
    py = sys.executable
    run("tests", [py, "tests/test_core.py"])
    run("conventions", [py, "tests/test_conventions.py"])
    try:
        import flake8  # noqa: F401
        run("flake8", [py, "-m", "flake8"])
    except ImportError:
        if shutil.which("uvx"):
            run("flake8", ["uvx", "flake8"])
        else:
            results.append(("FAIL", "flake8", "flake8 is not installed: pip install flake8"))
    if not ci:
        files = changed_files()
        if files is None:
            results.append(("WARN", "git", "no git history found: check DoD steps 2-5 by hand"))
        else:
            reminders(files)
    for status, name, detail in results:
        print(f"{status:4}  {name}" + (f": {detail.splitlines()[0]}" if detail else ""))
        for line in detail.splitlines()[1:]:
            print(f"      {line}")
    fails = sum(1 for r in results if r[0] == "FAIL")
    print("\nall checks passed" if not fails else f"\n{fails} check(s) failed")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())

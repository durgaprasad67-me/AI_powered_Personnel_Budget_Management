"""Automated code hygiene check.

Fails on:
1. Empty .py files (except __init__.py)
2. Unused imports (ruff F401)
3. Duplicate definitions (ruff F811)
4. Dead code (vulture)
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def check_empty_python_files(backend_dir: Path) -> list[str]:
    """Find non-__init__.py files that are empty or whitespace-only."""
    empty_files = []
    repo_root = backend_dir.parent
    for p in repo_root.rglob("*.py"):
        parts = p.parts
        if any(
            x in parts
            for x in [
                ".venv",
                "venv",
                ".git",
                "__pycache__",
                ".pytest_cache",
                "node_modules",
            ]
        ):
            continue
        if p.name == "__init__.py":
            continue
        try:
            content = p.read_text(encoding="utf-8").strip()
            if not content:
                empty_files.append(str(p.relative_to(repo_root)))
        except UnicodeDecodeError:
            pass
    return empty_files


def run_ruff_check(backend_dir: Path) -> tuple[int, str]:
    """Run ruff to check for unused imports (F401) and duplicate definitions (F811)."""
    cmd = [sys.executable, "-m", "ruff", "check", "app", "--select", "F401,F811"]
    res = subprocess.run(cmd, cwd=backend_dir, capture_output=True, text=True)
    return res.returncode, res.stdout + res.stderr


def run_vulture_check(backend_dir: Path) -> tuple[int, str]:
    """Run vulture to detect dead code against whitelist."""
    whitelist = backend_dir / "vulture_whitelist.py"
    cmd = [sys.executable, "-m", "vulture", "app"]
    if whitelist.exists():
        cmd.append(str(whitelist.name))
    res = subprocess.run(cmd, cwd=backend_dir, capture_output=True, text=True)
    return res.returncode, res.stdout + res.stderr


def main() -> int:
    backend_dir = Path(__file__).resolve().parents[1]
    failed = False

    print("=" * 60)
    print("CODE HYGIENE AUDIT")
    print("=" * 60)

    # 1. Empty .py files
    print("\n1. Checking for empty .py files (excluding __init__.py)...")
    empty_files = check_empty_python_files(backend_dir)
    if empty_files:
        print(f"FAILED: Found {len(empty_files)} empty .py file(s):")
        for f in empty_files:
            print(f"  - {f}")
        failed = True
    else:
        print("PASSED: No empty .py files found.")

    # 2. Ruff F401 (unused imports) & F811 (duplicate definitions)
    print("\n2. Checking for unused imports (F401) & duplicate definitions (F811)...")
    code, output = run_ruff_check(backend_dir)
    if code != 0:
        print(f"FAILED: Ruff detected violations:\n{output.strip()}")
        failed = True
    else:
        print("PASSED: Zero unused imports or duplicate definitions in backend/app.")

    # 3. Vulture dead code
    print("\n3. Checking for dead code with vulture...")
    code, output = run_vulture_check(backend_dir)
    if code != 0:
        print(f"FAILED: Vulture detected dead code:\n{output.strip()}")
        failed = True
    else:
        print("PASSED: Zero unexpected dead code detected.")

    print("\n" + "=" * 60)
    if failed:
        print("CODE HYGIENE CHECK FAILED!")
        print("=" * 60)
        return 1

    print("ALL CODE HYGIENE CHECKS PASSED!")
    print("=" * 60)
    return 0


if __name__ == "__main__":
    sys.exit(main())

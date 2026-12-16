#!/usr/bin/env python3
"""One-shot verification runner for the thor-llm project.

Runs:
  1. Python unittest discovery (backend/tests)
  2. Node frontend runtime tests (backend/tests/frontend_runtime.test.mjs)
  3. Frontend typecheck + build in frontend/ (pnpm)
  4. python -m py_compile for every backend Python file
  5. bash -n for deploy/engine/persist/script shell files

Works from the repository root or from backend/, on Windows Git Bash and
Linux CI. Exits non-zero when any stage fails.

Options:
  --fast                  Skip frontend typecheck/build (same as --skip-frontend-build)
  --skip-frontend-build   Skip frontend typecheck/build (for offline/fast verification)
  --skip-node             Skip Node runtime tests even when node is available
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BACKEND = ROOT / "backend"
TESTS = BACKEND / "tests"
FRONTEND = ROOT / "frontend"


@dataclass
class Result:
    name: str
    status: str  # pass | fail | skip
    duration: float = 0.0
    detail: str = ""
    output: str = ""
    notes: list[str] = field(default_factory=list)


def _display(cmd: list[str]) -> str:
    return " ".join(str(part) for part in cmd)


def _platform_command(path: str, args: list[str]) -> list[str]:
    """Wrap .cmd/.bat shims on Windows so pnpm works without a shell string."""
    if os.name == "nt" and path.lower().endswith((".cmd", ".bat")):
        comspec = os.environ.get("ComSpec", "cmd.exe")
        return [comspec, "/d", "/c", path, *args]
    return [path, *args]


def _run_stage(
    name: str,
    cmd: list[str],
    *,
    cwd: Path = ROOT,
    env: dict[str, str] | None = None,
    timeout: int | None = 900,
    capture: bool = False,
) -> Result:
    print("\n=== %s ===" % name, flush=True)
    print("$ %s" % _display(cmd), flush=True)
    started = time.monotonic()
    try:
        completed = subprocess.run(
            cmd,
            cwd=str(cwd),
            env=env,
            timeout=timeout,
            capture_output=capture,
            text=True,
        )
    except FileNotFoundError:
        elapsed = time.monotonic() - started
        detail = "executable not found: %s" % cmd[0]
        print("FAIL: %s" % detail, flush=True)
        return Result(name, "fail", elapsed, detail=detail)
    except subprocess.TimeoutExpired:
        elapsed = time.monotonic() - started
        detail = "timed out after %ss" % timeout
        print("FAIL: %s" % detail, flush=True)
        return Result(name, "fail", elapsed, detail=detail)
    elapsed = time.monotonic() - started
    output = ""
    if capture:
        output = (completed.stdout or "") + (completed.stderr or "")
        if completed.returncode != 0 and output.strip():
            print(output.rstrip(), flush=True)
    passed = completed.returncode == 0
    print(
        "%s (exit %s, %.2fs)" % ("PASS" if passed else "FAIL", completed.returncode, elapsed),
        flush=True,
    )
    result = Result(name, "pass" if passed else "fail", elapsed, output=output)
    if not passed:
        result.detail = "exit code %s" % completed.returncode
    return result


def _skip(name: str, detail: str) -> Result:
    print("\n=== %s ===" % name, flush=True)
    print("SKIP: %s" % detail, flush=True)
    return Result(name, "skip", 0.0, detail=detail)


def _python_tests() -> Result:
    return _run_stage(
        "Python backend tests",
        [sys.executable, "-m", "unittest", "discover", "-s", "backend/tests", "-v"],
        cwd=ROOT,
    )


def _node_tests(args: argparse.Namespace) -> Result:
    if args.skip_node:
        return _skip("Node frontend runtime tests", "--skip-node requested")
    node = shutil.which("node")
    if node is None:
        return Result(
            "Node frontend runtime tests",
            "fail",
            0.0,
            detail="node executable not found; install Node.js or pass --skip-node",
        )
    cmd = _platform_command(
        node, ["--test", "backend/tests/frontend_runtime.test.mjs"]
    )
    return _run_stage("Node frontend runtime tests", cmd, cwd=ROOT)


def _frontend_checks(args: argparse.Namespace) -> list[Result]:
    if args.fast or args.skip_frontend_build:
        flag = "--fast" if args.fast else "--skip-frontend-build"
        return [_skip("Frontend typecheck + build", "%s requested" % flag)]
    results: list[Result] = []
    pnpm = shutil.which("pnpm") or shutil.which("pnpm.cmd")
    if pnpm is None:
        return [
            Result(
                "Frontend typecheck + build",
                "fail",
                0.0,
                detail="pnpm executable not found; install pnpm or pass --skip-frontend-build",
            )
        ]
    for label, script in (
        ("Frontend typecheck (pnpm run typecheck)", "typecheck"),
        ("Frontend build (pnpm run build)", "build"),
    ):
        cmd = _platform_command(pnpm, ["run", script])
        results.append(_run_stage(label, cmd, cwd=FRONTEND))
    return results


def _py_compile() -> Result:
    files = sorted(
        path
        for path in BACKEND.rglob("*.py")
        if "__pycache__" not in path.parts and path.is_file()
    )
    if not files:
        return Result("py_compile backend Python files", "fail", 0.0, detail="no Python files found")
    relative = [path.relative_to(ROOT).as_posix() for path in files]
    with tempfile.TemporaryDirectory(prefix="thor-pycache-") as cache_dir:
        env = os.environ.copy()
        env["PYTHONPYCACHEPREFIX"] = cache_dir
        result = _run_stage(
            "py_compile backend Python files (%d files)" % len(files),
            [sys.executable, "-m", "py_compile", *relative],
            cwd=ROOT,
            env=env,
            capture=True,
        )
    return result


def _shell_checks() -> Result:
    bash = shutil.which("bash")
    if bash is None:
        return Result(
            "bash -n deploy/engine/persist scripts",
            "fail",
            0.0,
            detail="bash executable not found; Git Bash or bash is required",
        )
    roots = [
        BACKEND / "deploy",
        BACKEND / "engine",
        BACKEND / "persist",
        BACKEND / "scripts",
    ]
    scripts = sorted(
        path
        for root in roots
        if root.is_dir()
        for path in root.rglob("*.sh")
        if path.is_file()
    )
    started = time.monotonic()
    print("\n=== bash -n deploy/engine/persist scripts ===", flush=True)
    failures: list[str] = []
    for script in scripts:
        rel = script.relative_to(ROOT).as_posix()
        print("$ bash -n %s" % rel, flush=True)
        try:
            completed = subprocess.run(
                [bash, "-n", rel],
                cwd=str(ROOT),
                capture_output=True,
                text=True,
                timeout=60,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            failures.append("%s: %s" % (rel, exc))
            continue
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip()
            print(detail, flush=True)
            failures.append("%s: %s" % (rel, detail or "exit %s" % completed.returncode))
    elapsed = time.monotonic() - started
    name = "bash -n deploy/engine/persist scripts (%d scripts)" % len(scripts)
    if not scripts:
        print("FAIL: no shell scripts found", flush=True)
        return Result(name, "fail", elapsed, detail="no shell scripts found")
    if failures:
        print("FAIL: %d shell script(s) failed syntax check" % len(failures), flush=True)
        return Result(name, "fail", elapsed, detail="; ".join(failures))
    print("PASS (%d scripts, %.2fs)" % (len(scripts), elapsed), flush=True)
    return Result(name, "pass", elapsed)


def _print_summary(results: list[Result]) -> int:
    passed = sum(1 for item in results if item.status == "pass")
    failed = sum(1 for item in results if item.status == "fail")
    skipped = sum(1 for item in results if item.status == "skip")
    print("\n================ SUMMARY ================", flush=True)
    for item in results:
        label = item.status.upper()
        suffix = " (%.2fs)" % item.duration if item.duration else ""
        print("[%s] %s%s" % (label, item.name, suffix), flush=True)
        if item.detail:
            print("       %s" % item.detail, flush=True)
    print(
        "\n%d passed, %d failed, %d skipped" % (passed, failed, skipped),
        flush=True,
    )
    if failed:
        print("RESULT: FAILED", flush=True)
    else:
        print("RESULT: OK", flush=True)
    return 1 if failed else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run all thor-llm verification checks.")
    parser.add_argument(
        "--fast",
        action="store_true",
        help="skip frontend typecheck and build (same as --skip-frontend-build)",
    )
    parser.add_argument(
        "--skip-frontend-build",
        action="store_true",
        help="skip frontend typecheck and build",
    )
    parser.add_argument(
        "--skip-node",
        action="store_true",
        help="skip Node frontend runtime tests",
    )
    args = parser.parse_args(argv)

    if not BACKEND.is_dir() or not FRONTEND.is_dir():
        print("Could not locate repository root from %s" % Path(__file__).resolve(), file=sys.stderr)
        return 2

    results: list[Result] = []
    # Build first so Python/Node contract tests see the freshly compiled UI.
    results.extend(_frontend_checks(args))
    results.append(_node_tests(args))
    results.append(_python_tests())
    results.append(_py_compile())
    results.append(_shell_checks())
    return _print_summary(results)


if __name__ == "__main__":
    raise SystemExit(main())

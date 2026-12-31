"""Parsers converting real stdout/stderr from test tools into structured failures.

Strictly enforces truthfulness: status is NEVER 'passed' unless the tool
actually executed and returned exit_code == 0.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")

# Python / pytest
_PYTEST_FAILED_LINE = re.compile(r"^(FAILED|ERROR)\s+([^\s]+?)(?:\s+-\s+(.*))?$", re.MULTILINE)
_PYTEST_SHORT_LOC = re.compile(r"^([A-Za-z0-9_./\\:\-]+\.py):(\d+):\s*(.+)$", re.MULTILINE)
_PY_TRACEBACK_FILE = re.compile(r'File\s+"([^"]+\.py)",\s+line\s+(\d+)(?:,\s+in\s+(\S+))?')
_PYTEST_COUNTS = {
    "passed": re.compile(r"(\d+)\s+passed"),
    "failed": re.compile(r"(\d+)\s+failed"),
    "error": re.compile(r"(\d+)\s+errors?"),
    "skipped": re.compile(r"(\d+)\s+skipped"),
}

# Python / unittest
_UNITTEST_FAIL = re.compile(r"^(FAIL|ERROR):\s+(\S+)\s+\(([^)]+)\)", re.MULTILINE)
_UNITTEST_RAN = re.compile(r"Ran\s+(\d+)\s+tests?\s+in\s+[\d.]+s")

# TypeScript tsc
_TSC_PAREN = re.compile(r"^([^\r\n(]+?)\((\d+),(\d+)\):\s*(error|warning)\s+(TS\d+):\s*(.+)$", re.MULTILINE)
_TSC_COLON = re.compile(r"^([^\r\n:]+?):(\d+):(\d+)\s*-\s*(error|warning)\s+(TS\d+):\s*(.+)$", re.MULTILINE)

# JS / Jest / Vitest / Mocha / Node
_JS_FAIL_BULLET = re.compile(r"^\s*[●×✕]\s+(.+)$", re.MULTILINE)
_JS_AT_LOC = re.compile(r"\(([^()\r\n]+\.(?:[mc]?[jt]sx?)):(\d+):(\d+)\)")
_JS_BARE_LOC = re.compile(r"at\s+([^\s()\r\n]+\.(?:[mc]?[jt]sx?)):(\d+):(\d+)")
_JS_TESTS_LINE = re.compile(r"Tests:\s*(.+)", re.IGNORECASE)
_JS_PASSED = re.compile(r"(\d+)\s+passed", re.IGNORECASE)
_JS_FAILED = re.compile(r"(\d+)\s+failed", re.IGNORECASE)
_JS_SKIPPED = re.compile(r"(\d+)\s+skipped", re.IGNORECASE)

# PHP / PHPUnit
_PHP_PARSE_ERR = re.compile(
    r"(?:PHP\s+)?(Parse error|Fatal error|Warning|Notice):\s*(.+?)\s+in\s+(.+?)\s+on\s+line\s+(\d+)",
    re.IGNORECASE,
)
_PHPUNIT_FAIL_HEAD = re.compile(r"^\d+\)\s+(\S+)", re.MULTILINE)
_PHPUNIT_LOC = re.compile(r"([^\s:]+\.php):(\d+)")
_PHPUNIT_SUMMARY = re.compile(r"Tests:\s*(\d+).*?(?:Failures:\s*(\d+))?.*?(?:Errors:\s*(\d+))?", re.IGNORECASE)

# MySQL CLI
_MYSQL_ERR = re.compile(r"ERROR\s+(\d+)\s+\([^)]+\)(?:\s+at\s+line\s+(\d+))?:\s*(.+)", re.IGNORECASE)


def _strip_ansi(text: str) -> str:
    return _ANSI_RE.sub("", text or "")


def _normalize_rel(raw_path: str, workspace_root: Path | None, cwd_rel: str) -> str:
    cleaned = raw_path.strip().replace("\\", "/")
    if cleaned.startswith("./"):
        cleaned = cleaned[2:]
    if workspace_root is not None:
        p = Path(raw_path.strip())
        if p.is_absolute():
            try:
                return p.resolve().relative_to(workspace_root.resolve()).as_posix()
            except Exception:
                return cleaned
    if cwd_rel and not cleaned.startswith(f"{cwd_rel}/"):
        # Join relative to workspace root if cwd is a subfolder (e.g. backend/ or frontend/)
        if workspace_root is not None and (workspace_root / cwd_rel / cleaned).exists():
            return f"{cwd_rel}/{cleaned}".replace("//", "/")
    return cleaned


def _dedupe_failures(failures: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[tuple[str, str, int | None, str]] = set()
    out: list[dict[str, Any]] = []
    for f in failures:
        key = (
            str(f.get("test_name") or ""),
            str(f.get("file") or ""),
            f.get("line"),
            str(f.get("message") or "")[:120],
        )
        if key in seen:
            continue
        seen.add(key)
        out.append(f)
    return out


def _parse_pytest(
    stdout: str, stderr: str, exit_code: int | None, workspace_root: Path | None, cwd_rel: str
) -> dict[str, Any]:
    combined = f"{stdout}\n{stderr}"
    counts = {k: int(m.group(1)) if (m := rx.search(combined)) else 0 for k, rx in _PYTEST_COUNTS.items()}
    failures: list[dict[str, Any]] = []

    for match in _PYTEST_FAILED_LINE.finditer(stdout):
        kind, nodeid, msg = match.group(1), match.group(2), (match.group(3) or "").strip()
        file_part = nodeid.split("::", 1)[0]
        rel = _normalize_rel(file_part, workspace_root, cwd_rel)
        failures.append(
            {
                "test_name": nodeid,
                "file": rel,
                "line": None,
                "column": None,
                "error_type": "CollectionError" if kind == "ERROR" else "AssertionError",
                "message": msg or f"{kind} {nodeid}",
                "snippet": "",
            }
        )

    # Enrich line numbers from pytest short locations or tracebacks.
    tb_locs: list[tuple[str, int]] = []
    for m in _PYTEST_SHORT_LOC.finditer(combined):
        tb_locs.append((_normalize_rel(m.group(1), workspace_root, cwd_rel), int(m.group(2))))
        if not failures:
            failures.append(
                {
                    "test_name": f"{Path(m.group(1)).name}:{m.group(2)}",
                    "file": _normalize_rel(m.group(1), workspace_root, cwd_rel),
                    "line": int(m.group(2)),
                    "column": None,
                    "error_type": "TestFailure",
                    "message": m.group(3).strip(),
                    "snippet": "",
                }
            )
    for m in _PY_TRACEBACK_FILE.finditer(combined):
        rel = _normalize_rel(m.group(1), workspace_root, cwd_rel)
        if "site-packages" not in rel and ".venv" not in rel:
            tb_locs.append((rel, int(m.group(2))))

    # Attach matching line numbers onto FAILED entries when missing.
    for fail in failures:
        if fail["line"] is None:
            for loc_file, loc_line in reversed(tb_locs):
                if loc_file == fail["file"] or loc_file.endswith(fail["file"]):
                    fail["line"] = loc_line
                    break

    # If traceback mentions a non-test source file, record snippet context via message/file fallback.
    if exit_code not in (0, None) and not failures:
        first_err = next((ln.strip() for ln in combined.splitlines() if ln.strip().startswith("E ")), "")
        loc_file, loc_line = tb_locs[-1] if tb_locs else ("", None)
        failures.append(
            {
                "test_name": "pytest",
                "file": loc_file or None,
                "line": loc_line,
                "column": None,
                "error_type": "PytestError",
                "message": first_err or (stderr.strip().splitlines()[-1] if stderr.strip() else f"pytest exited with code {exit_code}."),
                "snippet": "",
            }
        )

    failures = _dedupe_failures(failures)
    if exit_code == 0:
        status = "passed"
        summary = f"pytest passed: {counts['passed']} passed" + (f", {counts['skipped']} skipped" if counts["skipped"] else "")
    else:
        status = "error" if exit_code in (2, 3, 4, 5) and counts["failed"] == 0 else "failed"
        summary = f"pytest {status}: {counts['failed']} failed, {counts['error']} error(s), {counts['passed']} passed (exit {exit_code})"

    return {
        "status": status,
        "passed_count": counts["passed"],
        "failed_count": counts["failed"],
        "skipped_count": counts["skipped"],
        "error_count": counts["error"],
        "failures": failures,
        "summary": summary,
    }


def _parse_unittest(
    stdout: str, stderr: str, exit_code: int | None, workspace_root: Path | None, cwd_rel: str
) -> dict[str, Any]:
    combined = f"{stdout}\n{stderr}"
    ran_m = _UNITTEST_RAN.search(combined)
    total_ran = int(ran_m.group(1)) if ran_m else 0
    failures: list[dict[str, Any]] = []
    fail_count = 0
    err_count = 0

    for m in _UNITTEST_FAIL.finditer(combined):
        kind, method, cls = m.group(1), m.group(2), m.group(3)
        if kind == "FAIL":
            fail_count += 1
        else:
            err_count += 1
        failures.append(
            {
                "test_name": f"{cls}.{method}",
                "file": None,
                "line": None,
                "column": None,
                "error_type": "AssertionError" if kind == "FAIL" else "Error",
                "message": f"{kind}: {method} ({cls})",
                "snippet": "",
            }
        )

    tb_hits = [
        (_normalize_rel(m.group(1), workspace_root, cwd_rel), int(m.group(2)))
        for m in _PY_TRACEBACK_FILE.finditer(combined)
        if ".venv" not in m.group(1) and "site-packages" not in m.group(1)
    ]
    for i, fail in enumerate(failures):
        if i < len(tb_hits):
            fail["file"], fail["line"] = tb_hits[i]

    passed = max(0, total_ran - fail_count - err_count)
    if exit_code == 0:
        return {
            "status": "passed",
            "passed_count": passed,
            "failed_count": 0,
            "skipped_count": 0,
            "error_count": 0,
            "failures": [],
            "summary": f"unittest passed: {total_ran} test(s) ran.",
        }
    return {
        "status": "failed" if fail_count else "error",
        "passed_count": passed,
        "failed_count": fail_count,
        "skipped_count": 0,
        "error_count": err_count,
        "failures": failures or [{"test_name": "unittest", "file": None, "line": None, "column": None, "error_type": "UnittestError", "message": f"unittest exited with code {exit_code}.", "snippet": ""}],
        "summary": f"unittest failed: {fail_count} failed, {err_count} error(s), {passed} passed (exit {exit_code}).",
    }


def _parse_typescript(
    stdout: str, stderr: str, exit_code: int | None, workspace_root: Path | None, cwd_rel: str
) -> dict[str, Any]:
    combined = f"{stdout}\n{stderr}"
    failures: list[dict[str, Any]] = []
    for rx in (_TSC_PAREN, _TSC_COLON):
        for m in rx.finditer(combined):
            rel = _normalize_rel(m.group(1), workspace_root, cwd_rel)
            failures.append(
                {
                    "test_name": f"{m.group(5)} {rel}:{m.group(2)}",
                    "file": rel,
                    "line": int(m.group(2)),
                    "column": int(m.group(3)),
                    "error_type": m.group(5),
                    "message": m.group(6).strip(),
                    "snippet": "",
                }
            )
    failures = _dedupe_failures(failures)
    if exit_code == 0:
        return {
            "status": "passed",
            "passed_count": 1,
            "failed_count": 0,
            "skipped_count": 0,
            "error_count": 0,
            "failures": [],
            "summary": "TypeScript check passed with 0 errors.",
        }
    return {
        "status": "failed",
        "passed_count": 0,
        "failed_count": len(failures) or 1,
        "skipped_count": 0,
        "error_count": len(failures) or 1,
        "failures": failures
        or [
            {
                "test_name": "tsc",
                "file": None,
                "line": None,
                "column": None,
                "error_type": "TypeScriptError",
                "message": (combined.strip().splitlines()[-1] if combined.strip() else f"tsc exited with code {exit_code}."),
                "snippet": "",
            }
        ],
        "summary": f"TypeScript check failed: {len(failures) or 1} error(s) (exit {exit_code}).",
    }


def _parse_js_npm(
    stdout: str, stderr: str, exit_code: int | None, workspace_root: Path | None, cwd_rel: str
) -> dict[str, Any]:
    combined = f"{stdout}\n{stderr}"
    passed = failed = skipped = 0
    for line_m in _JS_TESTS_LINE.finditer(combined):
        seg = line_m.group(1)
        if m := _JS_PASSED.search(seg):
            passed = int(m.group(1))
        if m := _JS_FAILED.search(seg):
            failed = int(m.group(1))
        if m := _JS_SKIPPED.search(seg):
            skipped = int(m.group(1))
    if passed == 0 and failed == 0:
        if m := _JS_PASSED.search(combined):
            passed = int(m.group(1))
        if m := _JS_FAILED.search(combined):
            failed = int(m.group(1))
        if m := _JS_SKIPPED.search(combined):
            skipped = int(m.group(1))

    failures: list[dict[str, Any]] = []
    locs = []
    for rx in (_JS_AT_LOC, _JS_BARE_LOC):
        for m in rx.finditer(combined):
            rel = _normalize_rel(m.group(1), workspace_root, cwd_rel)
            if "node_modules" not in rel:
                locs.append((rel, int(m.group(2)), int(m.group(3))))

    for i, m in enumerate(_JS_FAIL_BULLET.finditer(combined)):
        loc = locs[i] if i < len(locs) else (locs[0] if locs else (None, None, None))
        failures.append(
            {
                "test_name": m.group(1).strip(),
                "file": loc[0],
                "line": loc[1],
                "column": loc[2],
                "error_type": "TestFailure",
                "message": m.group(1).strip(),
                "snippet": "",
            }
        )

    if exit_code not in (0, None) and not failures:
        loc = locs[0] if locs else (None, None, None)
        tail = [ln.strip() for ln in combined.splitlines() if ln.strip()][-3:]
        failures.append(
            {
                "test_name": "npm test",
                "file": loc[0],
                "line": loc[1],
                "column": loc[2],
                "error_type": "TestFailure",
                "message": " | ".join(tail) if tail else f"npm test exited with code {exit_code}.",
                "snippet": "",
            }
        )

    failures = _dedupe_failures(failures)
    if exit_code == 0:
        return {
            "status": "passed",
            "passed_count": passed,
            "failed_count": 0,
            "skipped_count": skipped,
            "error_count": 0,
            "failures": [],
            "summary": f"npm test passed ({passed} passed" + (f", {skipped} skipped" if skipped else "") + ").",
        }
    return {
        "status": "failed",
        "passed_count": passed,
        "failed_count": failed or len(failures) or 1,
        "skipped_count": skipped,
        "error_count": len(failures),
        "failures": failures,
        "summary": f"npm test failed: {failed or len(failures) or 1} failed, {passed} passed (exit {exit_code}).",
    }


def _parse_php(
    stdout: str, stderr: str, exit_code: int | None, workspace_root: Path | None, cwd_rel: str
) -> dict[str, Any]:
    combined = f"{stdout}\n{stderr}"
    failures: list[dict[str, Any]] = []

    for m in _PHP_PARSE_ERR.finditer(combined):
        rel = _normalize_rel(m.group(3), workspace_root, cwd_rel)
        failures.append(
            {
                "test_name": f"{Path(rel).name}:{m.group(4)}",
                "file": rel,
                "line": int(m.group(4)),
                "column": None,
                "error_type": m.group(1).strip().title().replace(" ", ""),
                "message": m.group(2).strip(),
                "snippet": "",
            }
        )

    locs = [(_normalize_rel(m.group(1), workspace_root, cwd_rel), int(m.group(2))) for m in _PHPUNIT_LOC.finditer(combined)]
    for i, m in enumerate(_PHPUNIT_FAIL_HEAD.finditer(combined)):
        loc = locs[i] if i < len(locs) else (None, None)
        failures.append(
            {
                "test_name": m.group(1).strip(),
                "file": loc[0],
                "line": loc[1],
                "column": None,
                "error_type": "PHPUnitFailure",
                "message": f"Failed test {m.group(1).strip()}",
                "snippet": "",
            }
        )

    passed = failed = errs = 0
    if sum_m := _PHPUNIT_SUMMARY.search(combined):
        total = int(sum_m.group(1))
        failed = int(sum_m.group(2) or 0)
        errs = int(sum_m.group(3) or 0)
        passed = max(0, total - failed - errs)
    elif "No syntax errors detected" in combined:
        passed = combined.count("No syntax errors detected")

    if exit_code not in (0, None) and not failures:
        tail = next((ln.strip() for ln in reversed(combined.splitlines()) if ln.strip()), f"PHP exited with code {exit_code}.")
        failures.append(
            {
                "test_name": "php",
                "file": locs[0][0] if locs else None,
                "line": locs[0][1] if locs else None,
                "column": None,
                "error_type": "PHPError",
                "message": tail,
                "snippet": "",
            }
        )

    failures = _dedupe_failures(failures)
    if exit_code == 0:
        return {
            "status": "passed",
            "passed_count": passed,
            "failed_count": 0,
            "skipped_count": 0,
            "error_count": 0,
            "failures": [],
            "summary": f"PHP check passed ({passed} OK).",
        }
    return {
        "status": "failed",
        "passed_count": passed,
        "failed_count": failed or len(failures) or 1,
        "skipped_count": 0,
        "error_count": errs or len(failures),
        "failures": failures,
        "summary": f"PHP check failed: {failed or len(failures) or 1} issue(s) (exit {exit_code}).",
    }


def _parse_mysql_cli(stdout: str, stderr: str, exit_code: int | None) -> dict[str, Any]:
    combined = f"{stdout}\n{stderr}"
    failures: list[dict[str, Any]] = []
    for m in _MYSQL_ERR.finditer(combined):
        failures.append(
            {
                "test_name": f"SQL ERROR {m.group(1)}",
                "file": None,
                "line": int(m.group(2)) if m.group(2) else None,
                "column": None,
                "error_type": f"MySQLError{m.group(1)}",
                "message": m.group(3).strip(),
                "snippet": "",
            }
        )
    if exit_code == 0:
        return {
            "status": "passed",
            "passed_count": 1,
            "failed_count": 0,
            "skipped_count": 0,
            "error_count": 0,
            "failures": [],
            "summary": "SQL execution succeeded (exit 0).",
        }
    return {
        "status": "failed",
        "passed_count": 0,
        "failed_count": len(failures) or 1,
        "skipped_count": 0,
        "error_count": len(failures) or 1,
        "failures": failures or [{"test_name": "mysql", "file": None, "line": None, "column": None, "error_type": "MySQLError", "message": combined.strip()[-240:] or f"mysql exited with code {exit_code}.", "snippet": ""}],
        "summary": f"SQL failed with {len(failures) or 1} error(s) (exit {exit_code}).",
    }


def parse_test_output(
    framework: str,
    stdout: str,
    stderr: str,
    exit_code: int | None,
    *,
    workspace_root: Path | None = None,
    cwd_rel: str = "",
) -> dict[str, Any]:
    """Parse stdout/stderr for any supported testing environment."""
    out = _strip_ansi(stdout)
    err = _strip_ansi(stderr)
    fw = framework.lower().strip()

    if fw == "pytest":
        return _parse_pytest(out, err, exit_code, workspace_root, cwd_rel)
    if fw == "unittest":
        return _parse_unittest(out, err, exit_code, workspace_root, cwd_rel)
    if fw == "typescript":
        return _parse_typescript(out, err, exit_code, workspace_root, cwd_rel)
    if fw in {"npm", "javascript", "vitest", "jest", "mocha"}:
        return _parse_js_npm(out, err, exit_code, workspace_root, cwd_rel)
    if fw in {"php", "phpunit"}:
        return _parse_php(out, err, exit_code, workspace_root, cwd_rel)
    if fw in {"sql", "mysql"}:
        return _parse_mysql_cli(out, err, exit_code)

    ok = exit_code == 0
    return {
        "status": "passed" if ok else "failed",
        "passed_count": 1 if ok else 0,
        "failed_count": 0 if ok else 1,
        "skipped_count": 0,
        "error_count": 0 if ok else 1,
        "failures": [] if ok else [{"test_name": fw, "file": None, "line": None, "column": None, "error_type": "TestError", "message": err.strip() or f"Exited with code {exit_code}.", "snippet": ""}],
        "summary": f"{fw} {'passed' if ok else 'failed'} (exit {exit_code}).",
    }

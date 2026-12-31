"""Real multi-environment test runner with source-file location and history."""

from __future__ import annotations

import asyncio
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.db.database import Database
from app.tools.filesystem.security import is_ignored_dir, resolve_workspace_path
from app.tools.testing.detector import detect_test_frameworks
from app.tools.testing.parser import parse_test_output
from app.tools.testing.sql_validator import validate_mysql_sql_files

RUNS_SETTING_KEY = "testing.runs"
MAX_STORED_RUNS = 30
MAX_OUTPUT_CHARS = 24_000
_IMPORT_NAME_RE = re.compile(r"(?:from\s+([A-Za-z0-9_.]+)\s+import|import\s+([A-Za-z0-9_.]+))")
_PHP_ERR_RE = re.compile(r"(?:Parse error|Fatal error|Errors parsing)", re.IGNORECASE)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clip(text: str, limit: int = MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}\n... [output truncated, {len(text) - limit} more chars]"


def _discover_php_files(root: Path, target_path: Path | None) -> list[Path]:
    if target_path is not None:
        if target_path.is_file():
            return [target_path] if target_path.suffix.lower() == ".php" else []
        search_root = target_path
    else:
        search_root = root
    found: list[Path] = []
    for p in sorted(search_root.rglob("*.php")):
        if any(is_ignored_dir(part) or part == "vendor" for part in p.relative_to(root).parts):
            continue
        if p.is_file():
            found.append(p)
        if len(found) >= 100:
            break
    return found


def locate_relevant_source_files(
    workspace_root: Path,
    failures: list[dict[str, Any]],
    project_indexer: Any | None = None,
) -> list[str]:
    """Locate test files and likely source files responsible for test failures."""
    root = workspace_root.resolve()
    located: list[str] = []

    def add(rel: str | None) -> None:
        if not rel:
            return
        norm = rel.replace("\\", "/").lstrip("./")
        candidate = (root / norm).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            return
        if candidate.is_file() and norm not in located:
            located.append(norm)

    for fail in failures:
        fpath = fail.get("file")
        if fpath:
            add(str(fpath))
            # If this is a test file (e.g. tests/test_calc.py), try locating its implementation file!
            p = Path(str(fpath))
            stem = p.stem
            if stem.startswith("test_"):
                candidate_stem = stem[5:]
            elif stem.endswith("_test"):
                candidate_stem = stem[:-5]
            elif stem.endswith(".test") or stem.endswith(".spec"):
                candidate_stem = stem.rsplit(".", 1)[0]
            else:
                candidate_stem = ""

            if candidate_stem:
                for ext in (".py", ".ts", ".tsx", ".js", ".jsx", ".php"):
                    for cand in root.rglob(f"{candidate_stem}{ext}"):
                        if any(is_ignored_dir(part) for part in cand.relative_to(root).parts):
                            continue
                        if cand.is_file():
                            add(cand.relative_to(root).as_posix())
                            break

            # Also inspect simple imports inside failing Python test files.
            abs_p = (root / str(fpath)).resolve()
            if abs_p.is_file() and abs_p.suffix == ".py":
                try:
                    head = abs_p.read_text(encoding="utf-8", errors="replace")[:4000]
                    for m in _IMPORT_NAME_RE.finditer(head):
                        mod = (m.group(1) or m.group(2) or "").strip()
                        if not mod:
                            continue
                        rel_mod = mod.replace(".", "/") + ".py"
                        for prefix in ("", "src/", "app/", "backend/", "backend/app/"):
                            if (root / f"{prefix}{rel_mod}").is_file():
                                add(f"{prefix}{rel_mod}")
                except OSError:
                    pass

        # Use ProjectIndexer symbol lookup if available for test name tokens.
        if project_indexer is not None:
            raw_name = str(fail.get("test_name") or "")
            token = raw_name.split("::")[-1].replace("test_", "").split("(")[0].strip()
            if len(token) >= 3:
                try:
                    res = project_indexer.search(root, token, limit=5)
                    for item in res.get("symbols") or []:
                        add(item.get("path"))
                except Exception:
                    pass

    return located[:12]


class TestingService:
    """Executes real test commands inside the active workspace and records results."""

    def __init__(self, database: Database, project_indexer: Any | None = None) -> None:
        self._db = database
        self._indexer = project_indexer

    def detect(self, workspace_root: Path) -> dict[str, Any]:
        return detect_test_frameworks(workspace_root)

    def _load_runs(self) -> list[dict[str, Any]]:
        raw = self._db.get_setting(RUNS_SETTING_KEY, default=[])
        return raw if isinstance(raw, list) else []

    def _save_run(self, record: dict[str, Any]) -> None:
        runs = [r for r in self._load_runs() if r.get("run_id") != record["run_id"]]
        runs.insert(0, record)
        self._db.set_setting(RUNS_SETTING_KEY, runs[:MAX_STORED_RUNS])

    def list_runs(self, workspace_root: Path | None = None, limit: int = 20) -> list[dict[str, Any]]:
        runs = self._load_runs()
        if workspace_root is not None:
            norm_root = str(workspace_root.resolve())
            runs = [r for r in runs if r.get("workspace_root") == norm_root]
        return runs[: max(1, min(MAX_STORED_RUNS, limit))]

    def get_run(self, run_id: str) -> dict[str, Any]:
        for run in self._load_runs():
            if run.get("run_id") == run_id:
                return run
        raise KeyError(f"Test run '{run_id}' not found.")

    def clear_runs(self, workspace_root: Path | None = None) -> int:
        runs = self._load_runs()
        if workspace_root is None:
            self._db.set_setting(RUNS_SETTING_KEY, [])
            return len(runs)
        norm_root = str(workspace_root.resolve())
        kept = [r for r in runs if r.get("workspace_root") != norm_root]
        self._db.set_setting(RUNS_SETTING_KEY, kept)
        return len(runs) - len(kept)

    async def _exec_subprocess(
        self,
        argv: list[str],
        cwd: Path,
        timeout_seconds: float,
    ) -> tuple[int | None, str, str, bool]:
        """Run argv without a shell and return (exit_code, stdout, stderr, timed_out)."""
        proc = await asyncio.create_subprocess_exec(
            *argv,
            cwd=str(cwd),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env={**os.environ, "PYTHONUNBUFFERED": "1", "NO_COLOR": "1", "FORCE_COLOR": "0"},
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_seconds)
            return (
                proc.returncode,
                stdout_b.decode("utf-8", errors="replace"),
                stderr_b.decode("utf-8", errors="replace"),
                False,
            )
        except asyncio.TimeoutError:
            proc.kill()
            await proc.communicate()
            return None, "", f"Test execution timed out after {timeout_seconds:g}s.", True

    async def run_tests(
        self,
        workspace_root: Path,
        *,
        framework: str = "auto",
        target: str = "",
        cwd: str = "",
        timeout_seconds: float = 120.0,
        previous_run_id: str | None = None,
    ) -> dict[str, Any]:
        root = workspace_root.resolve()
        started = time.perf_counter()
        run_id = f"test-{uuid.uuid4().hex[:8]}"
        req_fw = (framework or "auto").strip().lower()
        clean_target = (target or "").strip()
        clean_cwd = (cwd or "").strip()
        timeout = max(5.0, min(300.0, float(timeout_seconds or 120.0)))

        safe_target_abs: Path | None = None
        safe_target_rel = ""
        if clean_target:
            safe_target_abs, safe_target_rel = resolve_workspace_path(root, clean_target)

        detection = detect_test_frameworks(root)
        frameworks = detection["frameworks"]

        # Resolve framework entry
        selected: dict[str, Any] | None = None
        if req_fw == "auto":
            if clean_target.lower().endswith(".sql"):
                selected = next((f for f in frameworks if f["id"] == "sql"), None)
            elif clean_target.lower().endswith(".php"):
                selected = next((f for f in frameworks if f["id"] in {"phpunit", "php"} and f["available"]), None)
            elif clean_target.lower().endswith((".ts", ".tsx")):
                selected = next((f for f in frameworks if f["id"] == "typescript" and f["available"]), None)
            if selected is None:
                selected = next((f for f in frameworks if f.get("is_default")), None) or next(
                    (f for f in frameworks if f.get("available")), None
                )
        else:
            if clean_cwd:
                _, norm_cwd = resolve_workspace_path(root, clean_cwd)
                selected = next((f for f in frameworks if f["id"] == req_fw and f["cwd"] == norm_cwd), None)
            if selected is None:
                selected = next((f for f in frameworks if f["id"] == req_fw and f.get("available")), None) or next(
                    (f for f in frameworks if f["id"] == req_fw), None
                )

        # Handle fallback when requested framework isn't detected by files yet
        if selected is None and req_fw in {"pytest", "unittest", "sql", "php", "typescript", "npm", "phpunit"}:
            if req_fw == "sql":
                selected = {
                    "id": "sql",
                    "label": "MySQL-compatible SQL",
                    "environment": "sql",
                    "command": "sql-validator --mysql-compat",
                    "argv": ["sql-validator", "--mysql-compat"],
                    "cwd": "",
                    "available": True,
                    "unavailable_reason": None,
                }
            elif req_fw in {"pytest", "unittest"}:
                tools = detection["tools"]
                avail = bool(tools[req_fw]["available"])
                py_exe = tools["python"]["path"]
                argv = [py_exe, "-m", "pytest", "-v"] if req_fw == "pytest" else [py_exe, "-m", "unittest", "discover", "-v"]
                selected = {
                    "id": req_fw,
                    "label": req_fw,
                    "environment": "python",
                    "command": f"{Path(py_exe).name} -m {req_fw}",
                    "argv": argv,
                    "cwd": "",
                    "available": avail,
                    "unavailable_reason": None if avail else f"{req_fw} is not installed.",
                }
            else:
                return self._finalize_run(
                    run_id=run_id,
                    root=root,
                    framework=req_fw,
                    environment=req_fw,
                    command=req_fw,
                    cwd_rel="",
                    target=safe_target_rel,
                    status="unavailable",
                    exit_code=None,
                    passed_count=0,
                    failed_count=0,
                    skipped_count=0,
                    error_count=0,
                    failures=[],
                    stdout="",
                    stderr=f"No '{req_fw}' configuration or files were detected in this workspace.",
                    summary=f"{req_fw} is not detected or available in this workspace.",
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    previous_run_id=previous_run_id,
                )

        if selected is None:
            return self._finalize_run(
                run_id=run_id,
                root=root,
                framework="auto",
                environment="unknown",
                command="",
                cwd_rel="",
                target=safe_target_rel,
                status="unavailable",
                exit_code=None,
                passed_count=0,
                failed_count=0,
                skipped_count=0,
                error_count=0,
                failures=[],
                stdout="",
                stderr="No supported testing framework was detected in the active workspace.",
                summary="No testing framework detected in workspace.",
                duration_ms=int((time.perf_counter() - started) * 1000),
                previous_run_id=previous_run_id,
            )

        fw_id = str(selected["id"])
        cwd_rel = str(selected.get("cwd") or "")
        exec_cwd = (root / cwd_rel).resolve() if cwd_rel else root
        exec_cwd.relative_to(root)  # workspace guard

        if not selected.get("available"):
            reason = str(selected.get("unavailable_reason") or f"{fw_id} is unavailable on this host.")
            return self._finalize_run(
                run_id=run_id,
                root=root,
                framework=fw_id,
                environment=str(selected.get("environment") or fw_id),
                command=str(selected.get("command") or fw_id),
                cwd_rel=cwd_rel,
                target=safe_target_rel,
                status="unavailable",
                exit_code=None,
                passed_count=0,
                failed_count=0,
                skipped_count=0,
                error_count=0,
                failures=[],
                stdout="",
                stderr=reason,
                summary=f"{fw_id} unavailable: {reason}",
                duration_ms=int((time.perf_counter() - started) * 1000),
                previous_run_id=previous_run_id,
            )

        # Special real execution paths: SQL offline validator & PHP `php -l` multi-file lint.
        if fw_id == "sql":
            sql_res = validate_mysql_sql_files(root, target_path=safe_target_abs)
            return self._finalize_run(
                run_id=run_id,
                root=root,
                framework="sql",
                environment="sql",
                command=str(selected.get("command") or "sql-validator --mysql-compat"),
                cwd_rel="",
                target=safe_target_rel,
                status=sql_res["status"],
                exit_code=sql_res["exit_code"],
                passed_count=sql_res["passed_count"],
                failed_count=sql_res["failed_count"],
                skipped_count=sql_res["skipped_count"],
                error_count=sql_res["error_count"],
                failures=sql_res["failures"],
                stdout=sql_res["stdout"],
                stderr=sql_res["stderr"],
                summary=sql_res["summary"],
                duration_ms=int((time.perf_counter() - started) * 1000),
                previous_run_id=previous_run_id,
            )

        if fw_id == "php":
            php_exe = str(selected["argv"][0])
            php_files = _discover_php_files(root, safe_target_abs)
            if not php_files:
                return self._finalize_run(
                    run_id=run_id,
                    root=root,
                    framework="php",
                    environment="php",
                    command="php -l",
                    cwd_rel="",
                    target=safe_target_rel,
                    status="unavailable",
                    exit_code=None,
                    passed_count=0,
                    failed_count=0,
                    skipped_count=0,
                    error_count=0,
                    failures=[],
                    stdout="",
                    stderr="No .php files found in the selected scope.",
                    summary="No .php files found to validate.",
                    duration_ms=int((time.perf_counter() - started) * 1000),
                    previous_run_id=previous_run_id,
                )
            out_chunks: list[str] = []
            err_chunks: list[str] = []
            overall_rc = 0
            for pf in php_files:
                rc, so, se, timed_out = await self._exec_subprocess([php_exe, "-l", str(pf)], root, min(timeout, 30.0))
                if timed_out:
                    overall_rc = 124
                    err_chunks.append(se)
                    break
                if so.strip():
                    out_chunks.append(so.strip())
                if se.strip():
                    err_chunks.append(se.strip())
                if rc not in (0, None) or _PHP_ERR_RE.search(f"{so}\n{se}"):
                    overall_rc = rc if rc not in (0, None) else 1

            combined_out = "\n".join(out_chunks)
            combined_err = "\n".join(err_chunks)
            parsed = parse_test_output("php", combined_out, combined_err, overall_rc, workspace_root=root, cwd_rel="")
            return self._finalize_run(
                run_id=run_id,
                root=root,
                framework="php",
                environment="php",
                command=f"php -l ({len(php_files)} file(s))",
                cwd_rel="",
                target=safe_target_rel,
                status=parsed["status"],
                exit_code=overall_rc,
                passed_count=parsed["passed_count"],
                failed_count=parsed["failed_count"],
                skipped_count=parsed["skipped_count"],
                error_count=parsed["error_count"],
                failures=parsed["failures"],
                stdout=combined_out,
                stderr=combined_err,
                summary=parsed["summary"],
                duration_ms=int((time.perf_counter() - started) * 1000),
                previous_run_id=previous_run_id,
            )

        # Standard subprocess execution (pytest, unittest, npm, typescript, phpunit)
        argv = list(selected["argv"])
        cmd_display = str(selected["command"])
        if safe_target_rel:
            # Make target relative to exec_cwd if inside exec_cwd
            rel_arg = safe_target_rel
            if cwd_rel and safe_target_rel.startswith(f"{cwd_rel}/"):
                rel_arg = safe_target_rel[len(cwd_rel) + 1 :]
            if fw_id in {"pytest", "unittest", "phpunit"}:
                argv.append(rel_arg)
                cmd_display = f"{cmd_display} {rel_arg}"
            elif fw_id == "npm":
                argv.extend(["--", rel_arg])
                cmd_display = f"{cmd_display} -- {rel_arg}"

        try:
            rc, stdout, stderr, timed_out = await self._exec_subprocess(argv, exec_cwd, timeout)
        except FileNotFoundError as exc:
            return self._finalize_run(
                run_id=run_id,
                root=root,
                framework=fw_id,
                environment=str(selected.get("environment") or fw_id),
                command=cmd_display,
                cwd_rel=cwd_rel,
                target=safe_target_rel,
                status="unavailable",
                exit_code=None,
                passed_count=0,
                failed_count=0,
                skipped_count=0,
                error_count=0,
                failures=[],
                stdout="",
                stderr=f"Executable not found: {exc}",
                summary=f"{fw_id} executable could not be started.",
                duration_ms=int((time.perf_counter() - started) * 1000),
                previous_run_id=previous_run_id,
            )

        if timed_out:
            return self._finalize_run(
                run_id=run_id,
                root=root,
                framework=fw_id,
                environment=str(selected.get("environment") or fw_id),
                command=cmd_display,
                cwd_rel=cwd_rel,
                target=safe_target_rel,
                status="error",
                exit_code=None,
                passed_count=0,
                failed_count=0,
                skipped_count=0,
                error_count=1,
                failures=[
                    {
                        "test_name": fw_id,
                        "file": safe_target_rel or None,
                        "line": None,
                        "column": None,
                        "error_type": "TimeoutError",
                        "message": f"Test run timed out after {timeout:g}s.",
                        "snippet": "",
                    }
                ],
                stdout=stdout,
                stderr=stderr,
                summary=f"{fw_id} timed out after {timeout:g}s.",
                duration_ms=int((time.perf_counter() - started) * 1000),
                previous_run_id=previous_run_id,
            )

        parsed = parse_test_output(fw_id, stdout, stderr, rc, workspace_root=root, cwd_rel=cwd_rel)
        return self._finalize_run(
            run_id=run_id,
            root=root,
            framework=fw_id,
            environment=str(selected.get("environment") or fw_id),
            command=cmd_display,
            cwd_rel=cwd_rel,
            target=safe_target_rel,
            status=parsed["status"],
            exit_code=rc,
            passed_count=parsed["passed_count"],
            failed_count=parsed["failed_count"],
            skipped_count=parsed["skipped_count"],
            error_count=parsed["error_count"],
            failures=parsed["failures"],
            stdout=stdout,
            stderr=stderr,
            summary=parsed["summary"],
            duration_ms=int((time.perf_counter() - started) * 1000),
            previous_run_id=previous_run_id,
        )

    def _finalize_run(
        self,
        *,
        run_id: str,
        root: Path,
        framework: str,
        environment: str,
        command: str,
        cwd_rel: str,
        target: str,
        status: str,
        exit_code: int | None,
        passed_count: int,
        failed_count: int,
        skipped_count: int,
        error_count: int,
        failures: list[dict[str, Any]],
        stdout: str,
        stderr: str,
        summary: str,
        duration_ms: int,
        previous_run_id: str | None,
    ) -> dict[str, Any]:
        # Double-check truthfulness invariant: never report passed without exit_code == 0.
        if status == "passed" and exit_code != 0:
            status = "error"

        located_files = locate_relevant_source_files(root, failures, project_indexer=self._indexer)

        resolved: bool | None = None
        if previous_run_id:
            try:
                prev = self.get_run(previous_run_id)
                if prev.get("status") in {"failed", "error"}:
                    resolved = status == "passed"
            except KeyError:
                resolved = None

        record: dict[str, Any] = {
            "run_id": run_id,
            "workspace_root": str(root),
            "framework": framework,
            "environment": environment,
            "command": command,
            "cwd": cwd_rel,
            "target": target,
            "status": status,
            "ok": status == "passed" and exit_code == 0,
            "exit_code": exit_code,
            "passed_count": passed_count,
            "failed_count": failed_count,
            "skipped_count": skipped_count,
            "error_count": error_count,
            "summary": summary,
            "failures": failures[:50],
            "located_files": located_files,
            "stdout": _clip(stdout),
            "stderr": _clip(stderr),
            "duration_ms": duration_ms,
            "previous_run_id": previous_run_id,
            "resolved": resolved,
            "timestamp": _now_iso(),
        }
        self._save_run(record)
        return record

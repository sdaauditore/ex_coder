"""Project testing framework and host binary detector.

Reports real tool availability honestly (never claims a missing binary is ready)
and inspects both workspace root and common monorepo subfolders (backend/, frontend/).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from app.tools.filesystem.security import IGNORED_DIR_NAMES, is_ignored_dir


def _which(name: str) -> str | None:
    return shutil.which(name)


def _find_python_for_workspace(workspace_root: Path, cwd: Path) -> str:
    """Prefer workspace/cwd virtualenv Python if present, else current interpreter."""
    candidates: list[Path] = []
    for base in (cwd, workspace_root):
        if os.name == "nt":
            candidates.append(base / ".venv" / "Scripts" / "python.exe")
            candidates.append(base / "venv" / "Scripts" / "python.exe")
        else:
            candidates.append(base / ".venv" / "bin" / "python")
            candidates.append(base / "venv" / "bin" / "python")
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return sys.executable


def _python_has_module(python_exe: str, module_name: str) -> bool:
    try:
        completed = subprocess.run(
            [python_exe, "-c", f"import importlib.util, sys; sys.exit(0 if importlib.util.find_spec({module_name!r}) else 1)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
        return completed.returncode == 0
    except Exception:
        return False


def _npm_executable() -> str | None:
    if os.name == "nt":
        return _which("npm.cmd") or _which("npm")
    return _which("npm")


def _local_bin(cwd: Path, name: str) -> str | None:
    if os.name == "nt":
        for ext in (".cmd", ".exe", ""):
            p = cwd / "node_modules" / ".bin" / f"{name}{ext}"
            if p.is_file():
                return str(p)
    else:
        p = cwd / "node_modules" / ".bin" / name
        if p.is_file():
            return str(p)
    return None


def probe_tool_availability(workspace_root: Path | None = None) -> dict[str, Any]:
    """Check which real test/compiler binaries exist on this host."""
    py_exe = _find_python_for_workspace(workspace_root, workspace_root) if workspace_root else sys.executable
    has_pytest = _python_has_module(py_exe, "pytest")
    npm_path = _npm_executable()
    npx_path = _which("npx.cmd" if os.name == "nt" else "npx") or _which("npx")
    node_path = _which("node")
    php_path = _which("php")
    phpunit_path = _which("phpunit")
    composer_path = _which("composer")
    mysql_path = _which("mysql") or _which("mariadb")
    sqlite_path = _which("sqlite3")
    global_tsc = _which("tsc.cmd" if os.name == "nt" else "tsc") or _which("tsc")
    local_tsc = None
    if workspace_root:
        for base in (workspace_root, workspace_root / "frontend", workspace_root / "web", workspace_root / "app"):
            if base.is_dir():
                found = _local_bin(base, "tsc")
                if found:
                    local_tsc = found
                    break

    return {
        "python": {"available": True, "path": py_exe},
        "pytest": {"available": has_pytest, "path": py_exe if has_pytest else None},
        "unittest": {"available": True, "path": py_exe},
        "node": {"available": node_path is not None, "path": node_path},
        "npm": {"available": npm_path is not None, "path": npm_path},
        "npx": {"available": npx_path is not None, "path": npx_path},
        "tsc": {"available": (local_tsc or global_tsc) is not None, "path": local_tsc or global_tsc},
        "php": {"available": php_path is not None, "path": php_path},
        "phpunit": {"available": phpunit_path is not None, "path": phpunit_path},
        "composer": {"available": composer_path is not None, "path": composer_path},
        "mysql": {"available": mysql_path is not None, "path": mysql_path},
        "sqlite3": {"available": sqlite_path is not None, "path": sqlite_path},
    }


def _shallow_find(root: Path, pattern: str, max_depth: int = 3, limit: int = 12) -> list[Path]:
    hits: list[Path] = []
    for p in root.rglob(pattern):
        try:
            rel_parts = p.relative_to(root).parts
        except ValueError:
            continue
        if len(rel_parts) > max_depth:
            continue
        if any(is_ignored_dir(part) for part in rel_parts):
            continue
        if p.is_file():
            hits.append(p)
            if len(hits) >= limit:
                break
    return hits


def _candidate_dirs(workspace_root: Path) -> list[Path]:
    dirs = [workspace_root]
    for name in ("backend", "server", "api", "frontend", "client", "web", "app", "src"):
        sub = workspace_root / name
        if sub.is_dir() and sub.name not in IGNORED_DIR_NAMES:
            dirs.append(sub)
    return dirs


def _format_cmd(argv: list[str]) -> str:
    parts: list[str] = []
    for arg in argv:
        base = Path(arg).name if ("\\" in arg or "/" in arg) else arg
        parts.append(f'"{base}"' if " " in base else base)
    return " ".join(parts)


def detect_test_frameworks(workspace_root: Path) -> dict[str, Any]:
    """Detect all testing frameworks and runnable commands in the workspace."""
    root = workspace_root.resolve()
    tools = probe_tool_availability(root)
    frameworks: list[dict[str, Any]] = []
    seen_keys: set[tuple[str, str]] = set()

    def add_fw(
        *,
        fw_id: str,
        label: str,
        environment: str,
        argv: list[str],
        cwd_path: Path,
        available: bool,
        unavailable_reason: str | None = None,
        evidence: list[str],
        notes: str | None = None,
        is_default: bool = False,
    ) -> None:
        cwd_rel = cwd_path.relative_to(root).as_posix() if cwd_path != root else ""
        key = (fw_id, cwd_rel)
        if key in seen_keys:
            return
        seen_keys.add(key)
        frameworks.append(
            {
                "id": fw_id,
                "label": label,
                "environment": environment,
                "command": _format_cmd(argv),
                "argv": argv,
                "cwd": cwd_rel,
                "available": available,
                "unavailable_reason": unavailable_reason,
                "evidence": evidence[:8],
                "notes": notes,
                "is_default": is_default,
            }
        )

    cand_dirs = _candidate_dirs(root)

    # 1. Python (pytest / unittest)
    for base in cand_dirs:
        py_evidence: list[str] = []
        for cfg in ("pytest.ini", "pyproject.toml", "conftest.py", "setup.cfg"):
            if (base / cfg).is_file():
                py_evidence.append((base / cfg).relative_to(root).as_posix())
        py_tests = _shallow_find(base, "test_*.py", max_depth=3, limit=6) + _shallow_find(
            base, "*_test.py", max_depth=3, limit=6
        )
        for tf in py_tests:
            rel = tf.relative_to(root).as_posix()
            if rel not in py_evidence:
                py_evidence.append(rel)

        # Avoid duplicate nested detection if root already captured the exact same subfolder files
        if base == root and (root / "backend").is_dir():
            has_root_py = any((root / cfg).is_file() for cfg in ("pytest.ini", "pyproject.toml", "conftest.py")) or any(
                p.parent == root for p in py_tests
            )
            if not has_root_py:
                continue

        if py_evidence:
            py_exe = _find_python_for_workspace(root, base)
            has_pytest = _python_has_module(py_exe, "pytest")
            cwd_label = f" ({base.relative_to(root).as_posix()})" if base != root else ""
            add_fw(
                fw_id="pytest",
                label=f"pytest{cwd_label}",
                environment="python",
                argv=[py_exe, "-m", "pytest", "-v"],
                cwd_path=base,
                available=has_pytest,
                unavailable_reason=None if has_pytest else f"pytest is not installed in {Path(py_exe).name}.",
                evidence=py_evidence,
                is_default=(len(frameworks) == 0 and has_pytest),
            )
            add_fw(
                fw_id="unittest",
                label=f"unittest{cwd_label}",
                environment="python",
                argv=[py_exe, "-m", "unittest", "discover", "-v"],
                cwd_path=base,
                available=True,
                evidence=py_evidence,
            )

    # 2. JavaScript / npm & TypeScript
    npm_exe = _npm_executable()
    for base in cand_dirs:
        pkg_path = base / "package.json"
        cwd_label = f" ({base.relative_to(root).as_posix()})" if base != root else ""
        if pkg_path.is_file():
            try:
                pkg = json.loads(pkg_path.read_text(encoding="utf-8", errors="replace"))
            except (json.JSONDecodeError, OSError):
                pkg = {}
            scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
            deps = {}
            for section in ("dependencies", "devDependencies"):
                if isinstance(pkg.get(section), dict):
                    deps.update(pkg[section])

            test_script = str(scripts.get("test") or "").strip()
            has_real_test_script = bool(test_script) and "no test specified" not in test_script.lower()
            detected_runner = (
                "vitest"
                if "vitest" in deps
                else "jest"
                if "jest" in deps
                else "mocha"
                if "mocha" in deps
                else "npm test"
            )
            if has_real_test_script or any(k in deps for k in ("vitest", "jest", "mocha")):
                argv = [npm_exe or "npm", "test"]
                notes = f"Runner: {detected_runner} (script: {test_script})" if test_script else f"Runner: {detected_runner}"
                add_fw(
                    fw_id="npm",
                    label=f"{detected_runner} / npm{cwd_label}",
                    environment="javascript",
                    argv=argv,
                    cwd_path=base,
                    available=npm_exe is not None and has_real_test_script,
                    unavailable_reason=(
                        "npm is not installed."
                        if npm_exe is None
                        else None
                        if has_real_test_script
                        else "package.json does not define a runnable 'test' script."
                    ),
                    evidence=[pkg_path.relative_to(root).as_posix()],
                    notes=notes,
                )

            # TypeScript check from package.json / tsconfig.json
            tsconfig = base / "tsconfig.json"
            if tsconfig.is_file():
                local_tsc = _local_bin(base, "tsc")
                global_tsc = _which("tsc.cmd" if os.name == "nt" else "tsc") or _which("tsc")
                tsc_exe = local_tsc or global_tsc
                typecheck_script = str(scripts.get("typecheck") or "").strip()
                if tsc_exe:
                    argv = [tsc_exe, "--noEmit"]
                    avail = True
                    reason = None
                    notes = "TypeScript compiler type check (no emit)."
                elif typecheck_script and npm_exe:
                    argv = [npm_exe, "run", "typecheck"]
                    avail = True
                    reason = None
                    notes = f"npm run typecheck ({typecheck_script})"
                else:
                    argv = ["tsc", "--noEmit"]
                    avail = False
                    reason = "TypeScript compiler (tsc) is not installed locally or globally."
                    notes = None
                add_fw(
                    fw_id="typescript",
                    label=f"TypeScript (tsc){cwd_label}",
                    environment="typescript",
                    argv=argv,
                    cwd_path=base,
                    available=avail,
                    unavailable_reason=reason,
                    evidence=[tsconfig.relative_to(root).as_posix()],
                    notes=notes,
                )
        elif (base / "tsconfig.json").is_file():
            tsconfig = base / "tsconfig.json"
            local_tsc = _local_bin(base, "tsc")
            global_tsc = _which("tsc.cmd" if os.name == "nt" else "tsc") or _which("tsc")
            tsc_exe = local_tsc or global_tsc
            add_fw(
                fw_id="typescript",
                label=f"TypeScript (tsc){cwd_label}",
                environment="typescript",
                argv=[tsc_exe or "tsc", "--noEmit"],
                cwd_path=base,
                available=tsc_exe is not None,
                unavailable_reason=None if tsc_exe else "TypeScript compiler (tsc) is not installed.",
                evidence=[tsconfig.relative_to(root).as_posix()],
            )

    # 3. PHP / PHPUnit
    php_exe = _which("php")
    phpunit_exe = _which("phpunit")
    php_files = _shallow_find(root, "*.php", max_depth=4, limit=8)
    phpunit_cfg = next((p for p in (root / "phpunit.xml", root / "phpunit.xml.dist") if p.is_file()), None)
    vendor_phpunit = root / "vendor" / "bin" / ("phpunit.bat" if os.name == "nt" else "phpunit")
    if phpunit_cfg or vendor_phpunit.is_file():
        exe = str(vendor_phpunit) if vendor_phpunit.is_file() else phpunit_exe
        ev = [phpunit_cfg.relative_to(root).as_posix()] if phpunit_cfg else []
        if vendor_phpunit.is_file():
            ev.append(vendor_phpunit.relative_to(root).as_posix())
        add_fw(
            fw_id="phpunit",
            label="PHPUnit",
            environment="php",
            argv=[exe or "phpunit"],
            cwd_path=root,
            available=exe is not None,
            unavailable_reason=None if exe else "PHPUnit is not installed globally or in vendor/bin.",
            evidence=ev,
        )
    if php_files or phpunit_cfg:
        add_fw(
            fw_id="php",
            label="PHP Syntax Check (php -l)",
            environment="php",
            argv=[php_exe or "php", "-l"],
            cwd_path=root,
            available=php_exe is not None,
            unavailable_reason=None if php_exe else "PHP CLI binary is not installed or not on PATH.",
            evidence=[p.relative_to(root).as_posix() for p in php_files],
            notes="Runs real `php -l` syntax validation across discovered .php files.",
        )

    # 4. MySQL-compatible SQL
    sql_files = _shallow_find(root, "*.sql", max_depth=4, limit=8)
    if sql_files:
        mysql_exe = _which("mysql") or _which("mariadb")
        note = (
            f"Offline MySQL-compatible SQL static validator (mysql CLI found at {mysql_exe})."
            if mysql_exe
            else "Offline MySQL-compatible SQL static validator (mysql CLI not installed on this host)."
        )
        add_fw(
            fw_id="sql",
            label="MySQL-compatible SQL",
            environment="sql",
            argv=["sql-validator", "--mysql-compat"],
            cwd_path=root,
            available=True,
            evidence=[p.relative_to(root).as_posix() for p in sql_files],
            notes=note,
        )

    # Ensure one default if any available framework exists.
    if frameworks and not any(f["is_default"] for f in frameworks):
        for fw in frameworks:
            if fw["available"]:
                fw["is_default"] = True
                break

    return {
        "workspace_root": str(root),
        "frameworks": frameworks,
        "tools": tools,
    }

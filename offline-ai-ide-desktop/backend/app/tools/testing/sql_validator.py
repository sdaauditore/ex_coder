"""Offline MySQL-compatible SQL syntax and compatibility validator.

Performs real lexical/structural checks (comments, quotes, backticks, parens,
trailing commas, starter keywords, and MySQL dialect incompatibilities) without
simulating a database server or pretending invalid SQL passed.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.tools.filesystem.security import is_ignored_dir

MYSQL_STARTERS = frozenset(
    {
        "SELECT",
        "INSERT",
        "UPDATE",
        "DELETE",
        "CREATE",
        "ALTER",
        "DROP",
        "TRUNCATE",
        "USE",
        "SET",
        "SHOW",
        "DESCRIBE",
        "DESC",
        "EXPLAIN",
        "WITH",
        "BEGIN",
        "COMMIT",
        "ROLLBACK",
        "START",
        "GRANT",
        "REVOKE",
        "CALL",
        "REPLACE",
        "RENAME",
        "LOCK",
        "UNLOCK",
        "DELIMITER",
        "PREPARE",
        "EXECUTE",
        "DEALLOCATE",
        "ANALYZE",
        "OPTIMIZE",
        "CHECK",
        "REPAIR",
        "HANDLER",
        "LOAD",
        "DO",
        "FLUSH",
        "RESET",
        "PURGE",
        "SAVEPOINT",
        "RELEASE",
    }
)

_TRAILING_COMMA_RE = re.compile(r",\s*\)")
_FIRST_WORD_RE = re.compile(r"^\s*([A-Za-z_][A-Za-z0-9_]*)")
_DISALLOWED_MYSQL_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bAUTOINCREMENT\b", re.IGNORECASE), "MySQL uses AUTO_INCREMENT (with underscore), not AUTOINCREMENT."),
    (re.compile(r"\bILIKE\b", re.IGNORECASE), "MySQL does not support ILIKE; use LIKE with a case-insensitive collation or LOWER()."),
    (re.compile(r"\bPRAGMA\b", re.IGNORECASE), "PRAGMA is SQLite-specific and not valid MySQL syntax."),
    (re.compile(r"\bSERIAL\s+PRIMARY\s+KEY\b", re.IGNORECASE), "SERIAL PRIMARY KEY is PostgreSQL syntax; consider INT AUTO_INCREMENT PRIMARY KEY in MySQL."),
]
_RETURNING_RE = re.compile(r"\bRETURNING\b", re.IGNORECASE)


def _line_col_at(text: str, index: int) -> tuple[int, int]:
    line = text.count("\n", 0, index) + 1
    last_nl = text.rfind("\n", 0, index)
    col = index - last_nl if last_nl >= 0 else index + 1
    return line, col


def _snippet_at(lines: list[str], line_no: int) -> str:
    if 1 <= line_no <= len(lines):
        return lines[line_no - 1].strip()[:200]
    return ""


def _scan_sql_tokens(sql: str, rel_path: str) -> tuple[str, list[dict[str, Any]], list[tuple[int, str]]]:
    """Strip comments and check lexical/structural issues.

    Returns (cleaned_sql_preserving_newlines, errors, statements_with_start_line).
    """
    lines = sql.splitlines()
    errors: list[dict[str, Any]] = []
    n = len(sql)
    i = 0
    in_single = False
    in_double = False
    in_backtick = False
    in_block_comment = False
    single_start = 0
    double_start = 0
    backtick_start = 0
    block_start = 0

    paren_stack: list[int] = []
    cleaned_chars: list[str] = []
    statements: list[tuple[int, str]] = []
    stmt_buf: list[str] = []
    stmt_start_line = 1
    delimiter = ";"

    # Handle DELIMITER directives lightly line-by-line during scanning.
    while i < n:
        ch = sql[i]
        nxt = sql[i + 1] if i + 1 < n else ""

        if in_block_comment:
            if ch == "*" and nxt == "/":
                in_block_comment = False
                cleaned_chars.append("  ")
                i += 2
                continue
            cleaned_chars.append("\n" if ch == "\n" else " ")
            i += 1
            continue

        if in_single:
            if ch == "\\" and i + 1 < n:
                cleaned_chars.append("  ")
                stmt_buf.append("  ")
                i += 2
                continue
            if ch == "'" and nxt == "'":
                cleaned_chars.append("  ")
                stmt_buf.append("  ")
                i += 2
                continue
            if ch == "'":
                in_single = False
            cleaned_chars.append("\n" if ch == "\n" else " ")
            stmt_buf.append("\n" if ch == "\n" else " ")
            i += 1
            continue

        if in_double:
            if ch == "\\" and i + 1 < n:
                cleaned_chars.append("  ")
                stmt_buf.append("  ")
                i += 2
                continue
            if ch == '"' and nxt == '"':
                cleaned_chars.append("  ")
                stmt_buf.append("  ")
                i += 2
                continue
            if ch == '"':
                in_double = False
            cleaned_chars.append("\n" if ch == "\n" else " ")
            stmt_buf.append("\n" if ch == "\n" else " ")
            i += 1
            continue

        if in_backtick:
            if ch == "`" and nxt == "`":
                cleaned_chars.append("  ")
                stmt_buf.append("  ")
                i += 2
                continue
            if ch == "`":
                in_backtick = False
            cleaned_chars.append("\n" if ch == "\n" else " ")
            stmt_buf.append("\n" if ch == "\n" else " ")
            i += 1
            continue

        # Start of comments
        if ch == "-" and nxt == "-" and (i + 2 >= n or sql[i + 2] in " \t\r\n"):
            end_line = sql.find("\n", i)
            if end_line == -1:
                cleaned_chars.append(" " * (n - i))
                i = n
            else:
                cleaned_chars.append(" " * (end_line - i))
                i = end_line
            continue

        if ch == "#":
            end_line = sql.find("\n", i)
            if end_line == -1:
                cleaned_chars.append(" " * (n - i))
                i = n
            else:
                cleaned_chars.append(" " * (end_line - i))
                i = end_line
            continue

        if ch == "/" and nxt == "*":
            # MySQL executable comments /*! ... */ are treated as comments for balance safety
            in_block_comment = True
            block_start = i
            cleaned_chars.append("  ")
            i += 2
            continue

        # Handle DELIMITER command at start of line
        if (i == 0 or sql[i - 1] == "\n") and sql[i : i + 9].upper() == "DELIMITER":
            end_line = sql.find("\n", i)
            raw_line = sql[i:] if end_line == -1 else sql[i:end_line]
            parts = raw_line.strip().split(None, 1)
            if len(parts) == 2 and parts[1].strip():
                delimiter = parts[1].strip()
            cleaned_chars.append(" " * len(raw_line))
            i = n if end_line == -1 else end_line
            continue

        # String / identifier literals
        if ch == "'":
            in_single = True
            single_start = i
            cleaned_chars.append(" ")
            stmt_buf.append("'")
            i += 1
            continue
        if ch == '"':
            in_double = True
            double_start = i
            cleaned_chars.append(" ")
            stmt_buf.append('"')
            i += 1
            continue
        if ch == "`":
            in_backtick = True
            backtick_start = i
            cleaned_chars.append(" ")
            stmt_buf.append("`")
            i += 1
            continue

        # Parentheses tracking
        if ch == "(":
            paren_stack.append(i)
        elif ch == ")":
            if not paren_stack:
                line_no, col_no = _line_col_at(sql, i)
                errors.append(
                    {
                        "test_name": f"{rel_path}:{line_no}",
                        "file": rel_path,
                        "line": line_no,
                        "column": col_no,
                        "error_type": "SQLSyntaxError",
                        "message": "Unmatched closing parenthesis ')'.",
                        "snippet": _snippet_at(lines, line_no),
                    }
                )
            else:
                paren_stack.pop()

        # Statement delimiter
        if delimiter and sql.startswith(delimiter, i):
            stmt_text = "".join(stmt_buf).strip()
            if stmt_text:
                statements.append((stmt_start_line, stmt_text))
            stmt_buf = []
            cleaned_chars.append(delimiter)
            i += len(delimiter)
            stmt_start_line = sql.count("\n", 0, i) + 1
            continue

        if not stmt_buf and not ch.isspace():
            stmt_start_line = sql.count("\n", 0, i) + 1

        cleaned_chars.append(ch)
        stmt_buf.append(ch)
        i += 1

    tail_stmt = "".join(stmt_buf).strip()
    if tail_stmt:
        statements.append((stmt_start_line, tail_stmt))

    if in_single:
        ln, col = _line_col_at(sql, single_start)
        errors.append(
            {
                "test_name": f"{rel_path}:{ln}",
                "file": rel_path,
                "line": ln,
                "column": col,
                "error_type": "SQLSyntaxError",
                "message": "Unclosed single-quoted string literal.",
                "snippet": _snippet_at(lines, ln),
            }
        )
    if in_double:
        ln, col = _line_col_at(sql, double_start)
        errors.append(
            {
                "test_name": f"{rel_path}:{ln}",
                "file": rel_path,
                "line": ln,
                "column": col,
                "error_type": "SQLSyntaxError",
                "message": "Unclosed double-quoted string literal.",
                "snippet": _snippet_at(lines, ln),
            }
        )
    if in_backtick:
        ln, col = _line_col_at(sql, backtick_start)
        errors.append(
            {
                "test_name": f"{rel_path}:{ln}",
                "file": rel_path,
                "line": ln,
                "column": col,
                "error_type": "SQLSyntaxError",
                "message": "Unclosed backtick identifier literal.",
                "snippet": _snippet_at(lines, ln),
            }
        )
    if in_block_comment:
        ln, col = _line_col_at(sql, block_start)
        errors.append(
            {
                "test_name": f"{rel_path}:{ln}",
                "file": rel_path,
                "line": ln,
                "column": col,
                "error_type": "SQLSyntaxError",
                "message": "Unclosed block comment '/*'.",
                "snippet": _snippet_at(lines, ln),
            }
        )
    for open_idx in paren_stack:
        ln, col = _line_col_at(sql, open_idx)
        errors.append(
            {
                "test_name": f"{rel_path}:{ln}",
                "file": rel_path,
                "line": ln,
                "column": col,
                "error_type": "SQLSyntaxError",
                "message": "Unclosed opening parenthesis '('.",
                "snippet": _snippet_at(lines, ln),
            }
        )

    return "".join(cleaned_chars), errors, statements


def validate_mysql_sql(sql: str, rel_path: str = "query.sql") -> list[dict[str, Any]]:
    """Validate a single SQL document for MySQL-compatible syntax errors."""
    lines = sql.splitlines()
    cleaned, errors, statements = _scan_sql_tokens(sql, rel_path)

    # Trailing commas before closing paren (outside strings/comments).
    for m in _TRAILING_COMMA_RE.finditer(cleaned):
        ln, col = _line_col_at(cleaned, m.start())
        errors.append(
            {
                "test_name": f"{rel_path}:{ln}",
                "file": rel_path,
                "line": ln,
                "column": col,
                "error_type": "SQLSyntaxError",
                "message": "Trailing comma before ')' is invalid in MySQL.",
                "snippet": _snippet_at(lines, ln),
            }
        )

    # Starter keyword validation per statement.
    for start_line, stmt in statements:
        match = _FIRST_WORD_RE.match(stmt)
        if not match:
            continue
        first_kw = match.group(1).upper()
        if first_kw not in MYSQL_STARTERS:
            errors.append(
                {
                    "test_name": f"{rel_path}:{start_line}",
                    "file": rel_path,
                    "line": start_line,
                    "column": 1,
                    "error_type": "SQLSyntaxError",
                    "message": f"Unrecognized SQL statement starting keyword '{first_kw}'.",
                    "snippet": _snippet_at(lines, start_line),
                }
            )
            continue

        # Check non-MySQL dialect constructs on cleaned statement.
        for pattern, msg in _DISALLOWED_MYSQL_PATTERNS:
            for hit in pattern.finditer(stmt):
                line_offset = stmt.count("\n", 0, hit.start())
                ln = start_line + line_offset
                errors.append(
                    {
                        "test_name": f"{rel_path}:{ln}",
                        "file": rel_path,
                        "line": ln,
                        "column": 1,
                        "error_type": "MySQLCompatibilityError",
                        "message": msg,
                        "snippet": _snippet_at(lines, ln),
                    }
                )

        if first_kw in {"INSERT", "UPDATE", "DELETE"} and _RETURNING_RE.search(stmt):
            hit = _RETURNING_RE.search(stmt)
            ln = start_line + (stmt.count("\n", 0, hit.start()) if hit else 0)
            errors.append(
                {
                    "test_name": f"{rel_path}:{ln}",
                    "file": rel_path,
                    "line": ln,
                    "column": 1,
                    "error_type": "MySQLCompatibilityError",
                    "message": "MySQL does not support RETURNING on INSERT/UPDATE/DELETE statements.",
                    "snippet": _snippet_at(lines, ln),
                }
            )

        # Detect obvious missing semicolon (multiple top-level DDL/DML starters? catch CREATE/INSERT/SELECT edge).
        if first_kw == "SELEC" or first_kw == "SLECT":
            errors.append(
                {
                    "test_name": f"{rel_path}:{start_line}",
                    "file": rel_path,
                    "line": start_line,
                    "column": 1,
                    "error_type": "SQLSyntaxError",
                    "message": f"Possible typo in SQL keyword '{first_kw}'.",
                    "snippet": _snippet_at(lines, start_line),
                }
            )

    return errors


def _discover_sql_files(root: Path, target_path: Path | None = None) -> list[Path]:
    if target_path is not None:
        if target_path.is_file():
            return [target_path] if target_path.suffix.lower() == ".sql" else []
        search_root = target_path
    else:
        search_root = root

    found: list[Path] = []
    for p in sorted(search_root.rglob("*.sql")):
        if any(is_ignored_dir(part) for part in p.relative_to(root).parts):
            continue
        if p.is_file():
            found.append(p)
        if len(found) >= 200:
            break
    return found


def validate_mysql_sql_files(workspace_root: Path, target_path: Path | None = None) -> dict[str, Any]:
    """Validate SQL files inside the workspace and return a runner-compatible result dict."""
    files = _discover_sql_files(workspace_root, target_path)
    if not files:
        return {
            "status": "unavailable",
            "exit_code": None,
            "passed_count": 0,
            "failed_count": 0,
            "skipped_count": 0,
            "error_count": 0,
            "failures": [],
            "stdout": "",
            "stderr": "No .sql files found in the selected workspace scope.",
            "summary": "No .sql files found to validate.",
        }

    all_failures: list[dict[str, Any]] = []
    passed = 0
    failed_files = 0
    out_lines: list[str] = []

    for fpath in files:
        rel = fpath.relative_to(workspace_root).as_posix()
        try:
            content = fpath.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            failed_files += 1
            all_failures.append(
                {
                    "test_name": rel,
                    "file": rel,
                    "line": 1,
                    "column": 1,
                    "error_type": "IOError",
                    "message": str(exc),
                    "snippet": "",
                }
            )
            out_lines.append(f"ERROR {rel}: {exc}")
            continue

        file_errors = validate_mysql_sql(content, rel_path=rel)
        if file_errors:
            failed_files += 1
            all_failures.extend(file_errors)
            out_lines.append(f"FAIL  {rel} ({len(file_errors)} issue(s))")
            for err in file_errors:
                out_lines.append(f"  {err['file']}:{err['line']}:{err.get('column', 1)}: {err['error_type']}: {err['message']}")
        else:
            passed += 1
            out_lines.append(f"PASS  {rel}")

    ok = failed_files == 0
    summary = (
        f"MySQL-compatible SQL check passed: {passed}/{len(files)} file(s) valid."
        if ok
        else f"MySQL-compatible SQL check failed: {failed_files}/{len(files)} file(s) with {len(all_failures)} error(s)."
    )
    out_lines.append("")
    out_lines.append(summary)

    return {
        "status": "passed" if ok else "failed",
        "exit_code": 0 if ok else 1,
        "passed_count": passed,
        "failed_count": failed_files,
        "skipped_count": 0,
        "error_count": len(all_failures),
        "failures": all_failures,
        "stdout": "\n".join(out_lines),
        "stderr": "",
        "summary": summary,
    }

"""Automated tests for Stage 11 multi-environment testing and debugging workflow."""

from __future__ import annotations

import json
import shutil
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.tools.testing import (
    detect_test_frameworks,
    parse_test_output,
    validate_mysql_sql,
)


def _make_settings(tmp_path: Path, ollama_url: str = "http://127.0.0.1:11434") -> Settings:
    return Settings(
        app_name="Offline AI IDE",
        app_version="0.1.0",
        offline_mode=True,
        host="127.0.0.1",
        port=8000,
        log_level="WARNING",
        db_path=tmp_path / "test.db",
        cors_origins=["http://127.0.0.1:5173"],
        ollama_base_url=ollama_url,
    )


def _start_ollama_stub(reply_text: str) -> tuple[ThreadingHTTPServer, str]:
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            if self.path.startswith("/api/tags"):
                payload = json.dumps({"models": [{"name": "qwen2.5-coder:7b", "size": 100}]}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(payload)
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length") or "0")
            _ = self.rfile.read(length)
            if self.path.startswith("/api/chat"):
                chunk = json.dumps(
                    {"message": {"role": "assistant", "content": reply_text}, "done": True}
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/x-ndjson")
                self.end_headers()
                self.wfile.write(chunk + b"\n")
                return
            self.send_response(404)
            self.end_headers()

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{port}"


def test_detect_all_five_environments(tmp_path: Path) -> None:
    ws = tmp_path / "polyglot"
    (ws / "tests").mkdir(parents=True)
    (ws / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    (ws / "tests" / "test_demo.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    (ws / "package.json").write_text(
        json.dumps({"name": "demo", "scripts": {"test": "node --test"}, "devDependencies": {"vitest": "^2.0.0"}}),
        encoding="utf-8",
    )
    (ws / "tsconfig.json").write_text(json.dumps({"compilerOptions": {"strict": True}}), encoding="utf-8")
    (ws / "phpunit.xml").write_text("<phpunit/>\n", encoding="utf-8")
    (ws / "index.php").write_text("<?php echo 'ok';\n", encoding="utf-8")
    (ws / "schema.sql").write_text("CREATE TABLE users (id INT AUTO_INCREMENT PRIMARY KEY);\n", encoding="utf-8")

    result = detect_test_frameworks(ws)
    ids = {f["id"] for f in result["frameworks"]}
    assert {"pytest", "unittest", "npm", "typescript", "phpunit", "php", "sql"} <= ids

    # Honesty check: phpunit is not installed globally on this host
    phpunit_fw = next(f for f in result["frameworks"] if f["id"] == "phpunit")
    if shutil.which("phpunit") is None:
        assert phpunit_fw["available"] is False
        assert phpunit_fw["unavailable_reason"]


def test_parsers_for_all_ecosystems() -> None:
    pytest_res = parse_test_output(
        "pytest",
        "FAILED tests/test_calc.py::test_add - assert 1 == 3\n1 failed, 2 passed in 0.12s\n",
        "",
        1,
    )
    assert pytest_res["status"] == "failed"
    assert pytest_res["failed_count"] == 1
    assert pytest_res["passed_count"] == 2
    assert pytest_res["failures"][0]["file"] == "tests/test_calc.py"

    ts_res = parse_test_output(
        "typescript",
        "src/app.ts(14,7): error TS2322: Type 'string' is not assignable to type 'number'.\n",
        "",
        2,
    )
    assert ts_res["status"] == "failed"
    assert ts_res["failures"][0]["file"] == "src/app.ts"
    assert ts_res["failures"][0]["line"] == 14
    assert ts_res["failures"][0]["column"] == 7
    assert ts_res["failures"][0]["error_type"] == "TS2322"

    js_res = parse_test_output(
        "npm",
        "  ● math › adds numbers\n    at Object.<anonymous> (src/math.test.js:9:5)\nTests: 1 failed, 4 passed\n",
        "",
        1,
    )
    assert js_res["status"] == "failed"
    assert js_res["passed_count"] == 4
    assert js_res["failed_count"] == 1
    assert js_res["failures"][0]["file"] == "src/math.test.js"

    php_res = parse_test_output(
        "php",
        "Parse error: syntax error, unexpected '}' in app/foo.php on line 22\n",
        "",
        255,
    )
    assert php_res["status"] == "failed"
    assert php_res["failures"][0]["file"] == "app/foo.php"
    assert php_res["failures"][0]["line"] == 22

    mysql_res = parse_test_output(
        "sql",
        "",
        "ERROR 1064 (42000) at line 3: You have an error in your SQL syntax",
        1,
    )
    assert mysql_res["status"] == "failed"
    assert mysql_res["failures"][0]["line"] == 3
    assert mysql_res["failures"][0]["error_type"] == "MySQLError1064"


def test_mysql_sql_validator_catches_real_errors_and_passes_valid() -> None:
    valid_sql = """
    -- Create users table
    CREATE TABLE `users` (
        id INT AUTO_INCREMENT PRIMARY KEY,
        email VARCHAR(255) NOT NULL UNIQUE
    );
    SELECT id, email FROM users WHERE email LIKE '%@example.com';
    """
    assert validate_mysql_sql(valid_sql, "valid.sql") == []

    broken_sql = """
    CREATE TABLE items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name VARCHAR(100),
    );
    INSERT INTO items (name) VALUES ('oops') RETURNING id;
    """
    errs = validate_mysql_sql(broken_sql, "broken.sql")
    messages = " | ".join(e["message"] for e in errs)
    assert "AUTO_INCREMENT" in messages
    assert "Trailing comma" in messages
    assert "RETURNING" in messages


def test_full_pytest_debug_analyze_fix_rerun_workflow(tmp_path: Path) -> None:
    ws = tmp_path / "calc_app"
    (ws / "tests").mkdir(parents=True)
    (ws / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a - b\n", encoding="utf-8")
    (ws / "tests" / "test_calc.py").write_text(
        "from calc import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        encoding="utf-8",
    )

    canned_analysis = (
        "```json\n"
        + json.dumps(
            {
                "summary": "add() subtracts instead of adding.",
                "root_cause": "calc.py uses `a - b` instead of `a + b`.",
                "likely_files": ["calc.py"],
                "suggested_fixes": [
                    {
                        "file": "calc.py",
                        "explanation": "Use + instead of -.",
                        "target": "return a - b",
                        "replacement": "return a + b",
                    }
                ],
                "verification_command": "pytest -v",
            }
        )
        + "\n```"
    )
    server, stub_url = _start_ollama_stub(canned_analysis)
    try:
        app = create_app(_make_settings(tmp_path, ollama_url=stub_url))
        with TestClient(app) as client:
            assert client.post("/api/fs/workspace/open", json={"path": str(ws)}).status_code == 200
            client.put("/api/models/default", json={"provider": "ollama", "model": "qwen2.5-coder:7b"})

            # 1. Detect frameworks
            det = client.get("/api/testing/detect")
            assert det.status_code == 200
            assert any(f["id"] == "pytest" and f["available"] for f in det.json()["frameworks"])

            # 2. Reject directory traversal target
            bad_target = client.post("/api/testing/run", json={"framework": "pytest", "target": "../outside.py"})
            assert bad_target.status_code == 403

            # 3. Execute failing test
            run1 = client.post("/api/testing/run", json={"framework": "pytest"})
            assert run1.status_code == 200
            r1 = run1.json()
            assert r1["status"] == "failed"
            assert r1["ok"] is False
            assert r1["exit_code"] != 0
            assert r1["failed_count"] >= 1
            assert "tests/test_calc.py" in r1["located_files"]
            assert "calc.py" in r1["located_files"]

            # 4. Analyse failure via local model
            ana = client.post("/api/testing/analyze", json={"run_id": r1["run_id"]})
            assert ana.status_code == 200
            a = ana.json()
            assert "subtracts" in a["summary"]
            assert a["suggested_fixes"][0]["file"] == "calc.py"

            # 5. Apply fix and re-run with previous_run_id
            (ws / "calc.py").write_text("def add(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8")
            run2 = client.post(
                "/api/testing/run",
                json={"framework": "pytest", "previous_run_id": r1["run_id"]},
            )
            assert run2.status_code == 200
            r2 = run2.json()
            assert r2["status"] == "passed"
            assert r2["ok"] is True
            assert r2["exit_code"] == 0
            assert r2["resolved"] is True

            # 6. History persisted in SQLite
            hist = client.get("/api/testing/runs").json()["runs"]
            assert len(hist) >= 2
            assert hist[0]["run_id"] == r2["run_id"]
    finally:
        server.shutdown()


def test_sql_and_php_real_execution_and_honest_unavailable(tmp_path: Path) -> None:
    ws = tmp_path / "web_app"
    ws.mkdir()
    (ws / "schema.sql").write_text("CREATE TABLE t (id INT,);", encoding="utf-8")
    (ws / "broken.php").write_text("<?php\nfunction oops( { return 1;\n", encoding="utf-8")
    (ws / "package.json").write_text(
        json.dumps({"name": "no-tests", "scripts": {"test": "echo \"Error: no test specified\" && exit 1"}}),
        encoding="utf-8",
    )

    app = create_app(_make_settings(tmp_path))
    with TestClient(app) as client:
        assert client.post("/api/fs/workspace/open", json={"path": str(ws)}).status_code == 200

        # SQL fails genuinely on trailing comma, then passes after fix
        sql1 = client.post("/api/testing/run", json={"framework": "sql"}).json()
        assert sql1["status"] == "failed"
        assert sql1["ok"] is False
        assert sql1["failures"][0]["file"] == "schema.sql"

        (ws / "schema.sql").write_text("CREATE TABLE t (id INT PRIMARY KEY);\n", encoding="utf-8")
        sql2 = client.post(
            "/api/testing/run",
            json={"framework": "sql", "previous_run_id": sql1["run_id"]},
        ).json()
        assert sql2["status"] == "passed"
        assert sql2["ok"] is True
        assert sql2["resolved"] is True

        # Unavailable npm test script is honestly reported as unavailable (not passed!)
        npm_res = client.post("/api/testing/run", json={"framework": "npm"}).json()
        assert npm_res["status"] == "unavailable"
        assert npm_res["ok"] is False

        # PHP real check if php binary is installed on host
        if shutil.which("php") is not None:
            php1 = client.post("/api/testing/run", json={"framework": "php"}).json()
            assert php1["status"] == "failed"
            assert php1["ok"] is False
            (ws / "broken.php").write_text("<?php\nfunction ok() { return 1; }\n", encoding="utf-8")
            php2 = client.post(
                "/api/testing/run",
                json={"framework": "php", "previous_run_id": php1["run_id"]},
            ).json()
            assert php2["status"] == "passed"
            assert php2["resolved"] is True

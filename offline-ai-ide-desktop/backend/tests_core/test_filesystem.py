"""Integration and security tests for real workspace filesystem operations."""

from __future__ import annotations

import codecs
import time
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_app(tmp_path: Path):
    settings = Settings(
        app_name="Offline AI IDE",
        app_version="0.1.0",
        offline_mode=True,
        host="127.0.0.1",
        port=8000,
        log_level="WARNING",
        db_path=tmp_path / "fs_test.db",
        ollama_base_url="http://127.0.0.1:11434",
        default_provider="ollama",
        cors_origins=["http://127.0.0.1:5173"],
    )
    return create_app(settings)


def test_workspace_crud_search_and_ignored_dirs(tmp_path: Path) -> None:
    workspace = tmp_path / "sample_project"
    workspace.mkdir()
    (workspace / "src").mkdir()
    (workspace / "src" / "app.py").write_text("def greet():\n    return 'hello offline'\n", encoding="utf-8")
    # Create ignored directories that must NOT appear in tree or search.
    for ignored in ("node_modules", ".git", "dist", "build", "__pycache__", ".venv"):
        d = workspace / ignored
        d.mkdir()
        (d / "noise.txt").write_text("hello offline noise\n", encoding="utf-8")

    app = _make_app(tmp_path)
    with TestClient(app) as client:
        # Open workspace
        open_resp = client.post("/api/fs/workspace/open", json={"path": str(workspace)})
        assert open_resp.status_code == 200
        assert open_resp.json()["open"] is True
        assert open_resp.json()["name"] == "sample_project"

        # Tree excludes ignored dirs
        tree_resp = client.get("/api/fs/tree")
        assert tree_resp.status_code == 200
        top_names = [node["name"] for node in tree_resp.json()["tree"]]
        assert top_names == ["src"]

        # Create folder and file
        assert client.post("/api/fs/folder", json={"path": "docs"}).status_code == 200
        create_resp = client.post(
            "/api/fs/file",
            json={"path": "docs/notes.md", "content": "# Notes\nInitial line\n"},
        )
        assert create_resp.status_code == 200
        assert (workspace / "docs" / "notes.md").read_text(encoding="utf-8") == "# Notes\nInitial line\n"

        # Read file
        read_resp = client.get("/api/fs/file", params={"path": "docs/notes.md"})
        assert read_resp.status_code == 200
        read_data = read_resp.json()
        assert read_data["encoding"] == "utf-8"
        mtime = read_data["mtime_ns"]

        # Save file (valid mtime)
        save_resp = client.put(
            "/api/fs/file",
            json={
                "path": "docs/notes.md",
                "content": "# Notes\nUpdated line\n",
                "encoding": "utf-8",
                "expected_mtime_ns": mtime,
            },
        )
        assert save_resp.status_code == 200
        assert (workspace / "docs" / "notes.md").read_text(encoding="utf-8") == "# Notes\nUpdated line\n"
        new_mtime = save_resp.json()["mtime_ns"]

        # External modification detection (simulate disk write behind editor's back)
        time.sleep(0.02)
        (workspace / "docs" / "notes.md").write_text("# Notes\nExternal edit\n", encoding="utf-8")
        conflict_resp = client.put(
            "/api/fs/file",
            json={
                "path": "docs/notes.md",
                "content": "# Notes\nStale save\n",
                "encoding": "utf-8",
                "expected_mtime_ns": new_mtime,
            },
        )
        assert conflict_resp.status_code == 409
        assert conflict_resp.json()["conflict"] is True

        # Force overwrite succeeds
        force_resp = client.put(
            "/api/fs/file",
            json={
                "path": "docs/notes.md",
                "content": "# Notes\nForced save\n",
                "encoding": "utf-8",
                "expected_mtime_ns": new_mtime,
                "force": True,
            },
        )
        assert force_resp.status_code == 200

        # Stat reports exists
        stat_resp = client.post("/api/fs/stat", json={"paths": ["docs/notes.md", "missing.txt"]})
        assert stat_resp.status_code == 200
        assert stat_resp.json()["files"]["docs/notes.md"]["exists"] is True
        assert stat_resp.json()["files"]["missing.txt"]["exists"] is False

        # Search files & content exclude ignored dirs
        file_search = client.get("/api/fs/search/files", params={"q": "noise"})
        assert file_search.status_code == 200
        assert file_search.json()["count"] == 0

        code_search = client.get("/api/fs/search/content", params={"q": "hello offline"})
        assert code_search.status_code == 200
        assert code_search.json()["total_matches"] == 1
        assert code_search.json()["groups"][0]["path"] == "src/app.py"

        # Regex search
        regex_search = client.get(
            "/api/fs/search/content",
            params={"q": r"def\s+greet", "regex": "true"},
        )
        assert regex_search.status_code == 200
        assert regex_search.json()["total_matches"] == 1

        # Rename file & folder
        rename_resp = client.post(
            "/api/fs/rename",
            json={"old_path": "docs/notes.md", "new_path": "docs/readme.md"},
        )
        assert rename_resp.status_code == 200
        assert not (workspace / "docs" / "notes.md").exists()
        assert (workspace / "docs" / "readme.md").exists()

        rename_dir = client.post(
            "/api/fs/rename",
            json={"old_path": "docs", "new_path": "documentation"},
        )
        assert rename_dir.status_code == 200
        assert (workspace / "documentation" / "readme.md").exists()

        # Delete requires confirm=True
        unconfirmed = client.request(
            "DELETE",
            "/api/fs/entry",
            json={"path": "documentation/readme.md", "confirm": False},
        )
        assert unconfirmed.status_code == 400
        assert (workspace / "documentation" / "readme.md").exists()

        confirmed = client.request(
            "DELETE",
            "/api/fs/entry",
            json={"path": "documentation", "confirm": True},
        )
        assert confirmed.status_code == 200
        assert not (workspace / "documentation").exists()


def test_encodings_and_binary_rejection(tmp_path: Path) -> None:
    workspace = tmp_path / "enc_proj"
    workspace.mkdir()
    (workspace / "bom.txt").write_bytes(codecs.BOM_UTF8 + "hello bom".encode("utf-8"))
    (workspace / "utf16.txt").write_bytes(codecs.BOM_UTF16_LE + "hello utf16".encode("utf-16-le"))
    (workspace / "latin1.txt").write_bytes("café".encode("latin-1"))
    (workspace / "bin.dat").write_bytes(b"\x89PNG\x00\x01\x02\x03")

    app = _make_app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/fs/workspace/open", json={"path": str(workspace)})

        assert client.get("/api/fs/file", params={"path": "bom.txt"}).json()["encoding"] == "utf-8-sig"
        assert client.get("/api/fs/file", params={"path": "utf16.txt"}).json()["encoding"] == "utf-16-le"
        lat = client.get("/api/fs/file", params={"path": "latin1.txt"}).json()
        assert lat["encoding"] == "latin-1"
        assert lat["content"] == "café"

        bin_resp = client.get("/api/fs/file", params={"path": "bin.dat"})
        assert bin_resp.status_code == 400
        assert "binary" in bin_resp.json()["detail"].lower()


def test_security_prevents_traversal_and_outside_access(tmp_path: Path) -> None:
    outside = tmp_path / "secret.txt"
    outside.write_text("top secret", encoding="utf-8")
    workspace = tmp_path / "safe_ws"
    workspace.mkdir()
    (workspace / "ok.txt").write_text("safe", encoding="utf-8")

    app = _make_app(tmp_path)
    with TestClient(app) as client:
        client.post("/api/fs/workspace/open", json={"path": str(workspace)})

        # Traversal attempts must all return 403
        for bad_path in ("../secret.txt", "sub/../../secret.txt", str(outside), "C:\\Windows\\win.ini"):
            r_read = client.get("/api/fs/file", params={"path": bad_path})
            assert r_read.status_code == 403, f"Expected 403 for {bad_path}, got {r_read.status_code}"
            r_write = client.put("/api/fs/file", json={"path": bad_path, "content": "pwn"})
            assert r_write.status_code == 403
            r_del = client.request("DELETE", "/api/fs/entry", json={"path": bad_path, "confirm": True})
            assert r_del.status_code == 403

        assert outside.read_text(encoding="utf-8") == "top secret"

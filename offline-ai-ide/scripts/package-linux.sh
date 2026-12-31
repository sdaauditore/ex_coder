#!/usr/bin/env bash
# Packages Offline AI IDE for Linux (AppImage, .deb, .rpm) using Tauri 2.
# Does NOT bundle LLM weights; Ollama and models are installed separately.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
BACKEND_DIR="$ROOT/backend"
FRONTEND_DIR="$ROOT/frontend"
TAURI_DIR="$ROOT/src-tauri"
BIN_DIR="$TAURI_DIR/binaries"
VENV_PY="$BACKEND_DIR/.venv/bin/python"

echo "==> Checking prerequisites..."
for cmd in rustc cargo npm; do
  if ! command -v "$cmd" >/dev/null 2>&1; then
    echo "ERROR: Missing required tool: $cmd" >&2
    exit 1
  fi
done
if [ ! -x "$VENV_PY" ]; then
  echo "ERROR: Backend venv python not found at $VENV_PY" >&2
  exit 1
fi

echo "==> Generating application icons..."
"$VENV_PY" "$ROOT/scripts/generate_icons.py"

echo "==> Ensuring PyInstaller is installed in backend venv..."
"$VENV_PY" -m pip show pyinstaller >/dev/null 2>&1 || "$VENV_PY" -m pip install pyinstaller

echo "==> Building standalone backend sidecar (no LLM weights bundled)..."
(cd "$BACKEND_DIR" && "$VENV_PY" -m PyInstaller --noconfirm --clean offline_ai_ide_backend.spec)

mkdir -p "$BIN_DIR"
TARGET_TRIPLE="$(rustc -vV | awk '/^host:/ {print $2}')"
cp -f "$BACKEND_DIR/dist/offline-ai-ide-backend" "$BIN_DIR/offline-ai-ide-backend-$TARGET_TRIPLE"
chmod +x "$BIN_DIR/offline-ai-ide-backend-$TARGET_TRIPLE"

echo "==> Building frontend production bundle for Tauri..."
(cd "$FRONTEND_DIR" && VITE_API_BASE_URL="http://127.0.0.1:8000" npm run build)

if ! command -v cargo-tauri >/dev/null 2>&1; then
  cargo install tauri-cli --version "^2" --locked
fi

echo "==> Building Linux packages (AppImage, .deb, .rpm) via Tauri 2..."
(cd "$TAURI_DIR" && cargo tauri build --config tauri.linux.conf.json)

echo ""
echo "==> Packaging complete!"
echo "Packages: $TAURI_DIR/target/release/bundle/{appimage,deb,rpm}/"
echo "Note: Ollama and LLM weights are NOT bundled. Install Ollama separately:"
echo "  curl -fsSL https://ollama.com/install.sh | sh"
echo "  ollama pull qwen2.5-coder:7b"

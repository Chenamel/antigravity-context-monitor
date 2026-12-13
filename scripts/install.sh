#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PLUGIN_DIR="${1:-${ANTIGRAVITY_PLUGIN_DIR:-${HOME}/.gemini/config/plugins/context-monitor}}"

mkdir -p "${PLUGIN_DIR}/assets" "${PLUGIN_DIR}/context_monitor"

cp -f "${REPO_ROOT}/plugin.json" "${PLUGIN_DIR}/plugin.json"
cp -f "${REPO_ROOT}/server.py" "${PLUGIN_DIR}/server.py"
cp -f "${REPO_ROOT}/app.html" "${PLUGIN_DIR}/app.html"
cp -f "${REPO_ROOT}/assets/logo.svg" "${PLUGIN_DIR}/assets/logo.svg"
cp -f "${REPO_ROOT}/context_monitor/"*.py "${PLUGIN_DIR}/context_monitor/"

PYTHON_CMD="python3"
if ! command -v "${PYTHON_CMD}" >/dev/null 2>&1; then
  if command -v python >/dev/null 2>&1; then
    PYTHON_CMD="python"
  else
    echo "Warning: Python 3 not found on PATH. Install Python 3.10+ and update mcp_config.json." >&2
  fi
fi

cat > "${PLUGIN_DIR}/mcp_config.json" <<EOF
{
  "mcpServers": {
    "monitor": {
      "command": "${PYTHON_CMD}",
      "args": ["-u", "\${PLUGIN_ROOT}/server.py"]
    }
  }
}
EOF

echo "Installed Antigravity Context Monitor to: ${PLUGIN_DIR}"
echo "Python command configured: ${PYTHON_CMD}"
echo "Next: Open Antigravity -> Side Pane '+' -> Context Monitor (no restart needed)."

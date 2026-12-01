#!/usr/bin/env python3
"""Package a lean, ready-to-install release ZIP for Antigravity Context Monitor."""

import json
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_JSON = REPO_ROOT / "plugin.json"

INCLUDE_FILES = [
    "plugin.json",
    "mcp_config.json",
    "server.py",
    "app.html",
    "assets/logo.svg",
    "scripts/install.ps1",
    "scripts/install.sh",
    "README.md",
    "README.zh-CN.md",
    "LICENSE",
]


def main() -> None:
    meta = json.loads(PLUGIN_JSON.read_text(encoding="utf-8"))
    version = meta["version"]
    pkg_name = f"antigravity-context-monitor-v{version}"
    dist_dir = REPO_ROOT / "dist"
    dist_dir.mkdir(parents=True, exist_ok=True)
    zip_path = dist_dir / f"{pkg_name}.zip"

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in INCLUDE_FILES:
            src = REPO_ROOT / rel
            if not src.exists():
                raise FileNotFoundError(f"Missing release file: {src}")
            zf.write(src, arcname=f"{pkg_name}/{rel}")

    print(f"Packaged: {zip_path} ({zip_path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()

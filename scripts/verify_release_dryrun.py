#!/usr/bin/env python3
"""Isolated release package dry-run & live stdio MCP end-to-end verification."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def _rpc(proc: subprocess.Popen, req: dict) -> dict:
    assert proc.stdin and proc.stdout
    proc.stdin.write(json.dumps(req) + "\n")
    proc.stdin.flush()
    line = proc.stdout.readline()
    assert line, f"EOF while waiting for response to {req.get('method')}"
    return json.loads(line)


def main() -> None:
    # 1. Build release ZIP
    subprocess.check_call([sys.executable, str(REPO_ROOT / "scripts" / "package_release.py")], cwd=REPO_ROOT)
    meta = json.loads((REPO_ROOT / "plugin.json").read_text(encoding="utf-8"))
    version = meta["version"]
    zip_path = REPO_ROOT / "dist" / f"antigravity-context-monitor-v{version}.zip"
    assert zip_path.is_file(), f"Missing release ZIP: {zip_path}"

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        extract_dir = tmp / "extracted"
        install_dir = tmp / "isolated_plugin"
        fake_ag = tmp / "fake_ag"

        # 2. Extract ZIP cleanly
        with zipfile.ZipFile(zip_path, "r") as zf:
            zf.extractall(extract_dir)
        pkg_root = extract_dir / f"antigravity-context-monitor-v{version}"
        assert (pkg_root / "server.py").is_file()
        assert (pkg_root / "app.html").is_file()
        assert (pkg_root / "context_monitor" / "collector.py").is_file()

        # 3. Simulate install into ISOLATED directory (never touches ~/.gemini/config/plugins!)
        if os.name == "nt":
            subprocess.check_call(
                [
                    "powershell",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(pkg_root / "scripts" / "install.ps1"),
                    "-TargetDir",
                    str(install_dir),
                ]
            )
        else:
            subprocess.check_call(["bash", str(pkg_root / "scripts" / "install.sh"), str(install_dir)])

        assert (install_dir / "server.py").is_file()
        assert (install_dir / "app.html").is_file()
        assert (install_dir / "context_monitor" / "protocol.py").is_file()
        assert (install_dir / "mcp_config.json").is_file()

        # 4. Seed isolated synthetic transcript
        tpath = fake_ag / "brain" / "dryrun-cid-1234" / ".system_generated" / "logs" / "transcript.jsonl"
        tpath.parent.mkdir(parents=True, exist_ok=True)
        tpath.write_bytes(
            b"".join(
                (json.dumps(x) + "\n").encode("utf-8")
                for x in [
                    {"type": "USER_INPUT", "content": "Dry-run E2E check"},
                    {
                        "type": "PLANNER_RESPONSE",
                        "model": "claude-sonnet-4-6",
                        "input_tokens": 1500,
                        "cache_read_tokens": 18500,
                        "output_tokens": 320,
                    },
                ]
            )
        )

        # 5. Spawn real stdio MCP server from isolated install_dir
        env = os.environ.copy()
        env["ANTIGRAVITY_APP_DATA_DIR"] = str(fake_ag)
        env["ANTIGRAVITY_DISABLE_LS"] = "1"

        proc = subprocess.Popen(
            [sys.executable, "-u", str(install_dir / "server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            env=env,
            cwd=str(install_dir),
        )
        try:
            r_init = _rpc(proc, {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
            assert r_init["result"]["serverInfo"]["version"] == version

            proc.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
            proc.stdin.flush()

            r_res = _rpc(proc, {"jsonrpc": "2.0", "id": 2, "method": "resources/list"})
            uri = r_res["result"]["resources"][0]["uri"]

            r_read = _rpc(proc, {"jsonrpc": "2.0", "id": 3, "method": "resources/read", "params": {"uri": uri}})
            html = r_read["result"]["contents"][0]["text"]
            assert "<!DOCTYPE html>" in html and len(html.encode("utf-8")) <= 50_000

            r_tools = _rpc(proc, {"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
            assert len(r_tools["result"]["tools"]) == 2

            r_full = _rpc(
                proc,
                {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "get_context_stats", "arguments": {}}},
            )
            sc = r_full["result"]["structuredContent"]
            assert sc["notModified"] is False
            assert sc["active"]["currentContextTokens"] == 20000
            rev = sc["revision"]

            r_hb = _rpc(
                proc,
                {
                    "jsonrpc": "2.0",
                    "id": 6,
                    "method": "tools/call",
                    "params": {"name": "get_context_stats", "arguments": {"known_revision": rev}},
                },
            )
            assert r_hb["result"]["structuredContent"]["notModified"] is True

            r_fr = _rpc(
                proc,
                {
                    "jsonrpc": "2.0",
                    "id": 7,
                    "method": "tools/call",
                    "params": {"name": "get_context_stats", "arguments": {"known_revision": rev, "force_refresh": True}},
                },
            )
            assert r_fr["result"]["structuredContent"]["notModified"] is False
            assert r_fr["result"]["structuredContent"]["active"]["currentContextTokens"] == 20000

            print(
                f"DRY-RUN PASS: v{version} ZIP ({zip_path.stat().st_size:,} B) -> isolated install -> "
                f"full stdio MCP lifecycle (init/res/tools/full/notModified/force_refresh) verified!"
            )
        finally:
            if proc.stdin:
                proc.stdin.close()
            proc.wait(timeout=5)
            stderr_out = proc.stderr.read() if proc.stderr else ""
            assert proc.returncode == 0, f"Server exited with {proc.returncode}: {stderr_out}"


if __name__ == "__main__":
    main()

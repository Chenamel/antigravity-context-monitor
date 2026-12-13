"""MCP JSON-RPC 2.0 protocol router and stdio transport loop."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from .collector import TelemetryCollector
from .models import APP_URI, SERVER_VERSION

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
APP_HTML_PATH = PLUGIN_ROOT / "app.html"

_HTML_CACHE: dict[str, Any] = {"mtime_ns": -1, "size": -1, "text": ""}


def read_app_html(html_path: Path = APP_HTML_PATH) -> str:
    """Read app.html with (mtime_ns, size) in-memory caching."""
    try:
        st = html_path.stat()
        if st.st_mtime_ns == _HTML_CACHE["mtime_ns"] and st.st_size == _HTML_CACHE["size"]:
            return _HTML_CACHE["text"]
        text = html_path.read_text(encoding="utf-8")
        _HTML_CACHE["mtime_ns"] = st.st_mtime_ns
        _HTML_CACHE["size"] = st.st_size
        _HTML_CACHE["text"] = text
        return text
    except OSError:
        return "<html><body>Missing app.html</body></html>"


def _extract_meta_cid(params: dict[str, Any]) -> str | None:
    meta = params.get("_meta")
    if not isinstance(meta, dict):
        return None
    for key in ("conversationId", "conversation_id", "trajectoryId"):
        val = meta.get(key)
        if isinstance(val, str) and val:
            return val
    return None


def make_tool_result(stats: dict[str, Any]) -> dict[str, Any]:
    if stats.get("notModified"):
        return {
            "content": [{"type": "text", "text": "unchanged"}],
            "structuredContent": stats,
        }
    active = stats.get("active")
    if active:
        name = active["title"] or active["fallbackId"]
        summary = (
            f"{name} [{active['modelLabel']}]: "
            f"{active['currentContextTokens']:,} / {active['compactThreshold']:,} "
            f"(window {active['windowTokens']:,}, cache_hit={active['cacheHitRate']}%)."
        )
    else:
        summary = "No Antigravity conversation transcripts found yet."
    return {
        "content": [{"type": "text", "text": summary}],
        "structuredContent": stats,
    }


def handle_request(
    msg: dict[str, Any],
    collector: TelemetryCollector,
    html_path: Path = APP_HTML_PATH,
) -> dict[str, Any] | None:
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    if method == "initialize":
        proto = params.get("protocolVersion") or "2025-03-26"
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": proto,
                "capabilities": {"tools": {}, "resources": {}},
                "serverInfo": {"name": "context-monitor", "version": SERVER_VERSION},
            },
        }

    if method == "notifications/initialized":
        return None

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "resources/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "resources": [
                    {
                        "uri": APP_URI,
                        "name": "Context Telemetry",
                        "description": "Real-time Antigravity context telemetry monitor",
                        "mimeType": "text/html;profile=mcp-app",
                        "_meta": {"ui": {"prefersBorder": False}},
                    }
                ]
            },
        }

    if method == "resources/read":
        uri = params.get("uri")
        if uri != APP_URI:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32602, "message": f"Unknown resource: {uri}"},
            }
        html = read_app_html(html_path)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "contents": [
                    {"uri": APP_URI, "mimeType": "text/html;profile=mcp-app", "text": html}
                ]
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "tools": [
                    {
                        "name": "open_context_monitor",
                        "title": "Context Monitor",
                        "description": "Open the Antigravity context telemetry monitor.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "conversation_id": {
                                    "type": "string",
                                    "description": "Optional conversation ID to inspect (defaults to active).",
                                },
                                "chart_range": {
                                    "type": "string",
                                    "description": "Optional chart range: auto, cycle, 50, 150, or all.",
                                },
                                "known_revision": {
                                    "type": "string",
                                    "description": "Optional last-seen revision for ultra-compact notModified heartbeat.",
                                },
                            },
                        },
                        "_meta": {
                            "ui": {"resourceUri": APP_URI},
                            "com.google.antigravity/ui": {
                                "entrypoints": [
                                    {"type": "aux_pane", "title": "Context Monitor"},
                                    {"type": "global", "title": "Context Monitor"},
                                ]
                            },
                        },
                    },
                    {
                        "name": "get_context_stats",
                        "title": "Get Context Stats",
                        "description": "Fetch latest context telemetry stats.",
                        "inputSchema": {
                            "type": "object",
                            "properties": {
                                "conversation_id": {
                                    "type": "string",
                                    "description": "Optional conversation ID to inspect.",
                                },
                                "chart_range": {
                                    "type": "string",
                                    "description": "Optional chart range: auto, cycle, 50, 150, or all.",
                                },
                                "force_refresh": {
                                    "type": "boolean",
                                    "description": "Bypass local LS metadata and quota caches.",
                                },
                                "known_revision": {
                                    "type": "string",
                                    "description": "Optional last-seen revision for ultra-compact notModified heartbeat.",
                                },
                            },
                        },
                        "_meta": {"ui": {"visibility": ["app"]}},
                    },
                ]
            },
        }

    if method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        cid = args.get("conversation_id") or _extract_meta_cid(params)
        chart_range = args.get("chart_range") or "auto"
        force_refresh = bool(args.get("force_refresh", False))
        known_revision = args.get("known_revision") or None
        if name in ("open_context_monitor", "get_context_stats"):
            stats = collector.collect_stats(
                conversation_id=cid,
                chart_range=chart_range,
                force_refresh=force_refresh,
                known_revision=known_revision,
            )
            return {"jsonrpc": "2.0", "id": req_id, "result": make_tool_result(stats)}
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Unknown tool: {name}"},
        }

    if req_id is not None:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    return None


def run_stdio_server(collector: TelemetryCollector | None = None) -> None:
    active_collector = collector or TelemetryCollector()
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8", errors="replace")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", newline="\n", errors="replace")

    try:
        for raw in sys.stdin:
            line = raw.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(msg, dict):
                continue
            try:
                resp = handle_request(msg, active_collector)
            except Exception as exc:
                req_id = msg.get("id")
                resp = (
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32603, "message": f"Internal error: {exc}"},
                    }
                    if req_id is not None
                    else None
                )
            if resp is not None:
                sys.stdout.write(json.dumps(resp, ensure_ascii=False, separators=(",", ":")) + "\n")
                sys.stdout.flush()
    finally:
        active_collector.refresher.stop()

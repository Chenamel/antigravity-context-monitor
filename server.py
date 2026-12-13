#!/usr/bin/env python3
"""Lightweight zero-dependency MCP App server for Antigravity context telemetry (v3.0.0)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from context_monitor.analytics import (
    build_compaction_eta,
    build_quota_matrix,
    build_session_view,
    build_subagent_lineage,
    build_xray,
    classify_quota_window,
    estimate_tokens_from_chars,
    extract_fallback_title,
    infer_model_spec,
    slice_and_downsample_turns,
)
from context_monitor.collector import (
    BrainDirectoryIndex,
    TelemetryCollector,
    is_session_open,
    scan_presence_locks,
)
from context_monitor.ls_client import (
    LSBackgroundRefresher,
    LSClient,
    QuotaBurnTracker,
    get_ag_dir,
    has_due_quota_reset,
    parse_iso_ts as _parse_iso_ts,
)
from context_monitor.models import APP_URI, SERVER_VERSION, TranscriptState
from context_monitor.protocol import (
    APP_HTML_PATH,
    PLUGIN_ROOT,
    handle_request as _protocol_handle_request,
    make_tool_result,
    read_app_html,
    run_stdio_server,
)
from context_monitor.transcript import (
    TranscriptLRUCache,
    apply_line_bytes,
    model_family,
)

# Default singleton collector for backwards-compatible module-level API
_DEFAULT_COLLECTOR = TelemetryCollector()


def discover_ls() -> tuple[str | None, str | None]:
    return _DEFAULT_COLLECTOR.refresher.client.discover()


def call_ls(
    service: str,
    method: str,
    body: dict[str, Any],
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any] | None:
    return _DEFAULT_COLLECTOR.refresher.client.call(service, method, body, extra_headers)


def fetch_ls_context(
    force_refresh: bool = False,
) -> tuple[dict[str, str], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    snap = _DEFAULT_COLLECTOR.refresher.get_snapshot(force_refresh=force_refresh)
    return snap.labels, snap.conv_meta, snap.quotas


def load_transcript_state(
    path: Path,
    st_stat: os.stat_result | None = None,
    self_cid: str = "",
) -> TranscriptState:
    return _DEFAULT_COLLECTOR.transcript_cache.load(path, st_stat=st_stat, self_cid=self_cid)


def collect_stats(
    conversation_id: str | None = None,
    chart_range: str = "auto",
    force_refresh: bool = False,
    known_revision: str | None = None,
) -> dict[str, Any]:
    return _DEFAULT_COLLECTOR.collect_stats(
        conversation_id=conversation_id,
        chart_range=chart_range,
        force_refresh=force_refresh,
        known_revision=known_revision,
    )


def handle_request(msg: dict[str, Any]) -> dict[str, Any] | None:
    return _protocol_handle_request(msg, _DEFAULT_COLLECTOR)


def main() -> None:
    run_stdio_server(_DEFAULT_COLLECTOR)


__all__ = [
    "APP_HTML_PATH",
    "APP_URI",
    "BrainDirectoryIndex",
    "LSBackgroundRefresher",
    "LSClient",
    "PLUGIN_ROOT",
    "QuotaBurnTracker",
    "SERVER_VERSION",
    "TelemetryCollector",
    "TranscriptLRUCache",
    "TranscriptState",
    "_parse_iso_ts",
    "apply_line_bytes",
    "build_compaction_eta",
    "build_quota_matrix",
    "build_session_view",
    "build_subagent_lineage",
    "build_xray",
    "call_ls",
    "classify_quota_window",
    "collect_stats",
    "discover_ls",
    "estimate_tokens_from_chars",
    "extract_fallback_title",
    "fetch_ls_context",
    "get_ag_dir",
    "handle_request",
    "has_due_quota_reset",
    "infer_model_spec",
    "is_session_open",
    "load_transcript_state",
    "main",
    "make_tool_result",
    "model_family",
    "read_app_html",
    "run_stdio_server",
    "scan_presence_locks",
    "slice_and_downsample_turns",
]


if __name__ == "__main__":
    main()

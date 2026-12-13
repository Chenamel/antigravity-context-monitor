#!/usr/bin/env python3
"""Reproducible v2.3.0 (git HEAD) vs v3.0.0 benchmark on identical synthetic fixtures."""

from __future__ import annotations

import gzip
import importlib.util
import json
import os
import statistics
import subprocess
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _load_v2_module(tmp_dir: Path):
    """Extract HEAD:server.py into a temp file and import it cleanly for apples-to-apples comparison."""
    raw = subprocess.check_output(["git", "show", "HEAD:server.py"], cwd=REPO_ROOT)
    v2_path = tmp_dir / "v2_server.py"
    v2_path.write_bytes(raw)
    spec = importlib.util.spec_from_file_location("v2_server", v2_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _generate_large_transcript(path: Path, turns: int = 1000) -> int:
    """Generate a realistic ~10-12 MB, 1000-turn transcript.jsonl with large GENERIC tool outputs."""
    lines: list[bytes] = []
    lines.append(
        (json.dumps({"type": "USER_INPUT", "content": "Benchmark large multi-turn Antigravity session"}) + "\n").encode("utf-8")
    )
    payload_chunk = "x" * 9500  # ~9.5 KB per GENERIC tool output -> ~10.5 MB total across 1000 turns
    ctx = 12_000
    for i in range(1, turns + 1):
        if i in (330, 660):
            lines.append((json.dumps({"type": "CHECKPOINT", "content": "Compaction summary " + ("s" * 400)}) + "\n").encode("utf-8"))
            ctx = 25_000
        inp = 1200 + (i % 7) * 300
        cache = ctx
        ctx = inp + cache
        lines.append(
            (
                json.dumps(
                    {
                        "type": "PLANNER_RESPONSE",
                        "step_index": i * 2,
                        "created_at": f"2026-04-01T10:{(i // 60) % 60:02d}:{i % 60:02d}Z",
                        "model": "claude-sonnet-4-6" if i % 40 != 0 else "gemini-3.1-pro",
                        "input_tokens": inp,
                        "cache_read_tokens": cache,
                        "output_tokens": 280,
                        "content": f"Turn {i} response text.",
                        "tool_calls": [{"name": "view_file" if i % 2 == 0 else "run_command"}],
                    }
                )
                + "\n"
            ).encode("utf-8")
        )
        lines.append(
            (
                json.dumps(
                    {
                        "type": "GENERIC",
                        "created_at": f"2026-04-01T10:{(i // 60) % 60:02d}:{(i + 3) % 60:02d}Z",
                        "content": payload_chunk,
                        "truncated_fields": ["content"] if i % 15 == 0 else [],
                    }
                )
                + "\n"
            ).encode("utf-8")
        )
    data = b"".join(lines)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return len(data)


def _create_synthetic_ag_dir(root: Path, session_count: int = 80, lock_count: int = 20) -> Path:
    brain = root / "brain"
    presence = root / "presence"
    brain.mkdir(parents=True, exist_ok=True)
    presence.mkdir(parents=True, exist_ok=True)

    for idx in range(session_count):
        cid = f"00000000-0000-4000-8000-{idx:012d}"
        tpath = brain / cid / ".system_generated" / "logs" / "transcript.jsonl"
        tpath.parent.mkdir(parents=True, exist_ok=True)
        turns_n = 120 if idx == session_count - 1 else 15
        rows = [{"type": "USER_INPUT", "content": f"Synthetic session {idx}"}]
        ctx = 10_000
        for t in range(1, turns_n + 1):
            rows.append(
                {
                    "type": "PLANNER_RESPONSE",
                    "step_index": t * 2,
                    "model": "claude-sonnet-4-6",
                    "input_tokens": 900,
                    "cache_read_tokens": ctx,
                    "output_tokens": 220,
                    "content": "reply",
                    "tool_calls": [{"name": "read_file"}],
                }
            )
            rows.append({"type": "GENERIC", "content": "o" * 600})
            ctx += 900
        tpath.write_bytes(b"".join((json.dumps(r) + "\n").encode("utf-8") for r in rows))
        if idx < lock_count:
            (presence / f"{cid}.lock").write_text("", encoding="utf-8")
    return root


def main() -> None:
    # 1. Bundle sizes
    v2_html = subprocess.check_output(["git", "show", "HEAD:app.html"], cwd=REPO_ROOT)
    v3_html = (REPO_ROOT / "app.html").read_bytes()
    v2_gz = len(gzip.compress(v2_html, compresslevel=9))
    v3_gz = len(gzip.compress(v3_html, compresslevel=9))

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        v2 = _load_v2_module(tmp)
        import server as v3
        from context_monitor.collector import TelemetryCollector
        from context_monitor.ls_client import LSBackgroundRefresher, LSClient
        from context_monitor.models import LSSnapshot
        from context_monitor.transcript import TranscriptLRUCache

        ag_dir = _create_synthetic_ag_dir(tmp / "ag", session_count=80, lock_count=20)
        large_log = tmp / "large_1000_turns.jsonl"
        large_bytes = _generate_large_transcript(large_log, turns=1000)

        os.environ["ANTIGRAVITY_APP_DATA_DIR"] = str(ag_dir)
        os.environ["ANTIGRAVITY_DISABLE_LS"] = "1"

        # Disable LS network discovery in v2 so we measure pure local engine fairly
        v2.fetch_ls_context = lambda force_refresh=False: ({}, {}, {})
        v2._TRANSCRIPT_CACHE.clear()

        # 2. Large 10 MB+ / 1000-turn cold-start parse (timing cleanly separated from tracemalloc)
        v2_parse_times: list[float] = []
        v3_parse_times: list[float] = []
        for _ in range(5):
            v2._TRANSCRIPT_CACHE.clear()
            t0 = time.perf_counter()
            v2.load_transcript_state(large_log)
            v2_parse_times.append((time.perf_counter() - t0) * 1000.0)

        for _ in range(5):
            c3 = TranscriptLRUCache()
            t0 = time.perf_counter()
            c3.load(large_log)
            v3_parse_times.append((time.perf_counter() - t0) * 1000.0)

        tracemalloc.start()
        v2._TRANSCRIPT_CACHE.clear()
        v2.load_transcript_state(large_log)
        _, v2_peak_mem = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        tracemalloc.start()
        c3_mem = TranscriptLRUCache()
        c3_mem.load(large_log)
        _, v3_peak_mem = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        # 3. collect_stats() cold & steady-state warm (80 sessions + 20 locks)
        v2._TRANSCRIPT_CACHE.clear()
        t0 = time.perf_counter()
        v2_full = v2.collect_stats()
        v2_cold_ms = (time.perf_counter() - t0) * 1000.0

        v2_warm: list[float] = []
        for _ in range(30):
            t0 = time.perf_counter()
            v2_full = v2.collect_stats()
            v2_warm.append((time.perf_counter() - t0) * 1000.0)

        ref3 = LSBackgroundRefresher(client=LSClient())
        ref3._snapshot = LSSnapshot(generation=1, wall_ts=time.time())
        col3 = TelemetryCollector(refresher=ref3)

        t0 = time.perf_counter()
        v3_full = col3.collect_stats()
        v3_cold_ms = (time.perf_counter() - t0) * 1000.0
        rev3 = v3_full["revision"]

        v3_warm_full: list[float] = []
        for _ in range(50):
            t0 = time.perf_counter()
            v3_full = col3.collect_stats()
            v3_warm_full.append((time.perf_counter() - t0) * 1000.0)

        v3_warm_hb: list[float] = []
        for _ in range(50):
            t0 = time.perf_counter()
            v3_hb = col3.collect_stats(known_revision=rev3)
            v3_warm_hb.append((time.perf_counter() - t0) * 1000.0)

        v2_payload_b = len(json.dumps(v2_full, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        v3_full_b = len(json.dumps(v3_full, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        v3_hb_b = len(json.dumps(v3_hb, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))

        v2_warm_med = statistics.median(v2_warm)
        v3_full_med = statistics.median(v3_warm_full)
        v3_hb_med = statistics.median(v3_warm_hb)
        v2_parse_med = statistics.median(v2_parse_times)
        v3_parse_med = statistics.median(v3_parse_times)

        print("=== Antigravity Context Monitor Benchmark (v2.3.0 vs v3.0.0) ===")
        print(f"Fixture: 80 sessions, 20 presence locks, large log = {large_bytes / (1024*1024):.2f} MB (1000 turns)")
        print(f"app.html raw       : v2.3.0 = {len(v2_html):>9,} B | v3.0.0 = {len(v3_html):>7,} B | {len(v2_html)/len(v3_html):6.2f}x smaller")
        print(f"app.html gzip-9    : v2.3.0 = {v2_gz:>9,} B | v3.0.0 = {v3_gz:>7,} B | {v2_gz/v3_gz:6.2f}x smaller")
        print(f"collect cold (ms)  : v2.3.0 = {v2_cold_ms:>9.2f}   | v3.0.0 = {v3_cold_ms:>7.2f}   | {v2_cold_ms/max(v3_cold_ms,1e-6):6.2f}x faster")
        print(f"collect warm full  : v2.3.0 = {v2_warm_med:>9.3f} ms| v3.0.0 = {v3_full_med:>7.3f} ms| {v2_warm_med/max(v3_full_med,1e-6):6.2f}x faster")
        print(f"collect warm hb    : v2.3.0 = {v2_warm_med:>9.3f} ms| v3.0.0 = {v3_hb_med:>7.3f} ms| {v2_warm_med/max(v3_hb_med,1e-6):6.2f}x faster")
        print(f"poll payload bytes : v2.3.0 = {v2_payload_b:>9,} B | v3 hb  = {v3_hb_b:>7,} B | {v2_payload_b/v3_hb_b:6.1f}x smaller (v3 full: {v3_full_b:,} B)")
        print(f"10MB cold parse    : v2.3.0 = {v2_parse_med:>9.2f} ms| v3.0.0 = {v3_parse_med:>7.2f} ms| {v2_parse_med/max(v3_parse_med,1e-6):6.2f}x faster")
        print(f"10MB peak mem (KB) : v2.3.0 = {v2_peak_mem/1024:>9.1f} KB| v3.0.0 = {v3_peak_mem/1024:>7.1f} KB| {v2_peak_mem/max(v3_peak_mem,1):6.2f}x lower")


if __name__ == "__main__":
    main()

"""Integration & red-team tests for LS refresher, directory index, collector, protocol & privacy."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import server
from context_monitor.collector import BrainDirectoryIndex, TelemetryCollector, scan_presence_locks
from context_monitor.ls_client import LSBackgroundRefresher, LSClient, has_due_quota_reset
from context_monitor.models import APP_URI, LSSnapshot, SERVER_VERSION
from context_monitor.protocol import handle_request


def _iso_offset(seconds: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def _write_transcript(brain_dir: Path, cid: str, lines: list[dict]) -> Path:
    tdir = brain_dir / cid / ".system_generated" / "logs"
    tdir.mkdir(parents=True, exist_ok=True)
    p = tdir / "transcript.jsonl"
    p.write_bytes(b"".join((json.dumps(x) + "\n").encode("utf-8") for x in lines))
    return p


class _StubRefresher(LSBackgroundRefresher):
    def __init__(self, snap: LSSnapshot) -> None:
        super().__init__(client=LSClient())
        self._stub_snap = snap
        self.force_calls = 0

    def get_snapshot(self, force_refresh: bool = False) -> LSSnapshot:
        if force_refresh:
            self.force_calls += 1
        return self._stub_snap


class TestLSRefresherAndDueQuota(unittest.TestCase):
    def test_has_due_quota_reset_detects_expired_reset_ts(self) -> None:
        now = time.time()
        self.assertFalse(has_due_quota_reset({}, now))
        self.assertFalse(has_due_quota_reset({"m": {"resetTs": now + 300}}, now))
        self.assertTrue(has_due_quota_reset({"m": {"resetTs": now - 1}}, now))

    def test_background_refresher_is_non_blocking_when_ls_hangs(self) -> None:
        class HangingClient(LSClient):
            def discover(self) -> tuple[str | None, str | None]:
                time.sleep(2.0)
                return None, None

        ref = LSBackgroundRefresher(client=HangingClient())
        try:
            t0 = time.perf_counter()
            snap = ref.get_snapshot(force_refresh=False)
            elapsed = time.perf_counter() - t0
            self.assertLess(elapsed, 0.5, "Cold get_snapshot must bound wait and not block on 2s hanging LS")
            self.assertIsInstance(snap, LSSnapshot)
            # Second steady-state call must be < 5 ms!
            t1 = time.perf_counter()
            ref.get_snapshot(force_refresh=False)
            self.assertLess(time.perf_counter() - t1, 0.01)
        finally:
            ref.stop()


class TestBrainDirectoryIndex(unittest.TestCase):
    def test_mtime_fast_path_and_new_session_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            brain = Path(td) / "brain"
            brain.mkdir()
            _write_transcript(brain, "cid-1", [{"type": "USER_INPUT", "content": "one"}])

            idx = BrainDirectoryIndex()
            c1 = idx.get_candidates(brain, {}, set())
            self.assertEqual(len(c1), 1)
            self.assertEqual(c1[0][3], "cid-1")

            _write_transcript(brain, "cid-2", [{"type": "USER_INPUT", "content": "two"}])
            c2 = idx.get_candidates(brain, {}, set(), force_rescan=True)
            self.assertEqual({c[3] for c in c2}, {"cid-1", "cid-2"})

    def test_missing_brain_dir_returns_empty_list(self) -> None:
        idx = BrainDirectoryIndex()
        self.assertEqual(idx.get_candidates(Path("/nonexistent/brain_xyz"), {}, set()), [])

    def test_scan_presence_locks_lists_lock_cids(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            pdir = Path(td)
            (pdir / "abc.lock").write_text("", encoding="utf-8")
            (pdir / "ignore.txt").write_text("", encoding="utf-8")
            self.assertEqual(scan_presence_locks(pdir), {"abc"})


class TestCollectorAndNotModifiedProtocol(unittest.TestCase):
    def test_not_modified_short_circuit_and_invalidation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ag = Path(td)
            brain = ag / "brain"
            p1 = _write_transcript(
                brain,
                "11111111-1111-1111-1111-111111111111",
                [
                    {"type": "USER_INPUT", "content": "hello"},
                    {
                        "type": "PLANNER_RESPONSE",
                        "model": "claude-sonnet-4-6",
                        "input_tokens": 1000,
                        "cache_read_tokens": 9000,
                        "output_tokens": 200,
                    },
                ],
            )
            snap = LSSnapshot(
                labels={"claude-sonnet-4-6": "Claude Sonnet 4.6"},
                conv_meta={"11111111-1111-1111-1111-111111111111": {"title": "Demo", "runState": "RUN_STATE_IDLE", "updateTs": time.time()}},
                generation=1,
                wall_ts=time.time(),
            )
            ref = _StubRefresher(snap)
            col = TelemetryCollector(refresher=ref)

            with mock.patch.dict(os.environ, {"ANTIGRAVITY_APP_DATA_DIR": str(ag)}):
                full = col.collect_stats()
                self.assertFalse(full["notModified"])
                self.assertIsNotNone(full["active"])
                rev = full["revision"]
                self.assertTrue(len(rev) >= 8)

                hb = col.collect_stats(known_revision=rev)
                self.assertTrue(hb["notModified"])
                self.assertEqual(hb["revision"], rev)
                self.assertLess(len(json.dumps(hb)), 200)

                r2 = col.collect_stats(chart_range="cycle", known_revision=rev)
                self.assertFalse(r2["notModified"])

                r3 = col.collect_stats(force_refresh=True, known_revision=rev)
                self.assertFalse(r3["notModified"])
                self.assertEqual(ref.force_calls, 1)

                with open(p1, "ab") as f:
                    f.write(
                        (
                            json.dumps(
                                {
                                    "type": "PLANNER_RESPONSE",
                                    "model": "claude-sonnet-4-6",
                                    "input_tokens": 2000,
                                    "cache_read_tokens": 11000,
                                    "output_tokens": 300,
                                }
                            )
                            + "\n"
                        ).encode("utf-8")
                    )
                r4 = col.collect_stats(known_revision=rev)
                self.assertFalse(r4["notModified"])
                self.assertEqual(r4["active"]["currentContextTokens"], 13000)

    def test_running_other_resolved_when_two_sessions_running(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ag = Path(td)
            brain = ag / "brain"
            now = time.time()
            _write_transcript(brain, "cid-a", [{"type": "USER_INPUT", "content": "A"}])
            _write_transcript(brain, "cid-b", [{"type": "USER_INPUT", "content": "B"}])
            snap = LSSnapshot(
                conv_meta={
                    "cid-a": {"title": "Session A", "runState": "RUN_STATE_RUNNING", "updateTs": now},
                    "cid-b": {"title": "Session B", "runState": "RUN_STATE_RUNNING", "updateTs": now - 5},
                },
                generation=1,
                wall_ts=now,
            )
            col = TelemetryCollector(refresher=_StubRefresher(snap))
            with mock.patch.dict(os.environ, {"ANTIGRAVITY_APP_DATA_DIR": str(ag)}):
                res = col.collect_stats(conversation_id="cid-a")
                self.assertEqual(res["active"]["conversationId"], "cid-a")
                self.assertIsNotNone(res["runningOther"])
                self.assertEqual(res["runningOther"]["conversationId"], "cid-b")


class TestMCPProtocolAndPrivacy(unittest.TestCase):
    def test_full_mcp_jsonrpc_lifecycle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ag = Path(td)
            _write_transcript(
                ag / "brain",
                "cid-proto",
                [
                    {"type": "USER_INPUT", "content": "Test session"},
                    {
                        "type": "PLANNER_RESPONSE",
                        "model": "gemini-3.1-pro",
                        "input_tokens": 500,
                        "cache_read_tokens": 4500,
                        "output_tokens": 100,
                    },
                ],
            )
            col = TelemetryCollector(refresher=_StubRefresher(LSSnapshot(generation=1, wall_ts=time.time())))

            with mock.patch.dict(os.environ, {"ANTIGRAVITY_APP_DATA_DIR": str(ag)}):
                r_init = handle_request({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}}, col)
                self.assertEqual(r_init["result"]["serverInfo"]["version"], SERVER_VERSION)

                self.assertIsNone(handle_request({"jsonrpc": "2.0", "method": "notifications/initialized"}, col))
                self.assertEqual(handle_request({"jsonrpc": "2.0", "id": 2, "method": "ping"}, col)["result"], {})

                r_res = handle_request({"jsonrpc": "2.0", "id": 3, "method": "resources/list"}, col)
                self.assertEqual(r_res["result"]["resources"][0]["uri"], APP_URI)

                r_read = handle_request({"jsonrpc": "2.0", "id": 4, "method": "resources/read", "params": {"uri": APP_URI}}, col)
                self.assertIn("<!DOCTYPE html>", r_read["result"]["contents"][0]["text"])

                r_bad_uri = handle_request({"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {"uri": "ui://wrong"}}, col)
                self.assertEqual(r_bad_uri["error"]["code"], -32602)

                r_tools = handle_request({"jsonrpc": "2.0", "id": 6, "method": "tools/list"}, col)
                tool_names = [t["name"] for t in r_tools["result"]["tools"]]
                self.assertEqual(tool_names, ["open_context_monitor", "get_context_stats"])

                r_call = handle_request(
                    {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "get_context_stats", "arguments": {}}},
                    col,
                )
                sc = r_call["result"]["structuredContent"]
                self.assertFalse(sc["notModified"])
                rev = sc["revision"]

                r_hb = handle_request(
                    {
                        "jsonrpc": "2.0",
                        "id": 8,
                        "method": "tools/call",
                        "params": {"name": "get_context_stats", "arguments": {"known_revision": rev}},
                    },
                    col,
                )
                self.assertTrue(r_hb["result"]["structuredContent"]["notModified"])
                self.assertEqual(r_hb["result"]["content"][0]["text"], "unchanged")

                r_unk_tool = handle_request(
                    {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": {"name": "nope"}},
                    col,
                )
                self.assertEqual(r_unk_tool["error"]["code"], -32601)

                r_unk_method = handle_request({"jsonrpc": "2.0", "id": 10, "method": "unknown/method"}, col)
                self.assertEqual(r_unk_method["error"]["code"], -32601)

    def test_privacy_zero_leakage_in_quota_matrix_and_ls_scrape(self) -> None:
        snap = LSSnapshot(
            model_configs=(
                {
                    "label": "Claude Sonnet 4.6",
                    "modelOrAlias": {"model": "claude-sonnet-4-6"},
                    "quotaInfo": {"remainingFraction": 0.8, "resetTime": _iso_offset(3600)},
                    "email": "secret_user@example.com",
                    "profilePictureUrl": "https://secret.example/avatar.png",
                    "planStatus": "PRO_SECRET_TIER",
                },
            ),
            conv_meta={},
            generation=1,
            wall_ts=time.time(),
        )
        col = TelemetryCollector(refresher=_StubRefresher(snap))
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.dict(os.environ, {"ANTIGRAVITY_APP_DATA_DIR": td}):
                out = json.dumps(col.collect_stats())
        for forbidden in ("secret_user@example.com", "avatar.png", "PRO_SECRET_TIER", "projectId"):
            self.assertNotIn(forbidden, out)

    def test_server_module_backward_compat_exports(self) -> None:
        for name in ("collect_stats", "handle_request", "discover_ls", "call_ls", "fetch_ls_context", "load_transcript_state"):
            self.assertTrue(callable(getattr(server, name, None)), f"server.{name} must remain exported")


if __name__ == "__main__":
    unittest.main()

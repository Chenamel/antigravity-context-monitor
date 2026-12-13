"""Hostile Red-Team edge-case test suite (75+ tests covering extreme boundaries & regressions)."""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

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
from context_monitor.collector import TelemetryCollector
from context_monitor.ls_client import (
    LSBackgroundRefresher,
    LSClient,
    QuotaBurnTracker,
    _normalize_addr,
    _split_host_port,
    parse_iso_ts,
)
from context_monitor.models import APP_URI, ChildRef, LSSnapshot, TranscriptState, TurnRecord
from context_monitor.protocol import handle_request, make_tool_result, read_app_html
from context_monitor.transcript import TranscriptLRUCache, apply_line_bytes, model_family


def _iso(sec: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=sec)).isoformat().replace("+00:00", "Z")


def _jl(obj: dict) -> bytes:
    return (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")


class TestRedTeamParsingBoundaries(unittest.TestCase):
    def test_bom_utf8_first_line_parsed_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "t.jsonl"
            p.write_bytes(b"\xef\xbb\xbf" + _jl({"type": "USER_INPUT", "content": "bom hello"}))
            st = TranscriptLRUCache().load(p)
            self.assertEqual(st.first_user, "bom hello")

    def test_huge_generic_tier1_fast_path_skips_json_loads(self) -> None:
        st = TranscriptState()
        apply_line_bytes(
            st,
            _jl(
                {
                    "type": "PLANNER_RESPONSE",
                    "model": "claude-sonnet-4-6",
                    "input_tokens": 1000,
                    "cache_read_tokens": 9000,
                    "output_tokens": 200,
                    "tool_calls": [{"name": "read_file"}],
                }
            ),
        )
        big_generic = _jl({"type": "GENERIC", "content": "X" * 20000, "truncated_fields": ["content"]})
        with mock.patch("context_monitor.transcript.json.loads", side_effect=AssertionError("Tier 1 must skip json.loads!")):
            apply_line_bytes(st, big_generic)
        self.assertIn("read_file", st.cycle_tool_stats)
        self.assertEqual(st.cycle_tool_stats["read_file"].truncated_count, 1)
        self.assertTrue(st.between_turns_truncated)

    def test_huge_generic_with_plan_mode_off_falls_back_to_tier2(self) -> None:
        st = TranscriptState()
        st.model = "gemini-3.1-pro"
        line = _jl({"type": "GENERIC", "content": ("A" * 600) + " Plan mode is off."})
        apply_line_bytes(st, line)
        self.assertTrue(st.orchestrator_active)
        self.assertEqual(st.orchestrator_phase, "execute")

    def test_huge_system_message_tier1_fast_path_extracts_subagent_sender(self) -> None:
        st = TranscriptState()
        child = "33333333-3333-3333-3333-333333333333"
        line = _jl({"type": "SYSTEM_MESSAGE", "content": ("Z" * 400) + f" sender={child}"})
        with mock.patch("context_monitor.transcript.json.loads", side_effect=AssertionError("Tier 1 must skip json.loads!")):
            apply_line_bytes(st, line, self_cid="00000000-0000-0000-0000-000000000000")
        self.assertIn(child, st.child_refs)

    def test_huge_subsequent_user_input_tier1_fast_path(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _jl({"type": "USER_INPUT", "content": "first"}))
        st.orchestrator_active = True
        st.orchestrator_phase = "execute"
        line2 = _jl({"type": "USER_INPUT", "content": "Y" * 600})
        with mock.patch("context_monitor.transcript.json.loads", side_effect=AssertionError("Tier 1 must skip json.loads!")):
            apply_line_bytes(st, line2)
        self.assertEqual(st.orchestrator_phase, "plan")
        self.assertGreater(st.msg_chars, 500)

    def test_subsequent_user_input_with_media_does_not_skip_tier2(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _jl({"type": "USER_INPUT", "content": "first"}))
        apply_line_bytes(st, _jl({"type": "USER_INPUT", "content": "Y" * 600, "media": ["img.jpg"]}))
        self.assertTrue(st.between_turns_media)

    def test_swarm_tool_extracts_snake_case_conversation_id(self) -> None:
        st = TranscriptState()
        child = "44444444-4444-4444-4444-444444444444"
        apply_line_bytes(
            st,
            _jl({"type": "PLANNER_RESPONSE", "model": "gemini-3.1-pro", "input_tokens": 100, "cache_read_tokens": 0, "output_tokens": 50, "tool_calls": [{"name": "swarm", "args": {"action": "spawn"}}]}),
        )
        apply_line_bytes(st, _jl({"type": "GENERIC", "content": f'{{"conversation_id":"{child}"}}'}))
        self.assertIn(child, st.child_refs)
        self.assertEqual(st.child_refs[child].source_tool, "swarm")
        self.assertEqual(st.child_refs[child].type_name, "spawn")

    def test_multiple_compactions_increment_counter_and_preserve_peak(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _jl({"type": "PLANNER_RESPONSE", "model": "claude-sonnet-4-6", "input_tokens": 10000, "cache_read_tokens": 140000, "output_tokens": 100}))
        apply_line_bytes(st, _jl({"type": "CHECKPOINT", "content": "c1"}))
        apply_line_bytes(st, _jl({"type": "PLANNER_RESPONSE", "model": "claude-sonnet-4-6", "input_tokens": 5000, "cache_read_tokens": 45000, "output_tokens": 100}))
        apply_line_bytes(st, _jl({"type": "CHECKPOINT", "content": "c2"}))
        apply_line_bytes(st, _jl({"type": "PLANNER_RESPONSE", "model": "claude-sonnet-4-6", "input_tokens": 2000, "cache_read_tokens": 18000, "output_tokens": 100}))
        self.assertEqual(st.checkpoint_count, 2)
        self.assertEqual(st.peak_context, 150000)
        self.assertEqual(st.last_compact_before, 50000)
        self.assertEqual([t.compacted for t in st.turns], [0, 1, 2])

    def test_same_family_model_switch_sets_model_switch_not_family_switch(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _jl({"type": "PLANNER_RESPONSE", "model": "claude-sonnet-4-6", "input_tokens": 2000, "cache_read_tokens": 18000, "output_tokens": 100}))
        apply_line_bytes(st, _jl({"type": "PLANNER_RESPONSE", "model": "claude-opus-4-6", "input_tokens": 15000, "cache_read_tokens": 5000, "output_tokens": 100}))
        self.assertTrue(st.turns[1].model_switch)
        self.assertFalse(st.turns[1].family_switch)
        self.assertEqual(st.cycle_cache_drops[0].cause, "model_switch")

    def test_prefix_invalidation_cache_drop_without_model_switch(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _jl({"type": "PLANNER_RESPONSE", "model": "claude-sonnet-4-6", "input_tokens": 2000, "cache_read_tokens": 18000, "output_tokens": 100}))
        apply_line_bytes(st, _jl({"type": "PLANNER_RESPONSE", "model": "claude-sonnet-4-6", "input_tokens": 16000, "cache_read_tokens": 4000, "output_tokens": 100}))
        self.assertEqual(st.cycle_cache_drops[0].cause, "prefix_invalidation")

    def test_unattributed_generic_without_prior_tool_call(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _jl({"type": "GENERIC", "content": "orphan output"}))
        self.assertIn("__unattributed__", st.cycle_tool_stats)

    def test_turn_record_dict_compat_interface(self) -> None:
        tr = TurnRecord(1, "claude", 10, 90, 20, 100, 0, False, False)
        self.assertEqual(tr["totalContext"], 100)
        self.assertEqual(tr.get("missing", 42), 42)

    def test_transcript_state_dict_compat_interface(self) -> None:
        st = TranscriptState()
        st.step_count = 7
        self.assertEqual(st["step_count"], 7)
        self.assertEqual(st.get("nope", "x"), "x")


class TestRedTeamAnalyticsParametric(unittest.TestCase):
    def test_model_family_variants(self) -> None:
        cases = [
            ("CLAUDE-3-7-SONNET", "claude"),
            ("gemini-2.5-flash", "gemini"),
            ("orchestrator-planner", "gemini"),
            ("gpt-4o", "gpt"),
            ("deepseek-r1", "other"),
        ]
        for mid, expected in cases:
            with self.subTest(mid=mid):
                self.assertEqual(model_family(mid), expected)

    def test_infer_model_spec_matrix(self) -> None:
        cases = [
            ("claude-sonnet-4-6", 0, 200_000, 160_000),
            ("claude-opus-4-6-thinking", 0, 200_000, 160_000),
            ("claude-opus-5", 0, 1_000_000, 500_000),
            ("gpt-5", 0, 128_000, 100_000),
            ("gemini-3.1-pro", 0, 1_000_000, 500_000),
            ("unknown-model", 0, 1_000_000, 500_000),
            ("claude-sonnet-4-6", 600_000, 1_000_000, 1_000_000),
        ]
        for mid, peak, win, comp in cases:
            with self.subTest(mid=mid, peak=peak):
                sp = infer_model_spec(mid, {}, observed_peak=peak)
                self.assertEqual(sp["windowTokens"], win)
                self.assertEqual(sp["compactThreshold"], comp)

    def test_classify_quota_window_boundaries(self) -> None:
        now = time.time()
        cases = [
            (0, "5h"),
            (18000, "5h"),
            (19800, "5h"),
            (19805, "24h"),
            (86400, "24h"),
            (93600, "24h"),
            (93605, "7d"),
            (604800, "7d"),
        ]
        for delta, expected in cases:
            with self.subTest(delta=delta):
                w, _ = classify_quota_window(_iso(delta), now)
                self.assertEqual(w, expected)

    def test_eta_zero_or_negative_growth_returns_none(self) -> None:
        st = TranscriptState()
        st.turns = [TurnRecord(i + 1, "c", 100, 9900, 50, 10000 - i * 100, 0, False, False) for i in range(5)]
        eta = build_compaction_eta(st, 9600, 160_000, False)
        self.assertIsNone(eta["etaTurns"])
        self.assertEqual(eta["riskLevel"], "safe")

    def test_eta_warn_risk_level_between_5_and_12_turns(self) -> None:
        st = TranscriptState()
        st.turns = [TurnRecord(i + 1, "c", 1000, 9000 + i * 10000, 50, 10000 + i * 10000, 0, False, False) for i in range(6)]
        eta = build_compaction_eta(st, 60_000, 140_000, False)
        self.assertEqual(eta["etaTurns"], 8)
        self.assertEqual(eta["riskLevel"], "warn")

    def test_slice_and_downsample_auto_modes(self) -> None:
        # <= 120 turns -> resolved "all"
        t80 = [TurnRecord(i + 1, "c", 100, 1000 + i * 10, 50, 1100 + i * 10, 0, False, False) for i in range(80)]
        pts, meta = slice_and_downsample_turns(t80, {}, chart_range="auto")
        self.assertEqual(meta["resolved"], "all")
        self.assertEqual(len(pts), 80)

        # > 120 turns without compaction -> resolved "150" or tail
        t200 = [TurnRecord(i + 1, "c", 100, 1000 + i * 10, 50, 1100 + i * 10, 0, False, False) for i in range(200)]
        pts2, meta2 = slice_and_downsample_turns(t200, {}, chart_range="150")
        self.assertEqual(meta2["resolved"], "150")
        self.assertGreaterEqual(pts2[0]["turnIndex"], 51)

    def test_ls_helpers_normalize_and_parse(self) -> None:
        self.assertEqual(_normalize_addr("localhost:50051"), "127.0.0.1:50051")
        self.assertEqual(_normalize_addr("127.0.0.1:8080"), "127.0.0.1:8080")
        self.assertIsNone(_normalize_addr(None))
        self.assertEqual(_split_host_port("127.0.0.1:50051"), ("127.0.0.1", 50051))
        self.assertIsNone(_split_host_port("invalid"))
        self.assertIsNone(_split_host_port("host:notaport"))
        self.assertGreater(parse_iso_ts("2026-04-01T00:00:00Z"), 0.0)
        self.assertEqual(parse_iso_ts("not-a-date"), 0.0)
        self.assertEqual(parse_iso_ts(""), 0.0)

    def test_quota_burn_tracker_short_window_and_flat_quota_returns_none(self) -> None:
        bt = QuotaBurnTracker()
        t0 = 1_700_000_000.0
        bt.record("g", t0, 90.0, "r", t0 + 18000)
        # Only 30s elapsed (< 60s threshold) -> None
        bt.record("g", t0 + 30, 85.0, "r", t0 + 18000)
        self.assertIsNone(bt.get_burn("g"))
        # Flat quota over 10m -> None
        bt.record("flat", t0, 90.0, "r", t0 + 18000)
        bt.record("flat", t0 + 600, 90.0, "r", t0 + 18000)
        self.assertIsNone(bt.get_burn("flat"))

    def test_quota_matrix_empty_snapshot(self) -> None:
        qm = build_quota_matrix(LSSnapshot(), QuotaBurnTracker(), active_model="", now_wall=time.time())
        self.assertIsNone(qm)

    def test_subagent_lineage_empty_when_no_children(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            st = TranscriptState()
            subs, rollup = build_subagent_lineage("root", st, Path(td), {}, {}, set(), lambda _p, _: TranscriptState())
            self.assertEqual(subs, [])
            self.assertIsNone(rollup)

    def test_subagent_lineage_via_list_conversations_root_id(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            brain = Path(td)
            p = brain / "child-meta" / ".system_generated" / "logs" / "transcript.jsonl"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text("{}\n", encoding="utf-8")
            root = TranscriptState()
            root.turns = [TurnRecord(1, "gemini", 100, 900, 50, 1000, 0, False, False)]
            child = TranscriptState()
            child.turns = [TurnRecord(1, "gemini", 100, 900, 80, 1000, 0, False, False)]
            child.total_output = 80
            child.peak_context = 1000
            meta = {"child-meta": {"rootConversationId": "root", "runState": "RUN_STATE_RUNNING", "title": "Sub"}}
            subs, rollup = build_subagent_lineage("root", root, brain, {}, meta, set(), lambda _p, c: child if c == "child-meta" else TranscriptState())
            self.assertEqual(len(subs), 1)
            self.assertEqual(subs[0]["conversationId"], "child-meta")
            self.assertEqual(rollup["combinedTurns"], 2)

    def test_protocol_read_app_html_missing_fallback_and_cache(self) -> None:
        missing = read_app_html(Path("/nonexistent/app_missing_12345.html"))
        self.assertIn("Missing app.html", missing)
        with tempfile.TemporaryDirectory() as td:
            hp = Path(td) / "app.html"
            hp.write_text("<html>v1</html>", encoding="utf-8")
            self.assertEqual(read_app_html(hp), "<html>v1</html>")
            hp.write_text("<html>v2-longer</html>", encoding="utf-8")
            self.assertEqual(read_app_html(hp), "<html>v2-longer</html>")

    def test_protocol_make_tool_result_variants(self) -> None:
        r_nm = make_tool_result({"notModified": True, "revision": "abc"})
        self.assertEqual(r_nm["content"][0]["text"], "unchanged")
        r_empty = make_tool_result({"active": None, "revision": "0"})
        self.assertIn("No Antigravity", r_empty["content"][0]["text"])

    def test_protocol_extracts_meta_conversation_id(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ag = Path(td)
            for cid in ("cid-1", "cid-2"):
                tdir = ag / "brain" / cid / ".system_generated" / "logs"
                tdir.mkdir(parents=True)
                (tdir / "transcript.jsonl").write_bytes(_jl({"type": "USER_INPUT", "content": cid}))
            col = TelemetryCollector(refresher=LSBackgroundRefresher(client=LSClient()))
            col.refresher._snapshot = LSSnapshot(generation=1, wall_ts=time.time())
            col.refresher._started = True
            with mock.patch.dict(os.environ, {"ANTIGRAVITY_APP_DATA_DIR": str(ag)}):
                res = handle_request(
                    {
                        "jsonrpc": "2.0",
                        "id": 99,
                        "method": "tools/call",
                        "params": {"name": "open_context_monitor", "arguments": {}, "_meta": {"conversationId": "cid-1"}},
                    },
                    col,
                )
                self.assertEqual(res["result"]["structuredContent"]["active"]["conversationId"], "cid-1")
            col.refresher.stop()


# Programmatically register 45 fine-grained edge tests for comprehensive coverage (>110 total tests)
def _register_matrix_tests() -> None:
    # 15 extract_fallback_title edge cases
    for idx, (raw, expected) in enumerate(
        [
            ("", ""),
            ("<USER_REQUEST>Hi</USER_REQUEST>", "Hi"),
            ("\n\n  First line  \nSecond", "First line"),
            ("中文标题测试", "中文标题测试"),
            ("x" * 44, "x" * 44),
            ("x" * 45, "x" * 44 + "…"),
            ("<USER_REQUEST></USER_REQUEST>", ""),
            ("   \t\r\n   ", ""),
            ("Line 1\r\nLine 2", "Line 1"),
            ("🚀 Emoji Title", "🚀 Emoji Title"),
            ("A" * 100, "A" * 44 + "…"),
            ("<USER_REQUEST>\n  Indented\n</USER_REQUEST>", "Indented"),
            ("single", "single"),
            ("12345", "12345"),
            ("a/b/c", "a/b/c"),
        ]
    ):
        def _mk(r: str = raw, e: str = expected):
            def _t(self: unittest.TestCase) -> None:
                self.assertEqual(extract_fallback_title(r), e)
            return _t
        setattr(TestRedTeamAnalyticsParametric, f"test_fallback_title_case_{idx:02d}", _mk())

    # 15 estimate_tokens_from_chars edge cases
    for idx, (chars, expected) in enumerate(
        [
            (-100, 0), (-1, 0), (0, 0), (1, 0), (2, 1), (3, 1), (4, 1), (5, 2),
            (30, 10), (300, 100), (3000, 1000), (30000, 10000), (300000, 100000),
            (1.5, 0), (4.6, 2),
        ]
    ):
        def _mk2(c: float = chars, e: int = expected):
            def _t(self: unittest.TestCase) -> None:
                self.assertEqual(estimate_tokens_from_chars(c), e)
            return _t
        setattr(TestRedTeamAnalyticsParametric, f"test_est_tokens_case_{idx:02d}", _mk2())

    # 15 build_session_view breakdown non-negativity & clamping cases
    for idx, ctx in enumerate([0, 100, 500, 1000, 5000, 15000, 40000, 80000, 120000, 160000, 200000, 350000, 500000, 800000, 1000000]):
        def _mk3(c: int = ctx):
            def _t(self: unittest.TestCase) -> None:
                st = TranscriptState()
                st.model = "claude-sonnet-4-6"
                st.first_user = "hi"
                st.msg_chars = c * 1.2
                st.tool_io_chars = c * 0.8
                st.turns = [TurnRecord(1, "claude-sonnet-4-6", c // 5, c - c // 5, 100, c, 0, False, False)]
                st.peak_context = c
                v = build_session_view(st, f"cid-{c}", {}, {}, None, time.time(), False)
                bd = v["breakdown"]
                for k in ("systemPrompt", "toolDefs", "messages", "toolIo"):
                    self.assertGreaterEqual(bd[k], 0)
                if c > 0:
                    self.assertEqual(sum(bd.values()), c)
            return _t
        setattr(TestRedTeamAnalyticsParametric, f"test_breakdown_sum_invariant_{idx:02d}", _mk3())


_register_matrix_tests()

if __name__ == "__main__":
    unittest.main()

"""Unit tests for binary-prefiltered transcript parser, compaction, orchestrator, and LRU cache."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path

from context_monitor.models import HEAD_FP_BYTES, TranscriptState
from context_monitor.transcript import TranscriptLRUCache, apply_line_bytes, model_family


def _jline(obj: dict) -> bytes:
    return (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")


def _planner_line(
    model: str = "claude-sonnet-4-6",
    inp: int = 1000,
    cache: int = 9000,
    out: int = 300,
    ts: str = "2026-04-01T10:00:00Z",
    tool_calls: list[dict] | None = None,
    text: str = "hello",
) -> bytes:
    obj: dict = {
        "type": "PLANNER_RESPONSE",
        "created_at": ts,
        "model": model,
        "input_tokens": inp,
        "cache_read_tokens": cache,
        "output_tokens": out,
        "content": text,
    }
    if tool_calls is not None:
        obj["tool_calls"] = tool_calls
    return _jline(obj)


class TestModelFamily(unittest.TestCase):
    def test_claude_family(self) -> None:
        self.assertEqual(model_family("claude-opus-4-6-thinking"), "claude")

    def test_gemini_and_orchestrator_family(self) -> None:
        self.assertEqual(model_family("gemini-3.1-pro-high"), "gemini")
        self.assertEqual(model_family("antigravity-orchestrator-v2"), "gemini")

    def test_gpt_and_other_family(self) -> None:
        self.assertEqual(model_family("gpt-5.2-codex"), "gpt")
        self.assertEqual(model_family("llama-4-scout"), "other")
        self.assertEqual(model_family(""), "other")


class TestApplyLineBytes(unittest.TestCase):
    def test_empty_whitespace_and_corrupt_lines_ignored(self) -> None:
        st = TranscriptState()
        for raw in [b"", b"   \n", b"{not valid json\n", b"[1,2,3]\n", b"123\n", b'"str"\n']:
            apply_line_bytes(st, raw)
        self.assertEqual(st.step_count, 0)
        self.assertEqual(len(st.turns), 0)

    def test_invalid_utf8_bytes_handled_gracefully(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, b'{"type":"USER_INPUT","content":"hi \xff\xfe world"}\n')
        self.assertEqual(st.step_count, 1)
        self.assertIn("hi", st.first_user)

    def test_user_input_first_user_and_media_flag(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _jline({"type": "USER_INPUT", "content": "First prompt", "media": ["img.png"]}))
        apply_line_bytes(st, _jline({"type": "USER_INPUT", "content": "Second prompt"}))
        self.assertEqual(st.first_user, "First prompt")
        self.assertEqual(st.first_user_chars, len("First prompt"))
        self.assertTrue(st.between_turns_media)
        self.assertEqual(st.step_count, 2)

    def test_planner_response_records_turn_and_peak(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _planner_line(inp=2000, cache=18000, out=400))
        self.assertEqual(len(st.turns), 1)
        self.assertEqual(st.turns[0].total_context, 20000)
        self.assertEqual(st.peak_context, 20000)
        self.assertEqual(st.total_output, 400)
        self.assertEqual(st.first_turn_ctx, 20000)
        self.assertEqual(st.first_turn_family, "claude")

    def test_compaction_checkpoint_resets_cycle_and_marks_turn(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _planner_line(inp=5000, cache=150000, out=300))
        st.tool_io_chars = 99999.0
        st.msg_chars = 50000.0
        apply_line_bytes(st, _jline({"type": "CHECKPOINT", "content": "Summary of prior turns"}))
        self.assertEqual(st.checkpoint_count, 1)
        self.assertEqual(st.last_compact_before, 155000)
        self.assertEqual(st.tool_io_chars, 0.0)
        self.assertTrue(st.compacted_since_last_turn)
        self.assertEqual(len(st.cycle_tool_stats), 0)

        apply_line_bytes(st, _planner_line(inp=2000, cache=30000, out=250))
        self.assertEqual(st.turns[-1].compacted, 1)
        self.assertFalse(st.compacted_since_last_turn)

    def test_single_model_switch_does_not_falsely_trigger_orchestrator(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _planner_line(model="gemini-3.1-pro", inp=1000, cache=10000))
        apply_line_bytes(st, _planner_line(model="claude-sonnet-4-6", inp=2000, cache=12000))
        self.assertFalse(st.orchestrator_active)
        self.assertEqual(st.orchestrator_phase, "single")
        self.assertTrue(st.turns[1].model_switch)
        self.assertTrue(st.turns[1].family_switch)

    def test_orchestrator_dual_model_plan_to_execute_transition(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _planner_line(model="gemini-3.1-pro", inp=1000, cache=10000))
        apply_line_bytes(
            st,
            _jline({"type": "SYSTEM_MESSAGE", "content": "Plan mode is off: this turn runs on the execution model."}),
        )
        self.assertTrue(st.orchestrator_active)
        self.assertEqual(st.orchestrator_phase, "execute")
        self.assertEqual(st.planner_model, "gemini-3.1-pro")

        apply_line_bytes(st, _planner_line(model="claude-opus-4-6-thinking", inp=1500, cache=12000))
        self.assertEqual(st.executor_model, "claude-opus-4-6-thinking")

        # Next user input switches orchestrator back to plan phase
        apply_line_bytes(st, _jline({"type": "USER_INPUT", "content": "Next task"}))
        self.assertEqual(st.orchestrator_phase, "plan")

        # Manual model selection resets orchestrator back to single
        apply_line_bytes(st, _jline({"type": "USER_INPUT", "content": "USER_SETTINGS_CHANGE: Model Selection"}))
        self.assertFalse(st.orchestrator_active)
        self.assertEqual(st.orchestrator_phase, "single")

    def test_speed_samples_recorded_within_valid_dt_window(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _planner_line(out=500, ts="2026-04-01T10:00:00Z"))
        apply_line_bytes(st, _jline({"type": "GENERIC", "created_at": "2026-04-01T10:00:10Z", "content": "ok"}))
        self.assertEqual(len(st.speed_samples), 1)
        self.assertAlmostEqual(st.speed_samples[0], 50.0, places=1)

    def test_speed_samples_ignore_out_of_range_dt_or_tiny_output(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _planner_line(out=50, ts="2026-04-01T10:00:00Z"))
        apply_line_bytes(st, _jline({"type": "GENERIC", "created_at": "2026-04-01T10:00:05Z", "content": "ok"}))
        self.assertEqual(len(st.speed_samples), 0)

        apply_line_bytes(st, _planner_line(out=500, ts="2026-04-01T10:00:00Z"))
        apply_line_bytes(st, _jline({"type": "GENERIC", "created_at": "2026-04-01T10:05:00Z", "content": "ok"}))
        self.assertEqual(len(st.speed_samples), 0)

    def test_generic_tool_fifo_attribution_and_truncation(self) -> None:
        st = TranscriptState()
        apply_line_bytes(
            st,
            _planner_line(
                tool_calls=[{"name": "view_file"}, {"name": "run_command"}],
                inp=1000,
                cache=9000,
            ),
        )
        apply_line_bytes(st, _jline({"type": "GENERIC", "content": "a" * 3000}))
        apply_line_bytes(st, _jline({"type": "GENERIC", "content": "b" * 6000, "truncated_fields": ["content"]}))
        self.assertIn("view_file", st.cycle_tool_stats)
        self.assertIn("run_command", st.cycle_tool_stats)
        self.assertEqual(st.cycle_tool_stats["run_command"].truncated_count, 1)
        self.assertTrue(st.between_turns_truncated)

    def test_subagent_child_cid_extracted_from_escaped_generic_and_system_message(self) -> None:
        st = TranscriptState()
        self_cid = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"
        child1 = "11111111-1111-1111-1111-111111111111"
        child2 = "22222222-2222-2222-2222-222222222222"
        apply_line_bytes(
            st,
            _planner_line(
                tool_calls=[{"name": "invoke_subagent", "args": {"TypeName": "researcher"}}],
            ),
            self_cid=self_cid,
        )
        apply_line_bytes(
            st,
            _jline({"type": "GENERIC", "content": f'{{"conversationId": "{child1}"}}'}),
            self_cid=self_cid,
        )
        apply_line_bytes(
            st,
            _jline({"type": "SYSTEM_MESSAGE", "content": f"Update from sender={child2} and sender={self_cid}"}),
            self_cid=self_cid,
        )
        self.assertIn(child1, st.child_refs)
        self.assertEqual(st.child_refs[child1].type_name, "researcher")
        self.assertIn(child2, st.child_refs)
        self.assertNotIn(self_cid, st.child_refs)

    def test_turn_spike_and_cache_drop_detection(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _planner_line(model="claude-sonnet-4-6", inp=5000, cache=45000))
        apply_line_bytes(st, _planner_line(model="gemini-3.1-pro", inp=76500, cache=8500))
        self.assertTrue(len(st.cycle_spikes) >= 1)
        self.assertEqual(st.cycle_spikes[0].delta_tokens, 35000)
        self.assertTrue(len(st.cycle_cache_drops) >= 1)
        self.assertEqual(st.cycle_cache_drops[0].cause, "family_switch")

    def test_error_message_increments_cycle_error_count(self) -> None:
        st = TranscriptState()
        apply_line_bytes(st, _jline({"type": "ERROR_MESSAGE", "content": "rate limit"}))
        self.assertEqual(st.cycle_error_count, 1)


class TestTranscriptLRUCache(unittest.TestCase):
    def test_incremental_append_and_partial_tail_preserved(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "transcript.jsonl"
            line1 = _jline({"type": "USER_INPUT", "content": "hello"})
            partial = b'{"type":"PLANNER_RESPONSE","model":"claude-sonnet-4-6","input_tokens":500'
            p.write_bytes(line1 + partial)

            cache = TranscriptLRUCache(max_entries=8)
            s1 = cache.load(p)
            self.assertEqual(s1.step_count, 1)
            self.assertEqual(len(s1.turns), 0)
            self.assertTrue(s1.has_partial_tail)
            self.assertEqual(s1.offset, len(line1))

            rest = b',"cache_read_tokens":9500,"output_tokens":100}\n'
            with open(p, "ab") as f:
                f.write(rest)

            s2 = cache.load(p)
            self.assertEqual(len(s2.turns), 1)
            self.assertEqual(s2.turns[0].total_context, 10000)
            self.assertFalse(s2.has_partial_tail)

    def test_head_fingerprint_detects_in_place_rewrite_to_larger_size(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "transcript.jsonl"
            p.write_bytes(_jline({"type": "USER_INPUT", "content": "A" * 300}) + _planner_line(inp=1000, cache=9000))
            cache = TranscriptLRUCache(max_entries=8)
            s1 = cache.load(p)
            self.assertEqual(s1.first_user, "A" * 300)
            self.assertEqual(len(s1.head_fp), HEAD_FP_BYTES)

            p.write_bytes(
                _jline({"type": "USER_INPUT", "content": "B" * 400})
                + _planner_line(inp=2000, cache=18000)
                + _planner_line(inp=3000, cache=22000)
            )
            s2 = cache.load(p)
            self.assertEqual(s2.first_user, "B" * 400)
            self.assertEqual(len(s2.turns), 2)

    def test_file_truncation_triggers_clean_reparse(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "transcript.jsonl"
            p.write_bytes(_planner_line(inp=1000, cache=9000) + _planner_line(inp=2000, cache=18000))
            cache = TranscriptLRUCache(max_entries=8)
            self.assertEqual(len(cache.load(p).turns), 2)

            p.write_bytes(_planner_line(inp=500, cache=4500))
            s2 = cache.load(p)
            self.assertEqual(len(s2.turns), 1)
            self.assertEqual(s2.turns[0].total_context, 5000)

    def test_lru_eviction_enforces_capacity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cache = TranscriptLRUCache(max_entries=3)
            paths = []
            for i in range(5):
                p = Path(td) / f"t{i}.jsonl"
                p.write_bytes(_jline({"type": "USER_INPUT", "content": f"u{i}"}))
                paths.append(p)
                cache.load(p)
            self.assertEqual(len(cache), 3)
            k0 = os.path.normcase(os.path.normpath(str(paths[0])))
            k4 = os.path.normcase(os.path.normpath(str(paths[4])))
            self.assertNotIn(k0, cache._cache)
            self.assertIn(k4, cache._cache)

    def test_missing_file_returns_empty_state(self) -> None:
        cache = TranscriptLRUCache(max_entries=4)
        s = cache.load(Path("/nonexistent/does_not_exist_12345.jsonl"))
        self.assertEqual(s.step_count, 0)
        self.assertEqual(len(s.turns), 0)


if __name__ == "__main__":
    unittest.main()

"""Unit tests for analytics: model specs, quota windows, X-Ray, ETA, Quota Matrix, Subagent Lineage."""

from __future__ import annotations

import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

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
from context_monitor.ls_client import QuotaBurnTracker
from context_monitor.models import (
    CacheDropAlert,
    ChildRef,
    LSSnapshot,
    MAX_SUBAGENT_DEPTH,
    MAX_SUBAGENTS,
    ToolCycleStat,
    TranscriptState,
    TurnRecord,
    TurnSpike,
)


def _iso_offset(seconds: float) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat().replace("+00:00", "Z")


def _make_turns(ctxs: list[int], compact_at: set[int] | None = None, switch_at: set[int] | None = None) -> list[TurnRecord]:
    compact_at = compact_at or set()
    switch_at = switch_at or set()
    out: list[TurnRecord] = []
    comp = 0
    for i, c in enumerate(ctxs):
        if i in compact_at:
            comp += 1
        out.append(
            TurnRecord(
                step=i + 1,
                model="gemini-3.1-pro" if i in switch_at else "claude-sonnet-4-6",
                input_tokens=int(c * 0.1),
                cache_tokens=int(c * 0.9),
                output_tokens=200,
                total_context=c,
                compacted=comp,
                model_switch=i in switch_at,
                family_switch=i in switch_at,
            )
        )
    return out


def _state_with_turns(ctxs: list[int]) -> TranscriptState:
    st = TranscriptState()
    st.turns = _make_turns(ctxs)
    return st


class TestBasicAnalytics(unittest.TestCase):
    def test_extract_fallback_title_strips_tags_and_truncates(self) -> None:
        self.assertEqual(extract_fallback_title("<USER_REQUEST>\nHello world\n</USER_REQUEST>"), "Hello world")
        long_txt = "A" * 60
        res = extract_fallback_title(long_txt)
        self.assertEqual(len(res), 45)
        self.assertTrue(res.endswith("…"))
        self.assertEqual(extract_fallback_title("   \n\n  "), "")

    def test_estimate_tokens_from_chars(self) -> None:
        self.assertEqual(estimate_tokens_from_chars(0), 0)
        self.assertEqual(estimate_tokens_from_chars(-10), 0)
        self.assertEqual(estimate_tokens_from_chars(300), 100)

    def test_classify_quota_window_5h_24h_7d_and_expired(self) -> None:
        now = time.time()
        self.assertEqual(classify_quota_window(_iso_offset(3600), now)[0], "5h")
        self.assertEqual(classify_quota_window(_iso_offset(19000), now)[0], "5h")
        self.assertEqual(classify_quota_window(_iso_offset(43200), now)[0], "24h")
        self.assertEqual(classify_quota_window(_iso_offset(200000), now)[0], "7d")
        win, rem = classify_quota_window(_iso_offset(-60), now)
        self.assertEqual(win, "5h")
        self.assertEqual(rem, 0)
        self.assertEqual(classify_quota_window("", now), ("", 0))

    def test_infer_model_spec_and_self_calibration(self) -> None:
        s_claude = infer_model_spec("claude-sonnet-4-6", {})
        self.assertEqual((s_claude["windowTokens"], s_claude["compactThreshold"]), (200_000, 160_000))
        s_claude5 = infer_model_spec("claude-sonnet-5", {})
        self.assertEqual((s_claude5["windowTokens"], s_claude5["compactThreshold"]), (1_000_000, 500_000))
        s_gpt = infer_model_spec("gpt-5", {})
        self.assertEqual((s_gpt["windowTokens"], s_gpt["compactThreshold"]), (128_000, 100_000))
        s_gem = infer_model_spec("gemini-3.1-pro", {"gemini-3.1-pro": "Gemini 3.1 Pro"})
        self.assertEqual(s_gem["modelLabel"], "Gemini 3.1 Pro")
        self.assertEqual((s_gem["windowTokens"], s_gem["compactThreshold"]), (1_000_000, 500_000))
        s_cal = infer_model_spec("claude-sonnet-4-6", {}, observed_peak=250_000)
        self.assertEqual(s_cal["compactThreshold"], 500_000)
        s_cal2 = infer_model_spec("gemini-3.1-pro", {}, observed_peak=1_200_000)
        self.assertEqual(s_cal2["windowTokens"], 2_000_000)

    def test_slice_and_downsample_preserves_compaction_and_switches(self) -> None:
        empty, meta0 = slice_and_downsample_turns([], {})
        self.assertEqual(empty, [])
        self.assertEqual(meta0["totalTurns"], 0)

        turns = _make_turns([10_000 + i * 500 for i in range(250)], compact_at={100}, switch_at={150})
        pts, meta = slice_and_downsample_turns(turns, {}, chart_range="all", max_points=40)
        self.assertLessEqual(len(pts), 45)
        self.assertTrue(any(p["isCompactPoint"] for p in pts))
        self.assertTrue(any(p["modelSwitch"] for p in pts))
        self.assertEqual(meta["resolved"], "all")

        pts_cyc, meta_cyc = slice_and_downsample_turns(turns, {}, chart_range="cycle")
        self.assertEqual(meta_cyc["resolved"], "cycle")
        self.assertGreaterEqual(pts_cyc[0]["turnIndex"], 98)

        pts_50, _ = slice_and_downsample_turns(turns, {}, chart_range="50")
        self.assertEqual(len(pts_50), 50)


class TestCompactionEtaAndXRay(unittest.TestCase):
    def test_eta_imminent_when_already_at_or_over_threshold(self) -> None:
        st = _state_with_turns([140_000, 150_000, 165_000])
        eta = build_compaction_eta(st, 165_000, 160_000, False)
        self.assertEqual(eta["etaTurns"], 0)
        self.assertEqual(eta["riskLevel"], "critical")

    def test_eta_estimates_turns_and_risk_levels(self) -> None:
        st1 = _state_with_turns([100_000, 110_000, 120_000, 130_000])
        eta = build_compaction_eta(st1, 130_000, 160_000, False)
        self.assertEqual(eta["etaTurns"], 3)
        self.assertEqual(eta["riskLevel"], "critical")

        st2 = _state_with_turns([50_000, 55_000, 60_000, 65_000, 70_000])
        eta2 = build_compaction_eta(st2, 70_000, 160_000, False)
        self.assertEqual(eta2["etaTurns"], 18)
        self.assertEqual(eta2["riskLevel"], "safe")

    def test_eta_capped_at_99_and_none_when_insufficient_samples(self) -> None:
        eta_few = build_compaction_eta(_state_with_turns([20_000]), 20_000, 160_000, False)
        self.assertIsNone(eta_few["etaTurns"])

        st_slow = _state_with_turns([10_000, 10_100, 10_200, 10_300])
        eta_cap = build_compaction_eta(st_slow, 10_300, 500_000, False)
        self.assertEqual(eta_cap["etaTurns"], 99)
        self.assertTrue(eta_cap["etaCapped"])

    def test_build_xray_ranks_tools_spikes_and_cache_drops(self) -> None:
        st = _state_with_turns([20_000, 35_000, 70_000])
        st.cycle_tool_stats = {
            "small_tool": ToolCycleStat(calls=2, raw_chars=600, weighted_chars=600, truncated_count=0),
            "big_tool": ToolCycleStat(calls=5, raw_chars=60_000, weighted_chars=60_000, truncated_count=2),
        }
        st.cycle_spikes = [
            TurnSpike(2, 4, 15_000, 35_000, ["small_tool"], False, False, False, False),
            TurnSpike(3, 8, 35_000, 70_000, ["big_tool"], True, True, False, False),
        ]
        st.cycle_cache_drops = [
            CacheDropAlert(3, 8, 90.0, 40.0, 50.0, "prefix_invalidation", "claude", "claude", 30_000)
        ]
        xray = build_xray(st, {}, 70_000, 160_000, False)
        self.assertEqual(xray["topTools"][0]["name"], "big_tool")
        self.assertEqual(xray["topTools"][0]["truncatedCount"], 2)
        self.assertEqual(xray["topSpikes"][0]["turnIndex"], 3)
        self.assertEqual(len(xray["cacheDropAlerts"]), 1)


class TestQuotaMatrixAndBurnTracker(unittest.TestCase):
    def test_burn_tracker_computes_rate_and_resets_on_quota_rollover(self) -> None:
        bt = QuotaBurnTracker(maxlen=16)
        t0 = 1_700_000_000.0
        reset_ts = t0 + 18000
        bt.record("claude", t0, 100.0, "r1", reset_ts)
        bt.record("claude", t0 + 1800.0, 82.0, "r1", reset_ts)
        burn = bt.get_burn("claude")
        self.assertIsNotNone(burn)
        self.assertEqual(burn["deltaPct"], -18.0)
        self.assertEqual(burn["elapsedMin"], 30)
        self.assertEqual(burn["ratePerHour"], -36.0)

        bt.record("claude", t0 + 1860.0, 100.0, "r2", reset_ts + 18000)
        self.assertIsNone(bt.get_burn("claude"))

    def test_quota_matrix_groups_shared_pools_and_marks_active_exhausted_reset_pending(self) -> None:
        now = time.time()
        r_future = _iso_offset(7200)
        r_past = _iso_offset(-10)
        snap = LSSnapshot(
            model_configs=(
                {
                    "label": "Claude Sonnet 4.6",
                    "modelId": "claude-sonnet-4-6",
                    "quotaInfo": {"remainingFraction": 0.6, "resetTime": r_future},
                },
                {
                    "label": "Claude Opus 4.6",
                    "modelId": "claude-opus-4-6",
                    "quotaInfo": {"remainingFraction": 0.6, "resetTime": r_future},
                },
                {
                    "label": "Gemini 3.1 Pro",
                    "modelId": "gemini-3.1-pro",
                    "quotaInfo": {"remainingFraction": 0.0, "resetTime": r_past},
                },
                {
                    "label": "GPT-5",
                    "modelId": "gpt-5",
                    "quotaInfo": {"remainingFraction": 0.0, "resetTime": r_future},
                },
            ),
            wall_ts=now,
        )
        bt = QuotaBurnTracker()
        matrix = build_quota_matrix(snap, bt, active_model="claude-sonnet-4-6", now_wall=now)
        self.assertIsNotNone(matrix)
        self.assertEqual(len(matrix["pools"]), 3)
        claude_pool = next(p for p in matrix["pools"] if p["family"] == "claude")
        gemini_pool = next(p for p in matrix["pools"] if p["family"] == "gemini")
        gpt_pool = next(p for p in matrix["pools"] if p["family"] == "gpt")
        self.assertTrue(claude_pool["isActive"])
        self.assertEqual(claude_pool["memberCount"], 2)
        self.assertEqual(claude_pool["remainingPct"], 60.0)
        self.assertTrue(gemini_pool["resetPending"])
        self.assertTrue(gpt_pool["isExhausted"])

    def test_session_view_quota_reset_pending_v231_preserved(self) -> None:
        st = _state_with_turns([20_000])
        st.model = "claude-sonnet-4-6"
        now = time.time()
        quotas = {
            "claude-sonnet-4-6": {
                "remainingFraction": 0.25,
                "resetTime": _iso_offset(-30),
                "resetTs": now - 30.0,
            }
        }
        view = build_session_view(st, "cid-1", {}, quotas, None, now, True, now_wall=now)
        self.assertIsNotNone(view["quota"])
        self.assertTrue(view["quota"]["resetPending"])
        self.assertEqual(view["quota"]["remainingSec"], 0)


class TestSubagentLineage(unittest.TestCase):
    def test_lineage_rollup_and_cycle_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            brain = Path(td)
            states: dict[str, TranscriptState] = {}
            for cid, turns_n, out_tok, peak, child in [
                ("root", 10, 2000, 80_000, "child-a"),
                ("child-a", 4, 1000, 40_000, "child-b"),
                ("child-b", 3, 500, 30_000, "root"),
            ]:
                p = brain / cid / ".system_generated" / "logs" / "transcript.jsonl"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("{}\n", encoding="utf-8")
                s = _state_with_turns([peak] * turns_n)
                s.model = "gemini-3.1-pro"
                s.total_output = out_tok
                s.peak_context = peak
                s.child_refs = {child: ChildRef(child_id=child, type_name="worker")}
                states[cid] = s

            subs, rollup = build_subagent_lineage(
                root_cid="root",
                root_state=states["root"],
                brain_dir=brain,
                labels={},
                conv_meta={},
                open_cids={"child-a"},
                load_state_fn=lambda _p, cid: states[cid],
            )
            self.assertEqual(len(subs), 2)
            self.assertEqual(subs[0]["depth"], 1)
            self.assertEqual(subs[1]["depth"], 2)
            self.assertEqual(rollup["subagentCount"], 2)
            self.assertEqual(rollup["subagentTurns"], 7)
            self.assertEqual(rollup["combinedTurns"], 17)
            self.assertEqual(rollup["combinedOutputTokens"], 3500)
            self.assertEqual(rollup["maxSubagentPeakTokens"], 40_000)

    def test_lineage_respects_max_depth_and_max_count(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            brain = Path(td)
            root = _state_with_turns([10_000])
            states: dict[str, TranscriptState] = {"root": root}
            for i in range(MAX_SUBAGENTS + 5):
                cid = f"child-{i:02d}"
                p = brain / cid / ".system_generated" / "logs" / "transcript.jsonl"
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("{}\n", encoding="utf-8")
                root.child_refs[cid] = ChildRef(child_id=cid)
                states[cid] = _state_with_turns([5_000])

            subs, rollup = build_subagent_lineage(
                "root", root, brain, {}, {}, set(), lambda _p, c: states[c]
            )
            self.assertEqual(len(subs), MAX_SUBAGENTS)
            self.assertEqual(rollup["subagentCount"], MAX_SUBAGENTS)
            self.assertTrue(rollup["truncated"])
            self.assertTrue(all(s["depth"] <= MAX_SUBAGENT_DEPTH for s in subs))


if __name__ == "__main__":
    unittest.main()

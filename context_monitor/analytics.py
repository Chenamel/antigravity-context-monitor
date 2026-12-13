"""Telemetry analytics: model specs, X-Ray, Compaction ETA, Quota Matrix, and Subagent Lineage."""

from __future__ import annotations

import math
import statistics
import time
from pathlib import Path
from typing import Any, Callable

from .ls_client import QuotaBurnTracker, parse_iso_ts
from .models import (
    LSSnapshot,
    MAX_SUBAGENT_DEPTH,
    MAX_SUBAGENTS,
    TranscriptState,
    TurnRecord,
)
from .transcript import model_family


def extract_fallback_title(first_user_text: str) -> str:
    txt = first_user_text.replace("<USER_REQUEST>", "").replace("</USER_REQUEST>", "").strip()
    for line in txt.splitlines():
        line = line.strip()
        if line:
            return line[:44] + ("…" if len(line) > 44 else "")
    return ""


def estimate_tokens_from_chars(chars: float | int) -> int:
    return max(0, int(round(chars / 3.0)))


def classify_quota_window(reset_time: str, now_ts: float | None = None) -> tuple[str, int]:
    """Infer active quota window ('5h', '24h', '7d') from resetTime - now."""
    reset_ts = parse_iso_ts(reset_time)
    if reset_ts <= 0:
        return ("", 0)
    cur_ts = now_ts if now_ts is not None else time.time()
    rem_sec = max(0, int(round(reset_ts - cur_ts)))
    if rem_sec <= 19800:
        return ("5h", rem_sec)
    if rem_sec <= 93600:
        return ("24h", rem_sec)
    return ("7d", rem_sec)


def infer_model_spec(model_id: str, labels: dict[str, str], observed_peak: int = 0) -> dict[str, Any]:
    """Infer model label, native context window, and auto-compact threshold with self-calibration."""
    mid = (model_id or "").lower()
    label = labels.get(model_id) or labels.get(mid) or (model_id.replace("-", " ").title() if model_id else "")

    if "claude" in mid:
        if any(tag in mid for tag in ("5-", "-5", "sonnet-5", "opus-5")):
            win, compact = 1_000_000, 500_000
        else:
            win, compact = 200_000, 160_000
    elif "gpt" in mid:
        win, compact = 128_000, 100_000
    else:
        win, compact = 1_000_000, 500_000

    if observed_peak > compact * 1.12:
        if observed_peak <= 550_000:
            compact = 500_000
            win = max(win, 1_000_000)
        elif observed_peak <= 1_050_000:
            compact = 1_000_000
            win = max(win, 1_000_000)
        else:
            compact = 1_500_000
            win = max(win, 2_000_000)

    return {"modelLabel": label, "windowTokens": win, "compactThreshold": compact}


def slice_and_downsample_turns(
    turns: list[TurnRecord] | list[dict[str, Any]],
    labels: dict[str, str],
    chart_range: str = "auto",
    max_points: int = 85,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Slice turns by chart_range and downsample while preserving sawtooth peaks and switches."""
    n = len(turns)
    if n == 0:
        return [], {
            "mode": chart_range,
            "resolved": "all",
            "startTurn": 0,
            "endTurn": 0,
            "totalTurns": 0,
        }

    last_ckpt_idx = -1
    for i in range(1, n):
        if turns[i]["compacted"] > turns[i - 1]["compacted"]:
            last_ckpt_idx = i

    mode = chart_range if chart_range in ("auto", "cycle", "50", "150", "all") else "auto"
    if mode == "cycle":
        start_idx = max(0, last_ckpt_idx - 2) if last_ckpt_idx >= 0 else 0
        resolved = "cycle"
    elif mode == "50":
        start_idx = max(0, n - 50)
        resolved = "50"
    elif mode == "150":
        start_idx = max(0, n - 150)
        resolved = "150"
    elif mode == "all":
        start_idx = 0
        resolved = "all"
    else:
        if n <= 120:
            start_idx = 0
            resolved = "all"
        elif last_ckpt_idx >= 0 and (n - last_ckpt_idx) <= 160:
            start_idx = max(0, last_ckpt_idx - 3)
            resolved = "cycle"
        else:
            start_idx = max(0, n - 100)
            resolved = "recent"

    sub_indices = list(range(start_idx, n))
    sub_n = len(sub_indices)

    if sub_n <= max_points:
        chosen = sub_indices
    else:
        keep_pos: set[int] = {0, sub_n - 1}
        for pos in range(1, sub_n):
            orig = sub_indices[pos]
            if orig > 0 and turns[orig]["compacted"] > turns[orig - 1]["compacted"]:
                keep_pos.add(pos - 1)
                keep_pos.add(pos)
            if turns[orig]["modelSwitch"]:
                keep_pos.add(pos - 1)
                keep_pos.add(pos)

        remaining = max(0, max_points - len(keep_pos))
        if remaining >= 2:
            buckets = max(1, remaining // 2)
            step = sub_n / buckets
            for b in range(buckets):
                lo = int(b * step)
                hi = min(sub_n, int((b + 1) * step))
                if lo >= hi:
                    continue
                min_pos = min(range(lo, hi), key=lambda p: turns[sub_indices[p]]["totalContext"])
                max_pos = max(range(lo, hi), key=lambda p: turns[sub_indices[p]]["totalContext"])
                keep_pos.add(min_pos)
                keep_pos.add(max_pos)

        chosen = [sub_indices[pos] for pos in sorted(keep_pos)]

    # Memoize model label lookup inside loop
    label_cache: dict[str, str] = {}
    points: list[dict[str, Any]] = []
    for orig in chosen:
        t = turns[orig]
        is_compact = bool(orig > 0 and t["compacted"] > turns[orig - 1]["compacted"])
        m_id = t["model"]
        if m_id:
            m_label = label_cache.get(m_id)
            if m_label is None:
                m_label = infer_model_spec(m_id, labels)["modelLabel"]
                label_cache[m_id] = m_label
        else:
            m_label = ""
        points.append(
            {
                "turnIndex": orig + 1,
                "step": t["step"],
                "totalContext": t["totalContext"],
                "compacted": t["compacted"],
                "isCompactPoint": is_compact,
                "modelSwitch": bool(t["modelSwitch"]),
                "familySwitch": bool(t.get("familySwitch", False)),
                "modelLabel": m_label,
            }
        )

    chart_window = {
        "mode": mode,
        "resolved": resolved,
        "startTurn": start_idx + 1,
        "endTurn": n,
        "totalTurns": n,
    }
    return points, chart_window


def build_compaction_eta(
    state: TranscriptState,
    cur_ctx: int,
    compact_threshold: int,
    compacted_pending: bool,
) -> dict[str, Any]:
    """Estimate turns remaining until auto-compaction with winsorized median + EWMA growth."""
    remaining_tokens = max(0, compact_threshold - cur_ctx)
    usage_pct = (cur_ctx / compact_threshold * 100.0) if compact_threshold > 0 else 0.0

    def _risk(eta: int | None) -> str:
        if usage_pct >= 88.0 or (eta is not None and eta <= 3):
            return "critical"
        if usage_pct >= 68.0 or (eta is not None and eta <= 8):
            return "warn"
        return "safe"

    if compacted_pending:
        return {
            "etaTurns": None,
            "etaCapped": False,
            "avgDeltaPerTurn": 0,
            "medianDeltaPerTurn": 0,
            "remainingTokens": remaining_tokens,
            "riskLevel": "safe",
            "confidence": "insufficient",
            "sampleCount": 0,
        }

    turns = state.turns
    cycle_start = max(0, min(state.cycle_start_turn_idx, len(turns)))
    cycle_turns = turns[cycle_start:]

    pos_deltas: list[int] = []
    for i in range(1, len(cycle_turns)):
        cur_t = cycle_turns[i]
        prev_t = cycle_turns[i - 1]
        if cur_t.family_switch:
            continue
        d = cur_t.total_context - prev_t.total_context
        if d > 0:
            pos_deltas.append(d)

    if len(pos_deltas) < 2:
        return {
            "etaTurns": 0 if remaining_tokens <= 0 else None,
            "etaCapped": False,
            "avgDeltaPerTurn": pos_deltas[0] if pos_deltas else 0,
            "medianDeltaPerTurn": pos_deltas[0] if pos_deltas else 0,
            "remainingTokens": remaining_tokens,
            "riskLevel": _risk(0 if remaining_tokens <= 0 else None),
            "confidence": "insufficient",
            "sampleCount": len(pos_deltas),
        }

    recent = pos_deltas[-8:]
    v_med = float(statistics.median(recent))
    cap = max(3.0 * v_med, 25_000.0)
    clipped = [min(float(d), cap) for d in recent]
    ewma = clipped[0]
    for d in clipped[1:]:
        ewma = 0.35 * d + 0.65 * ewma
    v_eff = max(v_med, 0.5 * v_med + 0.5 * ewma)

    if remaining_tokens <= 0:
        eta_turns: int | None = 0
        eta_capped = False
    else:
        raw_eta = int(math.ceil(remaining_tokens / max(v_eff, 1.0)))
        eta_capped = raw_eta > 99
        eta_turns = min(raw_eta, 99)

    confidence = "high" if len(recent) >= 5 else "medium"
    return {
        "etaTurns": eta_turns,
        "etaCapped": eta_capped,
        "avgDeltaPerTurn": int(round(v_eff)),
        "medianDeltaPerTurn": int(round(v_med)),
        "remainingTokens": remaining_tokens,
        "riskLevel": _risk(eta_turns),
        "confidence": confidence,
        "sampleCount": len(recent),
    }


def build_xray(
    state: TranscriptState,
    labels: dict[str, str],
    cur_ctx: int,
    compact_threshold: int,
    compacted_pending: bool,
) -> dict[str, Any]:
    """Build Context X-Ray diagnostics for the current compaction cycle."""
    eta = build_compaction_eta(state, cur_ctx, compact_threshold, compacted_pending)
    cycle_turns = max(0, len(state.turns) - state.cycle_start_turn_idx)

    if compacted_pending:
        return {
            "cycleTurnCount": 0,
            "compactionEta": eta,
            "topTools": [],
            "topSpikes": [],
            "cacheDropAlerts": [],
            "cycleErrorCount": 0,
        }

    # Top tools by weighted character volume
    total_weighted = sum(s.weighted_chars for s in state.cycle_tool_stats.values())
    ranked_tools = sorted(
        (
            (name, stat)
            for name, stat in state.cycle_tool_stats.items()
            if stat.weighted_chars > 0 and name != "__unattributed__"
        ),
        key=lambda item: item[1].weighted_chars,
        reverse=True,
    )[:6]
    top_tools = [
        {
            "name": name,
            "calls": stat.calls,
            "estTokens": estimate_tokens_from_chars(stat.weighted_chars),
            "sharePct": round((stat.weighted_chars / total_weighted) * 100.0, 1) if total_weighted > 0 else 0.0,
            "truncatedCount": stat.truncated_count,
            "truncatedSharePct": round((stat.truncated_count / stat.calls) * 100.0, 1) if stat.calls > 0 else 0.0,
        }
        for name, stat in ranked_tools
    ]

    # Top single-turn context spikes
    min_spike = max(5_000, int(compact_threshold * 0.02))
    ranked_spikes = sorted(
        (sp for sp in state.cycle_spikes if sp.delta_tokens >= min_spike),
        key=lambda sp: sp.delta_tokens,
        reverse=True,
    )[:5]
    top_spikes = [
        {
            "turnIndex": sp.turn_index,
            "step": sp.step,
            "deltaTokens": sp.delta_tokens,
            "totalContext": sp.total_context,
            "triggerTools": sp.trigger_tools,
            "hadTruncatedOutput": sp.had_truncated_output,
            "hasMedia": sp.has_media,
            "modelSwitch": sp.model_switch,
            "familySwitch": sp.family_switch,
        }
        for sp in ranked_spikes
    ]

    # Recent cache hit drop alerts (most recent 5)
    label_cache: dict[str, str] = {}

    def _lbl(mid: str) -> str:
        if not mid:
            return ""
        v = label_cache.get(mid)
        if v is None:
            v = infer_model_spec(mid, labels)["modelLabel"]
            label_cache[mid] = v
        return v

    cache_drops = [
        {
            "turnIndex": al.turn_index,
            "step": al.step,
            "prevHitPct": al.prev_hit_pct,
            "curHitPct": al.cur_hit_pct,
            "dropPct": al.drop_pct,
            "cause": al.cause,
            "fromModelLabel": _lbl(al.from_model),
            "toModelLabel": _lbl(al.to_model),
            "wastedUncachedTokens": al.wasted_uncached_tokens,
        }
        for al in reversed(state.cycle_cache_drops[-5:])
    ]

    return {
        "cycleTurnCount": cycle_turns,
        "compactionEta": eta,
        "topTools": top_tools,
        "topSpikes": top_spikes,
        "cacheDropAlerts": cache_drops,
        "cycleErrorCount": state.cycle_error_count,
    }


def build_quota_matrix(
    snap: LSSnapshot,
    burn_tracker: QuotaBurnTracker,
    active_model: str = "",
    planner_model: str = "",
    executor_model: str = "",
    now_wall: float | None = None,
) -> dict[str, Any] | None:
    """Aggregate all GetUserStatus model configs into deduplicated quota pools."""
    if not snap.model_configs:
        return None
    cur_wall = now_wall if now_wall is not None else time.time()

    # Map modelId -> group displayName
    mid_to_group: dict[str, str] = {}
    for g in snap.grouped_models:
        disp = g.get("displayName") or ""
        for mid in g.get("modelIds") or ():
            if mid and disp:
                mid_to_group[mid] = disp
                mid_to_group[mid.lower()] = disp

    sort_index = {lbl: idx for idx, lbl in enumerate(snap.model_sort_order)}

    # Group by (family, resetTime, round(remainingFraction, 4))
    pools_map: dict[tuple[str, str, float], dict[str, Any]] = {}
    for cfg in snap.model_configs:
        q = cfg.get("quotaInfo")
        if not q:
            continue
        mid = cfg.get("modelId") or ""
        lbl = cfg.get("label") or mid
        fam = model_family(mid)
        reset_str = str(q.get("resetTime") or "")
        frac = float(q.get("remainingFraction", 0.0))
        sig = (fam, reset_str, round(frac, 4))

        bucket = pools_map.get(sig)
        if bucket is None:
            bucket = {
                "family": fam,
                "resetTime": reset_str,
                "resetTs": float(q.get("resetTs") or parse_iso_ts(reset_str)),
                "remainingFraction": frac,
                "memberModelIds": set(),
                "memberGroups": [],
                "memberLabels": [],
                "minSort": 10_000,
            }
            pools_map[sig] = bucket

        bucket["memberModelIds"].add(mid)
        bucket["memberModelIds"].add(mid.lower())
        grp = mid_to_group.get(mid) or mid_to_group.get(mid.lower())
        if grp and grp not in bucket["memberGroups"]:
            bucket["memberGroups"].append(grp)
        if lbl and lbl not in bucket["memberLabels"]:
            bucket["memberLabels"].append(lbl)
        if lbl in sort_index:
            bucket["minSort"] = min(bucket["minSort"], sort_index[lbl])

    if not pools_map:
        return None

    active_l = (active_model or "").lower()
    planner_l = (planner_model or "").lower()
    executor_l = (executor_model or "").lower()

    fam_titles = {"gemini": "Gemini", "claude": "Claude", "gpt": "GPT", "other": "Other"}
    pools: list[dict[str, Any]] = []
    for bucket in pools_map.values():
        fam = bucket["family"]
        mids = bucket["memberModelIds"]
        roles: list[str] = []
        if active_l and active_l in mids:
            roles.append("active")
        if planner_l and planner_l in mids and planner_l != active_l:
            roles.append("planner")
        if executor_l and executor_l in mids and executor_l != active_l:
            roles.append("executor")
        is_active = bool(roles)

        rem_pct = round(bucket["remainingFraction"] * 100.0, 1)
        q_win, q_rem = classify_quota_window(bucket["resetTime"], now_ts=cur_wall)
        reset_ts = bucket["resetTs"]
        reset_pending = bool(reset_ts > 0 and cur_wall >= reset_ts + 2.0)
        is_exhausted = bool(rem_pct <= 0.0 and not reset_pending)

        if reset_pending:
            status = "reset_pending"
        elif is_exhausted:
            status = "exhausted"
        elif rem_pct <= 10.0:
            status = "critical"
        elif rem_pct <= 25.0:
            status = "warn"
        else:
            status = "ok"

        groups = bucket["memberGroups"]
        if len(groups) == 1:
            pool_label = groups[0]
        elif fam == "gemini" and any("orchestrator" in m for m in mids):
            pool_label = "Gemini / Orchestrator"
        else:
            pool_label = fam_titles.get(fam, fam.title())

        pools.append(
            {
                "poolId": f"{fam}:{bucket['resetTime'] or 'none'}",
                "family": fam,
                "poolLabel": pool_label,
                "memberGroups": groups[:6] if groups else bucket["memberLabels"][:4],
                "memberCount": len(bucket["memberLabels"]),
                "isActive": is_active,
                "activeRoles": roles,
                "remainingPct": rem_pct,
                "window": q_win,
                "remainingSec": q_rem,
                "resetTime": bucket["resetTime"],
                "resetPending": reset_pending,
                "isExhausted": is_exhausted,
                "status": status,
                "burn": burn_tracker.get_burn(fam),
                "_minSort": bucket["minSort"],
            }
        )

    pools.sort(
        key=lambda p: (
            0 if p["isActive"] else 1,
            0 if p["isExhausted"] else 1,
            p["_minSort"],
            p["poolLabel"],
        )
    )
    for p in pools:
        p.pop("_minSort", None)

    return {
        "updatedAt": snap.wall_ts or cur_wall,
        "poolCount": len(pools),
        "pools": pools,
    }


def build_subagent_lineage(
    root_cid: str,
    root_state: TranscriptState,
    brain_dir: Path,
    labels: dict[str, str],
    conv_meta: dict[str, dict[str, Any]],
    open_cids: set[str],
    load_state_fn: Callable[[Path, str], TranscriptState],
) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Safely trace child/grandchild subagents with cycle guard, depth cap, and zero extra IO."""
    # Also find conversations whose LS metadata.rootConversationId == root_cid
    meta_children: dict[str, str] = {}
    for cid, m in conv_meta.items():
        if m.get("rootConversationId") == root_cid and cid != root_cid:
            meta_children[cid] = "ls_metadata"

    visited: set[str] = {root_cid.lower()}
    results: list[dict[str, Any]] = []
    total_detected = 0
    truncated = False

    def _walk(parent_state: TranscriptState, depth: int, extra_meta_cids: dict[str, str] | None = None) -> None:
        nonlocal total_detected, truncated
        if depth > MAX_SUBAGENT_DEPTH:
            return
        candidates: list[tuple[str, str, str]] = []
        for cref in parent_state.child_refs.values():
            candidates.append((cref.child_id, cref.source_tool, cref.type_name))
        if extra_meta_cids:
            for cid, src in extra_meta_cids.items():
                if cid.lower() not in parent_state.child_refs:
                    candidates.append((cid, src, ""))

        for child_cid, source_tool, type_name in candidates:
            cid_low = child_cid.lower()
            if cid_low in visited:
                continue
            visited.add(cid_low)
            child_path = brain_dir / child_cid / ".system_generated" / "logs" / "transcript.jsonl"
            if not child_path.is_file():
                continue
            total_detected += 1
            if len(results) >= MAX_SUBAGENTS:
                truncated = True
                continue

            cstate = load_state_fn(child_path, child_cid)
            cmeta = conv_meta.get(child_cid) or {}
            turns = cstate.turns
            cur_ctx = turns[-1].total_context if turns else 0
            peak_ctx = max(cstate.peak_context, cur_ctx)
            mid = cstate.model or ""
            spec = infer_model_spec(mid, labels, observed_peak=peak_ctx)
            results.append(
                {
                    "conversationId": child_cid,
                    "fallbackId": child_cid[:8],
                    "sourceTool": source_tool,
                    "typeName": type_name,
                    "depth": depth,
                    "runState": cmeta.get("runState", "RUN_STATE_IDLE"),
                    "isOpen": child_cid in open_cids,
                    "model": mid,
                    "modelLabel": spec["modelLabel"],
                    "turnCount": len(turns),
                    "currentContextTokens": cur_ctx,
                    "peakContextTokens": peak_ctx,
                    "totalOutputTokens": cstate.total_output,
                    "checkpointCount": cstate.checkpoint_count,
                }
            )
            if depth < MAX_SUBAGENT_DEPTH and cstate.child_refs:
                _walk(cstate, depth + 1)

    _walk(root_state, 1, extra_meta_cids=meta_children)

    if not results:
        return [], None

    sub_turns = sum(r["turnCount"] for r in results)
    sub_out = sum(r["totalOutputTokens"] for r in results)
    running_cnt = sum(1 for r in results if r["runState"] == "RUN_STATE_RUNNING")
    max_peak = max((r["peakContextTokens"] for r in results), default=0)
    total_compactions = sum(r["checkpointCount"] for r in results)
    models_used: list[str] = []
    for r in results:
        if r["modelLabel"] and r["modelLabel"] not in models_used:
            models_used.append(r["modelLabel"])

    rollup = {
        "subagentCount": len(results),
        "totalDetectedCount": total_detected,
        "truncated": truncated,
        "runningCount": running_cnt,
        "subagentTurns": sub_turns,
        "combinedTurns": len(root_state.turns) + sub_turns,
        "subagentOutputTokens": sub_out,
        "combinedOutputTokens": root_state.total_output + sub_out,
        "maxSubagentPeakTokens": max_peak,
        "totalSubagentCompactions": total_compactions,
        "modelsUsed": models_used,
    }
    return results, rollup


def build_session_view(
    state: TranscriptState | dict[str, Any],
    cid: str,
    labels: dict[str, str],
    quotas: dict[str, dict[str, Any]],
    meta: dict[str, Any] | None,
    mtime: float,
    is_open: bool,
    transcript_path: Path | None = None,
    include_details: bool = False,
    chart_range: str = "auto",
    now_wall: float | None = None,
) -> dict[str, Any]:
    turns = state["turns"]
    if turns:
        last_t = turns[-1]
        latest = {
            "input": last_t["input"],
            "cache": last_t["cache"],
            "output": last_t["output"],
            "totalContext": last_t["totalContext"],
        }
    else:
        latest = {"input": 0, "cache": 0, "output": 0, "totalContext": 0}

    run_state = (meta or {}).get("runState", "RUN_STATE_IDLE")
    title = (meta or {}).get("title") or extract_fallback_title(state["first_user"])
    model_id = state["model"] or ""
    observed_peak = max(state["peak_context"], latest["totalContext"])
    spec = infer_model_spec(model_id, labels, observed_peak=observed_peak)

    est_first_user = estimate_tokens_from_chars(state["first_user_chars"])
    raw_baseline = max(0, state["first_turn_ctx"] - est_first_user) if state["first_turn_ctx"] > 0 else 0
    if state["first_turn_family"] == "gemini" and model_family(model_id) == "claude":
        raw_baseline = int(round(raw_baseline * 1.2))

    compacted_pending = bool(state.get("compacted_since_last_turn", False))
    if compacted_pending:
        est_summary = estimate_tokens_from_chars(state.get("checkpoint_summary_chars", 0))
        cur_ctx = raw_baseline + est_summary
        baseline = min(cur_ctx, raw_baseline)
        cache_hit = 0.0
        message_tokens = max(0, cur_ctx - baseline)
        tool_io_tokens = 0
    else:
        cur_ctx = latest["totalContext"]
        baseline = min(cur_ctx, raw_baseline)
        cache_hit = round((latest["cache"] / cur_ctx) * 100, 1) if cur_ctx > 0 else 0.0
        remaining_ctx = max(0, cur_ctx - baseline)
        total_chars = state["msg_chars"] + state["tool_io_chars"]
        if total_chars > 0:
            message_tokens = int(round(remaining_ctx * (state["msg_chars"] / total_chars)))
            tool_io_tokens = max(0, remaining_ctx - message_tokens)
        else:
            message_tokens = remaining_ctx
            tool_io_tokens = 0

    system_prompt_tokens = int(round(baseline * 0.42))
    tool_def_tokens = max(0, baseline - system_prompt_tokens)

    planner_id = state["planner_model"]
    executor_id = state["executor_model"]
    planner_label = infer_model_spec(planner_id, labels)["modelLabel"] if planner_id else ""
    executor_label = infer_model_spec(executor_id, labels)["modelLabel"] if executor_id else ""

    orch = {
        "active": bool(state["orchestrator_active"]),
        "phase": state["orchestrator_phase"],
        "plannerModel": planner_id,
        "plannerLabel": planner_label,
        "executorModel": executor_id,
        "executorLabel": executor_label,
    }

    recent_spd = list(state["speed_samples"])[-5:]
    output_tok_per_sec = round(statistics.median(recent_spd), 1) if recent_spd else None

    q_raw = quotas.get(model_id) or quotas.get(model_id.lower())
    quota_obj: dict[str, Any] | None = None
    if q_raw:
        cur_wall = now_wall if now_wall is not None else time.time()
        q_win, q_rem = classify_quota_window(q_raw["resetTime"], now_ts=cur_wall)
        reset_ts = q_raw.get("resetTs") or parse_iso_ts(q_raw["resetTime"])
        reset_pending = bool(reset_ts > 0 and cur_wall >= reset_ts + 2.0)
        quota_obj = {
            "remainingPct": round(q_raw["remainingFraction"] * 100, 1),
            "resetTime": q_raw["resetTime"],
            "window": q_win,
            "remainingSec": q_rem,
            "resetPending": reset_pending,
        }

    view: dict[str, Any] = {
        "conversationId": cid,
        "fallbackId": cid[:8],
        "title": title,
        "hasUserInput": bool(state["first_user"]),
        "isOpen": is_open,
        "runState": run_state,
        "model": model_id,
        "modelLabel": spec["modelLabel"],
        "windowTokens": spec["windowTokens"],
        "compactThreshold": spec["compactThreshold"],
        "mtime": mtime,
        "stepCount": state["step_count"],
        "turnCount": len(turns),
        "checkpointCount": state["checkpoint_count"],
        "compactedPending": compacted_pending,
        "lastCompactBefore": state["last_compact_before"],
        "peakContextTokens": observed_peak,
        "firstTurnTokens": turns[0]["totalContext"] if turns else 0,
        "currentContextTokens": cur_ctx,
        "inputTokens": latest["input"],
        "cacheReadTokens": latest["cache"],
        "outputTokens": latest["output"],
        "cacheHitRate": cache_hit,
        "totalOutputTokens": state["total_output"],
        "outputTokPerSec": output_tok_per_sec,
        "speedSampleCount": len(recent_spd),
        "quota": quota_obj,
        "orchestrator": orch,
        "breakdown": {
            "systemPrompt": system_prompt_tokens,
            "toolDefs": tool_def_tokens,
            "messages": message_tokens,
            "toolIo": tool_io_tokens,
        },
    }

    if include_details:
        pts, chart_win = slice_and_downsample_turns(turns, labels, chart_range=chart_range, max_points=85)
        if compacted_pending:
            pts.append(
                {
                    "turnIndex": len(turns) + 1,
                    "step": state["step_count"],
                    "totalContext": cur_ctx,
                    "compacted": state["checkpoint_count"],
                    "isCompactPoint": True,
                    "modelSwitch": False,
                    "familySwitch": False,
                    "modelLabel": spec["modelLabel"],
                }
            )
            chart_win["endTurn"] = len(turns) + 1
        view["turns"] = pts
        view["chartWindow"] = chart_win

        total_n = len(turns)
        recent_start = max(0, total_n - 10)
        lbl_cache: dict[str, str] = {}
        recent_list: list[dict[str, Any]] = []
        for idx in range(total_n - 1, recent_start - 1, -1):
            t = turns[idx]
            tm = t["model"]
            if tm:
                tl = lbl_cache.get(tm)
                if tl is None:
                    tl = infer_model_spec(tm, labels)["modelLabel"]
                    lbl_cache[tm] = tl
            else:
                tl = ""
            recent_list.append(
                {
                    "turnIndex": idx + 1,
                    "step": t["step"],
                    "modelLabel": tl,
                    "input": t["input"],
                    "cache": t["cache"],
                    "output": t["output"],
                    "totalContext": t["totalContext"],
                }
            )
        view["recentTurns"] = recent_list

        if isinstance(state, TranscriptState):
            view["xray"] = build_xray(
                state,
                labels,
                cur_ctx=cur_ctx,
                compact_threshold=spec["compactThreshold"],
                compacted_pending=compacted_pending,
            )
            view["transcriptPath"] = state.resolved_path
            view["transcriptUri"] = state.resolved_uri
        elif transcript_path is not None:
            try:
                resolved_p = transcript_path.resolve()
                view["transcriptPath"] = str(resolved_p)
                view["transcriptUri"] = resolved_p.as_uri()
            except Exception:
                view["transcriptPath"] = ""
                view["transcriptUri"] = ""

    return view

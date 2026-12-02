#!/usr/bin/env python3
"""Lightweight zero-dependency MCP App server for Antigravity context telemetry."""

import glob
import hashlib
import json
import os
import statistics
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

if os.name != "nt":
    import fcntl
else:
    fcntl = None

APP_URI = "ui://context-monitor/app.html"
PLUGIN_ROOT = Path(__file__).resolve().parent
APP_HTML_PATH = PLUGIN_ROOT / "app.html"

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_CACHED_LS: tuple[str, str] | None = None
_LABELS_CACHE: dict = {"ts": 0.0, "data": {}}
_QUOTA_CACHE: dict[str, dict] = {}
_CONV_META_CACHE: dict = {"ts": 0.0, "data": {}}
_TRANSCRIPT_CACHE: dict[str, dict] = {}

_LABELS_TTL = 60.0
_CONV_META_TTL = 2.5


def get_ag_dir() -> Path:
    appdata = os.environ.get("ANTIGRAVITY_APP_DATA_DIR")
    if appdata:
        return Path(appdata)
    return Path.home() / ".gemini" / "antigravity"


def _normalize_addr(addr: str | None) -> str | None:
    if not addr:
        return None
    if addr.startswith("localhost:"):
        return "127.0.0.1:" + addr[len("localhost:"):]
    return addr


def discover_ls() -> tuple[str | None, str | None]:
    """Find a live Antigravity Language Server address (IPv4) and CSRF token."""
    global _CACHED_LS
    addr = _normalize_addr(os.environ.get("ANTIGRAVITY_LS_ADDRESS"))
    csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
    if addr and csrf:
        return addr, csrf

    if _CACHED_LS is not None:
        return _CACHED_LS

    daemon = get_ag_dir() / "daemon"
    if not daemon.exists():
        return None, None
    try:
        hubs = sorted(daemon.glob("hub_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return None, None

    for h in hubs[:6]:
        try:
            d = json.loads(h.read_text(encoding="utf-8"))
            port = d.get("httpPort")
            token = d.get("csrfToken")
            if not port or not token:
                continue
            cand = f"127.0.0.1:{port}"
            req = urllib.request.Request(f"http://{cand}/healthz", method="GET")
            with _NO_PROXY_OPENER.open(req, timeout=0.3) as resp:
                if resp.status == 200:
                    _CACHED_LS = (cand, token)
                    return _CACHED_LS
        except Exception:
            continue
    return None, None


def call_ls(service: str, method: str, body: dict, extra_headers: dict | None = None) -> dict | None:
    global _CACHED_LS
    addr, csrf = discover_ls()
    if not addr or not csrf:
        return None
    headers = {
        "Content-Type": "application/json",
        "x-codeium-csrf-token": csrf,
        "x-antigravity-csrf-token": csrf,
    }
    if extra_headers:
        headers.update(extra_headers)
    try:
        req = urllib.request.Request(
            f"http://{addr}/{service}/{method}",
            data=json.dumps(body).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with _NO_PROXY_OPENER.open(req, timeout=1.2) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        _CACHED_LS = None
        return None


def fetch_ls_context() -> tuple[dict[str, str], dict[str, dict], dict[str, dict]]:
    """Fetch model labels & quotas (60s TTL) and conversation metadata (2.5s TTL)."""
    global _QUOTA_CACHE
    now = time.monotonic()

    if now - _LABELS_CACHE["ts"] > _LABELS_TTL or not _LABELS_CACHE["data"]:
        status = call_ls("exa.language_server_pb.LanguageServerService", "GetUserStatus", {})
        if status:
            labels: dict[str, str] = {}
            quotas: dict[str, dict] = {}
            cfgs = (
                status.get("userStatus", {})
                .get("cascadeModelConfigData", {})
                .get("clientModelConfigs", [])
            )
            for c in cfgs:
                mid = c.get("modelId")
                lbl = c.get("label")
                if mid and lbl:
                    labels[mid] = lbl
                    labels[mid.lower()] = lbl
                q = c.get("quotaInfo")
                if mid and isinstance(q, dict) and "remainingFraction" in q:
                    try:
                        q_entry = {
                            "remainingFraction": float(q["remainingFraction"]),
                            "resetTime": str(q.get("resetTime") or ""),
                        }
                        quotas[mid] = q_entry
                        quotas[mid.lower()] = q_entry
                    except (TypeError, ValueError):
                        pass
            if labels:
                _LABELS_CACHE["data"] = labels
                _LABELS_CACHE["ts"] = now
                _QUOTA_CACHE = quotas

    if now - _CONV_META_CACHE["ts"] > _CONV_META_TTL:
        convs = call_ls(
            "product.v1.ConversationService",
            "ListConversations",
            {"pageSize": 30},
            {"Connect-Protocol-Version": "1"},
        )
        if convs is not None:
            conv_meta: dict[str, dict] = {}
            for c in convs.get("conversations", []):
                cid = c.get("id")
                if not cid:
                    continue
                ann = c.get("annotations") or {}
                st = c.get("state") or {}
                title = (ann.get("title") or st.get("summary") or "").strip()
                run_state = st.get("runState") or "RUN_STATE_IDLE"
                upd = st.get("updateTime") or ""
                upd_ts = 0.0
                if upd:
                    try:
                        upd_ts = datetime.fromisoformat(upd.replace("Z", "+00:00")).timestamp()
                    except Exception:
                        pass
                conv_meta[cid] = {
                    "title": title,
                    "runState": run_state,
                    "updateTs": upd_ts,
                }
            _CONV_META_CACHE["data"] = conv_meta
            _CONV_META_CACHE["ts"] = now

    return _LABELS_CACHE["data"], _CONV_META_CACHE["data"], _QUOTA_CACHE


def extract_fallback_title(first_user_text: str) -> str:
    txt = first_user_text.replace("<USER_REQUEST>", "").replace("</USER_REQUEST>", "").strip()
    for line in txt.splitlines():
        line = line.strip()
        if line:
            return line[:44] + ("…" if len(line) > 44 else "")
    return ""


def estimate_tokens_from_chars(chars: int) -> int:
    return max(0, int(round(chars / 3.0)))


def _parse_iso_ts(raw: str) -> float:
    if not raw:
        return 0.0
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def classify_quota_window(reset_time: str, now_ts: float | None = None) -> tuple[str, int]:
    """Infer active quota window ('5h', '24h', '7d') from resetTime - now."""
    reset_ts = _parse_iso_ts(reset_time)
    if reset_ts <= 0:
        return ("", 0)
    cur_ts = now_ts if now_ts is not None else time.time()
    rem_sec = max(0, int(round(reset_ts - cur_ts)))
    if rem_sec <= 19800:
        return ("5h", rem_sec)
    if rem_sec <= 93600:
        return ("24h", rem_sec)
    return ("7d", rem_sec)


def model_family(model_id: str) -> str:
    mid = (model_id or "").lower()
    if "claude" in mid:
        return "claude"
    if "gemini" in mid or "orchestrator" in mid:
        return "gemini"
    return "other"


def infer_model_spec(model_id: str, labels: dict[str, str], observed_peak: int = 0) -> dict:
    """Infer model label, native context window, and Antigravity auto-compact threshold with self-calibration."""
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

    # Self-calibration guard: upgrade ceiling if real observed tokens exceed static limit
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


def _new_parse_state() -> dict:
    return {
        "mtime_ns": 0,
        "size": 0,
        "offset": 0,
        "step_count": 0,
        "first_user": "",
        "first_user_chars": 0,
        "first_turn_ctx": 0,
        "first_turn_family": "",
        "model": "",
        "turns": [],
        "total_output": 0,
        "checkpoint_count": 0,
        "last_compact_before": 0,
        "peak_context": 0,
        "msg_chars": 0.0,
        "tool_io_chars": 0.0,
        "last_turn_ctx": 0,
        "orchestrator_active": False,
        "orchestrator_phase": "single",
        "planner_model": "",
        "executor_model": "",
        "compacted_since_last_turn": False,
        "checkpoint_summary_chars": 0,
        "last_planner_ts": 0.0,
        "last_planner_out": 0,
        "speed_samples": [],
    }


def _apply_line(state: dict, raw_line: bytes) -> None:
    line = raw_line.decode("utf-8", errors="replace").strip()
    if not line:
        return
    try:
        entry = json.loads(line)
    except json.JSONDecodeError:
        return

    state["step_count"] += 1
    etype = entry.get("type")
    entry_ts = _parse_iso_ts(entry.get("created_at") or "")
    content = entry.get("content", "")
    clen = len(content) if isinstance(content, str) else len(json.dumps(content))

    if etype == "CHECKPOINT":
        state["checkpoint_count"] += 1
        if state["last_turn_ctx"] > 0:
            state["last_compact_before"] = state["last_turn_ctx"]
        state["msg_chars"] = float(clen)
        state["tool_io_chars"] = 0.0
        state["compacted_since_last_turn"] = True
        state["checkpoint_summary_chars"] = clen
        state["last_planner_ts"] = 0.0
        state["last_planner_out"] = 0
        return

    if not state["first_user"] and etype == "USER_INPUT":
        state["first_user"] = content if isinstance(content, str) else ""
        state["first_user_chars"] = clen

    if etype == "USER_INPUT":
        state["msg_chars"] += clen
        state["last_planner_ts"] = 0.0
        state["last_planner_out"] = 0
        text = content if isinstance(content, str) else ""
        if "USER_SETTINGS_CHANGE" in text and "Model Selection" in text:
            state["orchestrator_active"] = False
            state["orchestrator_phase"] = "single"
            state["planner_model"] = ""
            state["executor_model"] = ""
        elif state["orchestrator_active"]:
            state["orchestrator_phase"] = "plan"
        return

    if etype in ("GENERIC", "SYSTEM_MESSAGE"):
        if state["last_planner_ts"] > 0 and entry_ts > 0:
            dt = entry_ts - state["last_planner_ts"]
            if state["last_planner_out"] >= 120 and 1.0 <= dt <= 60.0:
                state["speed_samples"].append(round(state["last_planner_out"] / dt, 1))
                if len(state["speed_samples"]) > 10:
                    state["speed_samples"] = state["speed_samples"][-10:]
        state["last_planner_ts"] = 0.0
        state["last_planner_out"] = 0

        text = content if isinstance(content, str) else ""
        is_plan_off = (
            (etype == "SYSTEM_MESSAGE" and "Plan mode is off: this turn runs on the execution model" in text)
            or (etype == "GENERIC" and text.strip().endswith("Plan mode is off."))
        )
        is_plan_on = etype == "SYSTEM_MESSAGE" and (
            "[plan review]" in text or "Plan mode is on" in text
        )

        if is_plan_off:
            state["orchestrator_active"] = True
            state["orchestrator_phase"] = "execute"
            if state["model"]:
                state["planner_model"] = state["model"]
        elif is_plan_on:
            state["orchestrator_active"] = True
            state["orchestrator_phase"] = "plan"

        weight = 2.5 if (etype == "GENERIC" and entry.get("truncated_fields")) else 1.0
        state["tool_io_chars"] += clen * weight
        return

    if etype == "PLANNER_RESPONSE":
        prev_model = state["model"]
        new_model = entry.get("model") or prev_model
        if new_model:
            state["model"] = new_model
            if "orchestrator" in new_model.lower():
                state["orchestrator_active"] = True

        model_switch = bool(prev_model and new_model and new_model != prev_model)
        family_switch = bool(model_switch and model_family(prev_model) != model_family(new_model))
        if model_switch and state["orchestrator_phase"] != "single":
            state["orchestrator_active"] = True

        if state["orchestrator_active"]:
            if state["orchestrator_phase"] == "execute" and new_model:
                state["executor_model"] = new_model
            elif state["orchestrator_phase"] == "plan" and new_model:
                state["planner_model"] = new_model
        elif new_model and not state["planner_model"]:
            state["planner_model"] = new_model

        inp = int(entry.get("input_tokens") or 0)
        cache = int(entry.get("cache_read_tokens") or 0)
        out = int(entry.get("output_tokens") or 0)
        state["compacted_since_last_turn"] = False
        state["checkpoint_summary_chars"] = 0
        state["last_planner_ts"] = entry_ts if (entry_ts > 0 and out > 0) else 0.0
        state["last_planner_out"] = out if (entry_ts > 0 and out > 0) else 0
        state["total_output"] += out
        tot = inp + cache
        state["last_turn_ctx"] = tot
        if tot > state["peak_context"]:
            state["peak_context"] = tot
        if not state["first_turn_ctx"] and tot > 0:
            state["first_turn_ctx"] = tot
            state["first_turn_family"] = model_family(new_model)

        state["msg_chars"] += clen
        if entry.get("tool_calls"):
            state["tool_io_chars"] += len(json.dumps(entry["tool_calls"]))

        state["turns"].append({
            "step": int(entry.get("step_index") or state["step_count"]),
            "model": new_model,
            "input": inp,
            "cache": cache,
            "output": out,
            "totalContext": tot,
            "compacted": state["checkpoint_count"],
            "modelSwitch": model_switch,
            "familySwitch": family_switch,
        })


def load_transcript_state(path: Path, st_stat: os.stat_result | None = None) -> dict:
    """Incrementally parse transcript.jsonl using (mtime_ns, size) & byte offset cache."""
    key = str(path)
    try:
        st = st_stat or path.stat()
    except OSError:
        return _new_parse_state()

    cached = _TRANSCRIPT_CACHE.get(key)
    if cached and cached["mtime_ns"] == st.st_mtime_ns and cached["size"] == st.st_size:
        return cached

    if cached and st.st_size >= cached["offset"]:
        state = cached
        start_offset = cached["offset"]
    else:
        state = _new_parse_state()
        start_offset = 0

    try:
        with open(path, "rb") as f:
            if start_offset > 0:
                f.seek(start_offset)
            chunk = f.read()
        if chunk:
            last_nl = chunk.rfind(b"\n")
            if last_nl >= 0:
                complete = chunk[: last_nl + 1]
                for raw_line in complete.splitlines():
                    _apply_line(state, raw_line)
                state["offset"] = start_offset + len(complete)
            else:
                state["offset"] = start_offset
        state["mtime_ns"] = st.st_mtime_ns
        state["size"] = st.st_size
        _TRANSCRIPT_CACHE[key] = state
    except OSError:
        pass

    return state


def slice_and_downsample_turns(
    turns: list[dict],
    labels: dict[str, str],
    chart_range: str = "auto",
    max_points: int = 85,
) -> tuple[list[dict], dict]:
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

        remaining = max(10, max_points - len(keep_pos))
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

    points = []
    for orig in chosen:
        t = turns[orig]
        is_compact = bool(orig > 0 and t["compacted"] > turns[orig - 1]["compacted"])
        m_label = infer_model_spec(t["model"], labels)["modelLabel"] if t["model"] else ""
        points.append({
            "turnIndex": orig + 1,
            "step": t["step"],
            "totalContext": t["totalContext"],
            "compacted": t["compacted"],
            "isCompactPoint": is_compact,
            "modelSwitch": bool(t["modelSwitch"]),
            "familySwitch": bool(t.get("familySwitch", False)),
            "modelLabel": m_label,
        })

    chart_window = {
        "mode": mode,
        "resolved": resolved,
        "startTurn": start_idx + 1,
        "endTurn": n,
        "totalTurns": n,
    }
    return points, chart_window


def is_session_open(presence_dir: Path, cid: str) -> bool:
    """Cross-platform read-only check whether Antigravity holds a presence lock for cid."""
    lock = presence_dir / f"{cid}.lock"
    try:
        if not lock.exists():
            return False
        if os.name == "nt":
            with open(lock, "rb") as f:
                f.read(1)
            return False
        if fcntl is not None:
            with open(lock, "rb") as f:
                try:
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)
                    return False
                except BlockingIOError:
                    return True
        return False
    except PermissionError:
        return True
    except OSError:
        return False


def build_session_view(
    state: dict,
    cid: str,
    labels: dict[str, str],
    quotas: dict[str, dict],
    meta: dict | None,
    mtime: float,
    is_open: bool,
    transcript_path: Path | None = None,
    include_details: bool = False,
    chart_range: str = "auto",
) -> dict:
    turns = state["turns"]
    latest = turns[-1] if turns else {"input": 0, "cache": 0, "output": 0, "totalContext": 0}
    run_state = (meta or {}).get("runState", "RUN_STATE_IDLE")
    title = (meta or {}).get("title") or extract_fallback_title(state["first_user"])
    model_id = state["model"] or ""
    observed_peak = max(state["peak_context"], latest["totalContext"])
    spec = infer_model_spec(model_id, labels, observed_peak=observed_peak)

    est_first_user = estimate_tokens_from_chars(state["first_user_chars"])
    raw_baseline = max(0, state["first_turn_ctx"] - est_first_user) if state["first_turn_ctx"] > 0 else 0
    if state["first_turn_family"] == "gemini" and model_family(model_id) == "claude":
        raw_baseline = int(round(raw_baseline * 1.2))

    compacted_pending = bool(state.get("compacted_since_last_turn"))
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

    view = {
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
            pts.append({
                "turnIndex": len(turns) + 1,
                "step": state["step_count"],
                "totalContext": cur_ctx,
                "compacted": state["checkpoint_count"],
                "isCompactPoint": True,
                "modelSwitch": False,
                "familySwitch": False,
                "modelLabel": spec["modelLabel"],
            })
            chart_win["endTurn"] = len(turns) + 1
        view["turns"] = pts
        view["chartWindow"] = chart_win
        total_n = len(turns)
        recent_start = max(0, total_n - 10)
        view["recentTurns"] = [
            {
                "turnIndex": idx + 1,
                "step": turns[idx]["step"],
                "modelLabel": infer_model_spec(turns[idx]["model"], labels)["modelLabel"] if turns[idx]["model"] else "",
                "input": turns[idx]["input"],
                "cache": turns[idx]["cache"],
                "output": turns[idx]["output"],
                "totalContext": turns[idx]["totalContext"],
            }
            for idx in range(total_n - 1, recent_start - 1, -1)
        ]
        recent_spd = state["speed_samples"][-5:]
        view["outputTokPerSec"] = round(statistics.median(recent_spd), 1) if recent_spd else None
        view["speedSampleCount"] = len(recent_spd)
        q_raw = quotas.get(model_id) or quotas.get(model_id.lower())
        if q_raw:
            q_win, q_rem = classify_quota_window(q_raw["resetTime"])
            view["quota"] = {
                "remainingPct": round(q_raw["remainingFraction"] * 100, 1),
                "resetTime": q_raw["resetTime"],
                "window": q_win,
                "remainingSec": q_rem,
            }
        else:
            view["quota"] = None
        if transcript_path is not None:
            try:
                resolved_p = transcript_path.resolve()
                view["transcriptPath"] = str(resolved_p)
                view["transcriptUri"] = resolved_p.as_uri()
            except Exception:
                view["transcriptPath"] = ""
                view["transcriptUri"] = ""

    return view


def collect_stats(conversation_id: str | None = None, chart_range: str = "auto") -> dict:
    ag_dir = get_ag_dir()
    brain_dir = ag_dir / "brain"
    presence_dir = ag_dir / "presence"
    pattern = str(brain_dir / "*" / ".system_generated" / "logs" / "transcript.jsonl")

    labels, conv_meta, quotas = fetch_ls_context()

    candidates: list[tuple[int, float, Path, str, os.stat_result]] = []
    for raw_p in glob.glob(pattern):
        p = Path(raw_p)
        try:
            st = p.stat()
        except OSError:
            continue
        cid = p.parts[-4]
        meta = conv_meta.get(cid)
        is_running = 1 if (meta and meta.get("runState") == "RUN_STATE_RUNNING") else 0
        ts = max(st.st_mtime, meta.get("updateTs", 0.0) if meta else 0.0)
        candidates.append((is_running, ts, p, cid, st))

    candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)

    conversations = []
    top_level: list[tuple[Path, str, os.stat_result, float, bool]] = []
    selected: tuple[Path, str, os.stat_result, float, bool] | None = None
    running_other = None

    for idx, (is_running, ts, p, cid, st) in enumerate(candidates):
        if idx >= 30 and cid != conversation_id:
            continue
        meta = conv_meta.get(cid)
        state = load_transcript_state(p, st)
        has_user = bool(state["first_user"])
        if not has_user and meta is None:
            if conversation_id and cid == conversation_id:
                is_open = is_session_open(presence_dir, cid)
                selected = (p, cid, st, ts, is_open)
            continue

        is_open = is_session_open(presence_dir, cid)
        top_level.append((p, cid, st, ts, is_open))
        summary = build_session_view(
            state, cid, labels, quotas, meta, ts, is_open, include_details=False
        )

        if len(conversations) < 12:
            conversations.append({
                "conversationId": summary["conversationId"],
                "fallbackId": summary["fallbackId"],
                "title": summary["title"],
                "isOpen": summary["isOpen"],
                "runState": summary["runState"],
                "model": summary["model"],
                "modelLabel": summary["modelLabel"],
                "currentContextTokens": summary["currentContextTokens"],
                "compactThreshold": summary["compactThreshold"],
                "turnCount": summary["turnCount"],
                "mtime": summary["mtime"],
            })

        if is_running and running_other is None:
            running_other = {
                "conversationId": summary["conversationId"],
                "fallbackId": summary["fallbackId"],
                "title": summary["title"],
            }

        if conversation_id and cid == conversation_id:
            selected = (p, cid, st, ts, is_open)

    if selected is None and top_level:
        selected = top_level[0]

    active = None
    if selected is not None:
        sp, scid, sst, sts, sopen = selected
        sstate = load_transcript_state(sp, sst)
        active = build_session_view(
            sstate,
            scid,
            labels,
            quotas,
            conv_meta.get(scid),
            sts,
            sopen,
            transcript_path=sp,
            include_details=True,
            chart_range=chart_range,
        )
        if running_other and running_other["conversationId"] == scid:
            running_other = None

    quota_rev = (
        f"{active['quota']['remainingPct']}:{active['quota'].get('window', '')}"
        if (active and active.get("quota"))
        else ""
    )
    rev_parts = [
        active["conversationId"] if active else "",
        str(active["stepCount"]) if active else "0",
        str(active["currentContextTokens"]) if active else "0",
        active["runState"] if active else "",
        active["model"] if active else "",
        active["orchestrator"]["phase"] if active else "",
        str(int(active.get("compactedPending", False))) if active else "0",
        str(active.get("outputTokPerSec") or "") if active else "",
        quota_rev,
        chart_range,
    ] + [
        f"{c['conversationId'][:8]}:{c['currentContextTokens']}:{c['runState']}:{int(c['isOpen'])}"
        for c in conversations[:8]
    ]
    revision = hashlib.sha1("|".join(rev_parts).encode("utf-8")).hexdigest()[:12]

    return {
        "revision": revision,
        "active": active,
        "conversations": conversations,
        "runningOther": running_other,
    }


def _extract_meta_cid(params: dict) -> str | None:
    meta = params.get("_meta")
    if not isinstance(meta, dict):
        return None
    for key in ("conversationId", "conversation_id", "trajectoryId"):
        val = meta.get(key)
        if isinstance(val, str) and val:
            return val
    return None


def make_tool_result(stats: dict) -> dict:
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


def handle_request(msg: dict) -> dict | None:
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
                "serverInfo": {"name": "context-monitor", "version": "2.3.0"},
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
        html = (
            APP_HTML_PATH.read_text(encoding="utf-8")
            if APP_HTML_PATH.exists()
            else "<html><body>Missing app.html</body></html>"
        )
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
        if name in ("open_context_monitor", "get_context_stats"):
            stats = collect_stats(cid, chart_range=chart_range)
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


def main() -> None:
    if hasattr(sys.stdin, "reconfigure"):
        sys.stdin.reconfigure(encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", newline="\n")

    for raw in sys.stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            continue
        resp = handle_request(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    main()

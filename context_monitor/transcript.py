"""High-speed binary-prefiltered incremental JSONL parser with bounded LRU & head fingerprint."""

from __future__ import annotations

import json
import os
import re
from collections import Counter, OrderedDict
from pathlib import Path
from typing import Any

from .ls_client import parse_iso_ts
from .models import (
    DEFAULT_LRU_CAPACITY,
    HEAD_FP_BYTES,
    CacheDropAlert,
    ChildRef,
    ToolCycleStat,
    TranscriptState,
    TurnRecord,
    TurnSpike,
)

_SUBAGENT_TOOLS = frozenset({"invoke_subagent", "swarm", "manage_subagents"})

# Precompiled C-speed bytes regexes for avoiding json.loads on huge GENERIC/SYSTEM lines
_RE_CREATED_AT_BYTES = re.compile(rb'"created_at"\s*:\s*"([^"]+)"')
_RE_CHILD_CID_BYTES = re.compile(
    rb'\\?"(?:conversationId|conversation_id)\\?"\s*:\s*\\?"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\\?"'
)
_RE_CHILD_CID_SYS_BYTES = re.compile(
    rb'\b(?:sender|subagent)=([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})\b'
)
_RE_TRUNC_CONTENT_BYTES = re.compile(rb'"truncated_fields"\s*:\s*\[[^\]]*"content"')
_RE_TRUNC_NONEMPTY_BYTES = re.compile(rb'"truncated_fields"\s*:\s*(?:\[[^\]]+\]|\{[^}]+\})')
_RE_MEDIA_NONEMPTY_BYTES = re.compile(rb'"media"\s*:\s*(?:\[[^\]]+\]|\{[^}]+\}|"[^"]+")')


def model_family(model_id: str) -> str:
    mid = (model_id or "").lower()
    if "claude" in mid:
        return "claude"
    if "gemini" in mid or "orchestrator" in mid:
        return "gemini"
    if "gpt" in mid:
        return "gpt"
    return "other"


def _approx_json_len(obj: Any, depth: int = 0) -> int:
    """Fast O(n) character volume estimator without json.dumps allocation."""
    if obj is None:
        return 4
    if isinstance(obj, str):
        return len(obj) + 2
    if isinstance(obj, bool):
        return 5
    if isinstance(obj, (int, float)):
        return 8
    if depth >= 4:
        return 32
    if isinstance(obj, list):
        total = 2
        for item in obj[:64]:
            total += _approx_json_len(item, depth + 1) + 1
        if len(obj) > 64:
            total = int(total * (len(obj) / 64.0))
        return total
    if isinstance(obj, dict):
        total = 2
        for k, v in obj.items():
            total += len(str(k)) + 4 + _approx_json_len(v, depth + 1)
        return total
    return len(str(obj))


def _detect_fast_type(raw_line: bytes) -> bytes | None:
    """Inspect line prefix (or full line if short) for JSON 'type' field at C speed."""
    head = raw_line[:320]
    if b'"type":"GENERIC"' in head or b'"type": "GENERIC"' in head:
        return b"GENERIC"
    if b'"type":"SYSTEM_MESSAGE"' in head or b'"type": "SYSTEM_MESSAGE"' in head:
        return b"SYSTEM_MESSAGE"
    if b'"type":"USER_INPUT"' in head or b'"type": "USER_INPUT"' in head:
        return b"USER_INPUT"
    if b'"type":"PLANNER_RESPONSE"' in head or b'"type": "PLANNER_RESPONSE"' in head:
        return b"PLANNER_RESPONSE"
    if b'"type":"CHECKPOINT"' in head or b'"type": "CHECKPOINT"' in head:
        return b"CHECKPOINT"
    if b'"type":"ERROR_MESSAGE"' in head or b'"type": "ERROR_MESSAGE"' in head:
        return b"ERROR_MESSAGE"
    return None


_DATE_EPOCH_CACHE: dict[str, float] = {}


def _fast_iso_ts(raw: str) -> float:
    """Fast ISO-8601 UTC timestamp parser (~8x faster than datetime.fromisoformat on repeated dates)."""
    if len(raw) >= 19 and raw[10] == "T" and raw[-1] == "Z":
        date_part = raw[:10]
        base = _DATE_EPOCH_CACHE.get(date_part)
        if base is None:
            base = parse_iso_ts(date_part + "T00:00:00Z")
            if len(_DATE_EPOCH_CACHE) > 64:
                _DATE_EPOCH_CACHE.clear()
            _DATE_EPOCH_CACHE[date_part] = base
        if base > 0.0:
            try:
                hh = int(raw[11:13])
                mm = int(raw[14:16])
                ss = float(raw[17:-1])
                return base + hh * 3600 + mm * 60 + ss
            except ValueError:
                pass
    return parse_iso_ts(raw)


def _record_speed_from_bytes(state: TranscriptState, raw_line: bytes) -> None:
    if state.last_planner_ts > 0.0:
        m = _RE_CREATED_AT_BYTES.search(raw_line[:512])
        if m:
            entry_ts = _fast_iso_ts(m.group(1).decode("ascii", errors="ignore"))
            if entry_ts > 0.0:
                dt = entry_ts - state.last_planner_ts
                if state.last_planner_out >= 120 and 1.0 <= dt <= 60.0:
                    state.speed_samples.append(round(state.last_planner_out / dt, 1))
        state.last_planner_ts = 0.0
        state.last_planner_out = 0


def _extract_subagent_refs_bytes(
    state: TranscriptState,
    raw_line: bytes,
    source_tool: str,
    type_name: str = "",
    self_cid: str = "",
) -> None:
    regex = _RE_CHILD_CID_SYS_BYTES if source_tool == "system_message" else _RE_CHILD_CID_BYTES
    for m in regex.finditer(raw_line):
        cid = m.group(1).decode("ascii", errors="ignore").lower()
        if cid and cid != self_cid.lower() and cid not in state.child_refs:
            state.child_refs[cid] = ChildRef(
                child_id=cid,
                source_tool=source_tool,
                type_name=type_name,
            )


def _record_tool_stat(state: TranscriptState, tname: str, clen: float, is_trunc: bool) -> None:
    stat = state.cycle_tool_stats.get(tname)
    if stat is None:
        stat = ToolCycleStat()
        state.cycle_tool_stats[tname] = stat
    stat.calls += 1
    stat.raw_chars += clen
    stat.weighted_chars += clen * (2.5 if is_trunc else 1.0)
    if is_trunc:
        stat.truncated_count += 1


def apply_line_bytes(state: TranscriptState, raw_line: bytes, self_cid: str = "") -> None:
    """Process a single JSONL line using binary byte fast-paths where safe."""
    raw_line = raw_line.strip()
    if not raw_line:
        return

    fast_type = _detect_fast_type(raw_line)

    # --- Tier 1: Ultra-fast binary path for large GENERIC lines (85-95% of file bytes) ---
    if fast_type == b"GENERIC" and len(raw_line) >= 512 and b"Plan mode is off." not in raw_line[-128:]:
        state.step_count += 1
        _record_speed_from_bytes(state, raw_line)

        tname = state.pending_tool_queue.popleft() if state.pending_tool_queue else "__unattributed__"
        sub_type = ""
        if tname in _SUBAGENT_TOOLS:
            if state.pending_subagent_types:
                sub_type = state.pending_subagent_types.popleft()
            _extract_subagent_refs_bytes(state, raw_line, tname, sub_type, self_cid)

        tail = raw_line[-512:] if len(raw_line) > 512 else raw_line
        has_trunc_any = False
        has_trunc_content = False
        if b'"truncated_fields"' in tail and b'"truncated_fields":[]' not in tail and b'"truncated_fields": []' not in tail:
            has_trunc_any = bool(_RE_TRUNC_NONEMPTY_BYTES.search(tail))
            has_trunc_content = bool(has_trunc_any and _RE_TRUNC_CONTENT_BYTES.search(tail))
        if has_trunc_content:
            state.between_turns_truncated = True
        if b'"media"' in tail or b'"media"' in raw_line[:256]:
            if _RE_MEDIA_NONEMPTY_BYTES.search(tail) or _RE_MEDIA_NONEMPTY_BYTES.search(raw_line[:256]):
                state.between_turns_media = True

        clen = float(max(0, len(raw_line) - 160))
        weight = 2.5 if has_trunc_any else 1.0
        state.tool_io_chars += clen * weight
        _record_tool_stat(state, tname, clen, has_trunc_content or has_trunc_any)
        return

    # --- Tier 1: Ultra-fast binary path for routine SYSTEM_MESSAGE lines ---
    if (
        fast_type == b"SYSTEM_MESSAGE"
        and b"Plan mode is off" not in raw_line
        and b"[plan review]" not in raw_line
        and b"Plan mode is on" not in raw_line
        and len(raw_line) >= 256
    ):
        state.step_count += 1
        _record_speed_from_bytes(state, raw_line)
        if b"sender=" in raw_line or b"subagent=" in raw_line:
            _extract_subagent_refs_bytes(state, raw_line, "system_message", "", self_cid)
        clen = float(max(0, len(raw_line) - 140))
        state.tool_io_chars += clen
        return

    # --- Tier 1: Fast path for subsequent USER_INPUT lines ---
    if (
        fast_type == b"USER_INPUT"
        and state.first_user
        and b"USER_SETTINGS_CHANGE" not in raw_line
        and b'"media"' not in raw_line
        and len(raw_line) >= 256
    ):
        state.step_count += 1
        state.pending_tool_queue.clear()
        state.pending_subagent_types.clear()
        state.last_planner_ts = 0.0
        state.last_planner_out = 0
        state.msg_chars += float(max(0, len(raw_line) - 120))
        if state.orchestrator_active:
            state.orchestrator_phase = "plan"
        return

    # --- Tier 2: Exact JSON parse (decode UTF-8 directly to skip json.detect_encoding overhead) ---
    try:
        entry = json.loads(raw_line.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        try:
            entry = json.loads(raw_line.decode("utf-8", errors="replace"))
        except json.JSONDecodeError:
            return
    if not isinstance(entry, dict):
        return

    state.step_count += 1
    etype = entry.get("type")
    content = entry.get("content", "")
    clen = len(content) if isinstance(content, str) else _approx_json_len(content)

    if etype == "CHECKPOINT":
        state.checkpoint_count += 1
        if state.last_turn_ctx > 0:
            state.last_compact_before = state.last_turn_ctx
        state.msg_chars = float(clen)
        state.tool_io_chars = 0.0
        state.compacted_since_last_turn = True
        state.checkpoint_summary_chars = clen
        state.last_planner_ts = 0.0
        state.last_planner_out = 0
        state.reset_cycle_xray()
        return

    if etype == "ERROR_MESSAGE":
        state.cycle_error_count += 1
        state.last_planner_ts = 0.0
        state.last_planner_out = 0
        return

    if etype == "USER_INPUT":
        state.pending_tool_queue.clear()
        state.pending_subagent_types.clear()
        if not state.first_user:
            state.first_user = content if isinstance(content, str) else ""
            state.first_user_chars = clen
        state.msg_chars += clen
        state.last_planner_ts = 0.0
        state.last_planner_out = 0
        if entry.get("media"):
            state.between_turns_media = True
        text = content if isinstance(content, str) else ""
        if "USER_SETTINGS_CHANGE" in text and "Model Selection" in text:
            state.orchestrator_active = False
            state.orchestrator_phase = "single"
            state.planner_model = ""
            state.executor_model = ""
        elif state.orchestrator_active:
            state.orchestrator_phase = "plan"
        return

    if etype in ("GENERIC", "SYSTEM_MESSAGE"):
        if state.last_planner_ts > 0.0:
            entry_ts = parse_iso_ts(entry.get("created_at") or "")
            if entry_ts > 0.0:
                dt = entry_ts - state.last_planner_ts
                if state.last_planner_out >= 120 and 1.0 <= dt <= 60.0:
                    state.speed_samples.append(round(state.last_planner_out / dt, 1))
        state.last_planner_ts = 0.0
        state.last_planner_out = 0

        text = content if isinstance(content, str) else ""
        is_plan_off = (
            etype == "SYSTEM_MESSAGE"
            and "Plan mode is off: this turn runs on the execution model" in text
        ) or (etype == "GENERIC" and text.strip().endswith("Plan mode is off."))
        is_plan_on = etype == "SYSTEM_MESSAGE" and (
            "[plan review]" in text or "Plan mode is on" in text
        )

        if is_plan_off:
            state.orchestrator_active = True
            state.orchestrator_phase = "execute"
            if state.model:
                state.planner_model = state.model
        elif is_plan_on:
            state.orchestrator_active = True
            state.orchestrator_phase = "plan"

        if etype == "GENERIC":
            tname = state.pending_tool_queue.popleft() if state.pending_tool_queue else "__unattributed__"
            sub_type = ""
            if tname in _SUBAGENT_TOOLS:
                if state.pending_subagent_types:
                    sub_type = state.pending_subagent_types.popleft()
                _extract_subagent_refs_bytes(state, raw_line, tname, sub_type, self_cid)

            trunc_fields = entry.get("truncated_fields")
            has_trunc = bool(trunc_fields)
            if has_trunc and (
                (isinstance(trunc_fields, list) and "content" in trunc_fields)
                or not isinstance(trunc_fields, list)
            ):
                state.between_turns_truncated = True
            if entry.get("media"):
                state.between_turns_media = True

            weight = 2.5 if has_trunc else 1.0
            state.tool_io_chars += clen * weight
            _record_tool_stat(state, tname, float(clen), has_trunc)
        else:
            if "sender=" in text or "subagent=" in text:
                _extract_subagent_refs_bytes(state, raw_line, "system_message", "", self_cid)
            state.tool_io_chars += clen
        return

    if etype == "PLANNER_RESPONSE":
        prev_model = state.model
        new_model = entry.get("model") or prev_model
        if new_model:
            state.model = new_model
            if "orchestrator" in new_model.lower():
                state.orchestrator_active = True

        model_switch = bool(prev_model and new_model and new_model != prev_model)
        family_switch = bool(model_switch and model_family(prev_model) != model_family(new_model))
        if model_switch and state.orchestrator_phase != "single":
            state.orchestrator_active = True

        if state.orchestrator_active:
            if state.orchestrator_phase == "execute" and new_model:
                state.executor_model = new_model
            elif state.orchestrator_phase == "plan" and new_model:
                state.planner_model = new_model
        elif new_model and not state.planner_model:
            state.planner_model = new_model

        inp = int(entry.get("input_tokens") or 0)
        cache = int(entry.get("cache_read_tokens") or 0)
        out = int(entry.get("output_tokens") or 0)
        entry_ts = _fast_iso_ts(entry.get("created_at") or "") if out > 0 else 0.0

        was_compacted_pending = state.compacted_since_last_turn
        state.compacted_since_last_turn = False
        state.checkpoint_summary_chars = 0
        state.last_planner_ts = entry_ts if (entry_ts > 0.0 and out > 0) else 0.0
        state.last_planner_out = out if (entry_ts > 0.0 and out > 0) else 0
        state.total_output += out
        tot = inp + cache

        prev_turn = state.turns[-1] if state.turns else None
        turn_index = len(state.turns) + 1
        step_idx = int(entry.get("step_index") or state.step_count)

        # Record X-Ray turn spike & cache drop alert within the current compaction cycle
        if prev_turn is not None and not was_compacted_pending and prev_turn.compacted == state.checkpoint_count:
            delta = tot - prev_turn.total_context
            if delta >= 4_000:
                state.cycle_spikes.append(
                    TurnSpike(
                        turn_index=turn_index,
                        step=step_idx,
                        delta_tokens=delta,
                        total_context=tot,
                        trigger_tools=list(state.last_turn_tool_counts),
                        had_truncated_output=state.between_turns_truncated,
                        has_media=state.between_turns_media,
                        model_switch=model_switch,
                        family_switch=family_switch,
                    )
                )
            if prev_turn.total_context >= 8_000 and tot >= 8_000:
                prev_hit = (prev_turn.cache_tokens / prev_turn.total_context) * 100.0
                cur_hit = (cache / tot) * 100.0
                drop = prev_hit - cur_hit
                if (prev_hit >= 80.0 and cur_hit < 50.0) or drop >= 25.0:
                    if family_switch:
                        cause = "family_switch"
                    elif model_switch:
                        cause = "model_switch"
                    else:
                        cause = "prefix_invalidation"
                    state.cycle_cache_drops.append(
                        CacheDropAlert(
                            turn_index=turn_index,
                            step=step_idx,
                            prev_hit_pct=round(prev_hit, 1),
                            cur_hit_pct=round(cur_hit, 1),
                            drop_pct=round(drop, 1),
                            cause=cause,
                            from_model=prev_turn.model,
                            to_model=new_model,
                            wasted_uncached_tokens=inp,
                        )
                    )

        state.between_turns_truncated = False
        state.between_turns_media = False
        state.last_turn_ctx = tot
        if tot > state.peak_context:
            state.peak_context = tot
        if not state.first_turn_ctx and tot > 0:
            state.first_turn_ctx = tot
            state.first_turn_family = model_family(new_model)

        state.msg_chars += clen

        # Reset pending tool queue for this planner turn's tool_calls
        state.pending_tool_queue.clear()
        state.pending_subagent_types.clear()
        tool_calls = entry.get("tool_calls")
        if tool_calls and isinstance(tool_calls, list):
            state.tool_io_chars += _approx_json_len(tool_calls)
            names: list[str] = []
            for tc in tool_calls:
                if not isinstance(tc, dict):
                    continue
                tname = str(tc.get("name") or "unknown")
                names.append(tname)
                state.pending_tool_queue.append(tname)
                if tname in _SUBAGENT_TOOLS:
                    args = tc.get("args")
                    t_hint = ""
                    if isinstance(args, dict):
                        t_hint = str(args.get("TypeName") or args.get("action") or "")[:32]
                    state.pending_subagent_types.append(t_hint)
            if len(names) == 1:
                state.last_turn_tool_counts = names
            elif names:
                counts = Counter(names)
                state.last_turn_tool_counts = [
                    f"{n} ×{c}" if c > 1 else n for n, c in counts.most_common(4)
                ]
            else:
                state.last_turn_tool_counts = []
        else:
            state.last_turn_tool_counts = []

        state.turns.append(
            TurnRecord(
                step=step_idx,
                model=new_model,
                input_tokens=inp,
                cache_tokens=cache,
                output_tokens=out,
                total_context=tot,
                compacted=state.checkpoint_count,
                model_switch=model_switch,
                family_switch=family_switch,
            )
        )


def _normalize_cache_key(path: Path) -> str:
    return os.path.normcase(os.path.normpath(str(path)))


class TranscriptLRUCache:
    """Bounded LRU cache with head-fingerprint & inode verification against file rewrite."""

    def __init__(self, max_entries: int = DEFAULT_LRU_CAPACITY) -> None:
        self.max_entries = max(1, max_entries)
        self._cache: OrderedDict[str, TranscriptState] = OrderedDict()

    def __len__(self) -> int:
        return len(self._cache)

    def clear(self) -> None:
        self._cache.clear()

    def load(
        self,
        path: Path,
        st_stat: os.stat_result | None = None,
        self_cid: str = "",
    ) -> TranscriptState:
        key = _normalize_cache_key(path)
        try:
            st = st_stat or path.stat()
        except OSError:
            return TranscriptState()

        cached = self._cache.get(key)
        if (
            cached is not None
            and not cached.has_partial_tail
            and cached.mtime_ns == st.st_mtime_ns
            and cached.size == st.st_size
            and (cached.file_ino == 0 or st.st_ino == 0 or cached.file_ino == st.st_ino)
        ):
            self._cache.move_to_end(key)
            return cached

        try:
            with open(path, "rb") as f:
                fst = os.fstat(f.fileno())
                fsize = fst.st_size
                fino = fst.st_ino

                # Verify head fingerprint + inode + size before incremental seek
                can_resume = False
                head_sample = b""
                if (
                    cached is not None
                    and cached.offset > 0
                    and fsize >= cached.offset
                    and (cached.file_ino == 0 or fino == 0 or cached.file_ino == fino)
                ):
                    head_sample = f.read(min(HEAD_FP_BYTES, fsize))
                    if (
                        cached.head_fp_len > 0
                        and len(head_sample) >= cached.head_fp_len
                        and head_sample[: cached.head_fp_len] == cached.head_fp
                    ):
                        can_resume = True

                if can_resume and cached is not None:
                    state = cached
                    if len(head_sample) > state.head_fp_len:
                        state.head_fp = head_sample[:HEAD_FP_BYTES]
                        state.head_fp_len = len(state.head_fp)
                    f.seek(state.offset)
                    start_offset = state.offset
                else:
                    state = TranscriptState()
                    f.seek(0)
                    head_sample = f.read(min(HEAD_FP_BYTES, fsize))
                    state.head_fp = head_sample
                    state.head_fp_len = len(head_sample)
                    f.seek(0)
                    start_offset = 0

                # Stream in 256 KiB chunks up to exact fstat size (low peak RAM + C-speed split)
                remaining = fsize - start_offset
                cur_offset = start_offset
                has_partial = False
                first_at_zero = start_offset == 0
                carry = b""

                while remaining > 0:
                    chunk = f.read(min(262_144, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                    buf = carry + chunk
                    nl = buf.rfind(b"\n")
                    if nl == -1:
                        carry = buf
                        continue
                    complete = buf[: nl + 1]
                    carry = buf[nl + 1 :]
                    cur_offset += len(complete)
                    for raw_line in complete.splitlines():
                        if first_at_zero:
                            first_at_zero = False
                            if raw_line.startswith(b"\xef\xbb\xbf"):
                                raw_line = raw_line[3:]
                        if raw_line:
                            apply_line_bytes(state, raw_line, self_cid=self_cid)

                if carry:
                    has_partial = True

                state.offset = cur_offset
                state.has_partial_tail = has_partial
                state.mtime_ns = fst.st_mtime_ns
                state.size = fsize
                state.file_ino = fino
                if not state.resolved_path:
                    try:
                        rp = path.resolve()
                        state.resolved_path = str(rp)
                        state.resolved_uri = rp.as_uri()
                    except Exception:
                        state.resolved_path = str(path)
                        state.resolved_uri = ""

            self._cache[key] = state
            self._cache.move_to_end(key)
            while len(self._cache) > self.max_entries:
                self._cache.popitem(last=False)
            return state
        except OSError:
            return cached if cached is not None else TranscriptState()

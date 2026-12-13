"""Core data models and constants for Antigravity Context Monitor."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

APP_URI = "ui://context-monitor/app.html"
SERVER_VERSION = "3.0.0"
HEAD_FP_BYTES = 256
DEFAULT_LRU_CAPACITY = 64
MAX_SUBAGENT_DEPTH = 2
MAX_SUBAGENTS = 16


@dataclass(slots=True)
class TurnRecord:
    step: int
    model: str
    input_tokens: int
    cache_tokens: int
    output_tokens: int
    total_context: int
    compacted: int
    model_switch: bool
    family_switch: bool

    def __getitem__(self, key: str) -> Any:
        mapping = {
            "step": self.step,
            "model": self.model,
            "input": self.input_tokens,
            "cache": self.cache_tokens,
            "output": self.output_tokens,
            "totalContext": self.total_context,
            "compacted": self.compacted,
            "modelSwitch": self.model_switch,
            "familySwitch": self.family_switch,
        }
        return mapping[key]

    def get(self, key: str, default: Any = None) -> Any:
        try:
            return self[key]
        except KeyError:
            return default


@dataclass(slots=True)
class ToolCycleStat:
    calls: int = 0
    raw_chars: float = 0.0
    weighted_chars: float = 0.0
    truncated_count: int = 0


@dataclass(slots=True)
class TurnSpike:
    turn_index: int
    step: int
    delta_tokens: int
    total_context: int
    trigger_tools: list[str]
    had_truncated_output: bool
    has_media: bool
    model_switch: bool
    family_switch: bool


@dataclass(slots=True)
class CacheDropAlert:
    turn_index: int
    step: int
    prev_hit_pct: float
    cur_hit_pct: float
    drop_pct: float
    cause: str
    from_model: str
    to_model: str
    wasted_uncached_tokens: int


@dataclass(slots=True)
class ChildRef:
    child_id: str
    source_tool: str = "invoke_subagent"
    type_name: str = ""


@dataclass(slots=True)
class TranscriptState:
    # File state & anti-rewrite fingerprint
    mtime_ns: int = 0
    size: int = 0
    file_ino: int = 0
    offset: int = 0
    head_fp: bytes = b""
    head_fp_len: int = 0
    has_partial_tail: bool = False
    resolved_path: str = ""
    resolved_uri: str = ""

    # Core session telemetry (v2.x compatible)
    step_count: int = 0
    first_user: str = ""
    first_user_chars: int = 0
    first_turn_ctx: int = 0
    first_turn_family: str = ""
    model: str = ""
    turns: list[TurnRecord] = field(default_factory=list)
    total_output: int = 0
    checkpoint_count: int = 0
    last_compact_before: int = 0
    peak_context: int = 0
    msg_chars: float = 0.0
    tool_io_chars: float = 0.0
    last_turn_ctx: int = 0
    orchestrator_active: bool = False
    orchestrator_phase: str = "single"
    planner_model: str = ""
    executor_model: str = ""
    compacted_since_last_turn: bool = False
    checkpoint_summary_chars: int = 0
    last_planner_ts: float = 0.0
    last_planner_out: int = 0
    speed_samples: deque[float] = field(default_factory=lambda: deque(maxlen=10))

    # v3.0.0 Context X-Ray (reset on CHECKPOINT)
    cycle_start_turn_idx: int = 0
    pending_tool_queue: deque[str] = field(default_factory=deque)
    pending_subagent_types: deque[str] = field(default_factory=deque)
    last_turn_tool_counts: list[str] = field(default_factory=list)
    between_turns_truncated: bool = False
    between_turns_media: bool = False
    cycle_tool_stats: dict[str, ToolCycleStat] = field(default_factory=dict)
    cycle_spikes: list[TurnSpike] = field(default_factory=list)
    cycle_cache_drops: list[CacheDropAlert] = field(default_factory=list)
    cycle_error_count: int = 0

    # v3.0.0 Subagent Lineage (persisted across whole session)
    child_refs: dict[str, ChildRef] = field(default_factory=dict)

    def reset_cycle_xray(self) -> None:
        self.cycle_start_turn_idx = len(self.turns)
        self.pending_tool_queue.clear()
        self.pending_subagent_types.clear()
        self.last_turn_tool_counts.clear()
        self.between_turns_truncated = False
        self.between_turns_media = False
        self.cycle_tool_stats.clear()
        self.cycle_spikes.clear()
        self.cycle_cache_drops.clear()
        self.cycle_error_count = 0

    def __getitem__(self, key: str) -> Any:
        return getattr(self, key)

    def get(self, key: str, default: Any = None) -> Any:
        return getattr(self, key, default)


@dataclass(frozen=True, slots=True)
class LSSnapshot:
    labels: dict[str, str] = field(default_factory=dict)
    conv_meta: dict[str, dict[str, Any]] = field(default_factory=dict)
    quotas: dict[str, dict[str, Any]] = field(default_factory=dict)
    model_configs: tuple[dict[str, Any], ...] = ()
    grouped_models: tuple[dict[str, Any], ...] = ()
    model_sort_order: tuple[str, ...] = ()
    labels_ts: float = 0.0
    conv_meta_ts: float = 0.0
    wall_ts: float = 0.0
    generation: int = 0
    healthy: bool = False


@dataclass(slots=True)
class IndexedTranscript:
    cid: str
    path: Path
    mtime: float
    mtime_ns: int
    size: int
    st_stat: os.stat_result | None = None

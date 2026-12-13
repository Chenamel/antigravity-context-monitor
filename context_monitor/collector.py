"""High-speed directory indexer, lock probe, revision short-circuit, and stats collector."""

from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path
from typing import Any

from .analytics import build_quota_matrix, build_session_view, build_subagent_lineage
from .ls_client import LSBackgroundRefresher, get_ag_dir
from .models import IndexedTranscript, TranscriptState
from .transcript import TranscriptLRUCache

if os.name == "nt":
    import ctypes
    from ctypes import wintypes

    _kernel32 = ctypes.windll.kernel32
    _CreateFileW = _kernel32.CreateFileW
    _CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.LPVOID,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    _CreateFileW.restype = wintypes.HANDLE
    _CloseHandle = _kernel32.CloseHandle
    _CloseHandle.argtypes = [wintypes.HANDLE]
    _CloseHandle.restype = wintypes.BOOL
    _GetLastError = _kernel32.GetLastError
    _GetLastError.restype = wintypes.DWORD
    _INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
    _GENERIC_READ = 0x80000000
    _OPEN_EXISTING = 3
    _ERROR_SHARING_VIOLATION = 32
    fcntl = None
else:
    import fcntl


def is_session_open(presence_dir: Path, cid: str) -> bool:
    """Cross-platform read-only check whether Antigravity holds a presence lock for cid."""
    lock_path = presence_dir / f"{cid}.lock"
    if not lock_path.exists():
        return False
    if os.name == "nt":
        # Open with dwShareMode=0 (exclusive read probe); if host holds handle, returns ERROR_SHARING_VIOLATION (32)
        h = _CreateFileW(str(lock_path), _GENERIC_READ, 0, None, _OPEN_EXISTING, 0, None)
        if h == _INVALID_HANDLE_VALUE:
            err = _GetLastError()
            return err == _ERROR_SHARING_VIOLATION
        _CloseHandle(h)
        return False
    if fcntl is not None:
        try:
            with open(lock_path, "rb") as f:
                try:
                    fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fcntl.flock(f.fileno(), fcntl.LOCK_UN)
                    return False
                except BlockingIOError:
                    return True
        except PermissionError:
            return True
        except OSError:
            return False
    return False


def scan_presence_locks(presence_dir: Path) -> set[str]:
    """Single os.scandir over presence/ returning all lock file cids (0 syscalls for non-present cids)."""
    lock_cids: set[str] = set()
    try:
        with os.scandir(presence_dir) as it:
            for entry in it:
                name = entry.name
                if name.endswith(".lock"):
                    lock_cids.add(name[:-5])
    except OSError:
        pass
    return lock_cids


class BrainDirectoryIndex:
    """mtime_ns-aware directory index with Hot-Set fast path (avoids full glob every 2s)."""

    FULL_RESCAN_TTL = 15.0
    BG_STAT_TTL = 1.0

    def __init__(self) -> None:
        self._brain_dir: str = ""
        self._dir_mtime_ns: int = -1
        self._last_full_scan: float = 0.0
        self._last_bg_stat: float = 0.0
        self._entries: dict[str, IndexedTranscript] = {}
        self._top_cids: list[str] = []

    def clear(self) -> None:
        self._brain_dir = ""
        self._dir_mtime_ns = -1
        self._last_full_scan = 0.0
        self._last_bg_stat = 0.0
        self._entries.clear()
        self._top_cids.clear()

    def get_candidates(
        self,
        brain_dir: Path,
        conv_meta: dict[str, dict[str, Any]],
        lock_cids: set[str],
        requested_cid: str | None = None,
        force_rescan: bool = False,
    ) -> list[tuple[int, float, Path, str, os.stat_result]]:
        bstr = str(brain_dir)
        now_mono = time.monotonic()
        try:
            dir_mtime_ns = os.stat(bstr).st_mtime_ns
        except OSError:
            self._entries.clear()
            self._top_cids.clear()
            return []

        need_full = (
            force_rescan
            or bstr != self._brain_dir
            or dir_mtime_ns != self._dir_mtime_ns
            or (now_mono - self._last_full_scan) >= self.FULL_RESCAN_TTL
            or not self._entries
        )

        if need_full:
            self._full_scan(bstr, dir_mtime_ns, now_mono)
            self._last_bg_stat = now_mono
        else:
            # Always re-stat the active top-1 session, requested_cid, and any RUNNING sessions (0ms lag).
            # Re-stat the remaining top-12 background sessions at most once per BG_STAT_TTL (1.0s).
            hot_cids: set[str] = set()
            if self._top_cids:
                hot_cids.add(self._top_cids[0])
            if requested_cid:
                hot_cids.add(requested_cid)
            for cid_k, meta_v in conv_meta.items():
                if meta_v.get("runState") == "RUN_STATE_RUNNING":
                    hot_cids.add(cid_k)
            if (now_mono - self._last_bg_stat) >= self.BG_STAT_TTL:
                hot_cids.update(self._top_cids[:12])
                hot_cids.update(conv_meta.keys())
                self._last_bg_stat = now_mono

            for cid in hot_cids:
                item = self._entries.get(cid)
                t_path = (
                    item.path
                    if item is not None
                    else Path(bstr) / cid / ".system_generated" / "logs" / "transcript.jsonl"
                )
                try:
                    st = os.stat(t_path)
                    self._entries[cid] = IndexedTranscript(
                        cid=cid,
                        path=t_path,
                        mtime=st.st_mtime,
                        mtime_ns=st.st_mtime_ns,
                        size=st.st_size,
                        st_stat=st,
                    )
                except OSError:
                    if item is not None:
                        self._entries.pop(cid, None)

        candidates: list[tuple[int, float, Path, str, os.stat_result]] = []
        for item in self._entries.values():
            if item.st_stat is None:
                continue
            meta = conv_meta.get(item.cid)
            is_running = 1 if (meta and meta.get("runState") == "RUN_STATE_RUNNING") else 0
            ts = max(item.mtime, meta.get("updateTs", 0.0) if meta else 0.0)
            candidates.append((is_running, ts, item.path, item.cid, item.st_stat))

        candidates.sort(key=lambda c: (c[0], c[1]), reverse=True)
        self._top_cids = [c[3] for c in candidates[:20]]
        return candidates

    def _full_scan(self, bstr: str, dir_mtime_ns: int, now_mono: float) -> None:
        new_entries: dict[str, IndexedTranscript] = {}
        try:
            with os.scandir(bstr) as it:
                for entry in it:
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    cid = entry.name
                    t_str = os.path.join(entry.path, ".system_generated", "logs", "transcript.jsonl")
                    try:
                        st = os.stat(t_str)
                    except OSError:
                        continue
                    new_entries[cid] = IndexedTranscript(
                        cid=cid,
                        path=Path(t_str),
                        mtime=st.st_mtime,
                        mtime_ns=st.st_mtime_ns,
                        size=st.st_size,
                        st_stat=st,
                    )
        except OSError:
            pass
        self._brain_dir = bstr
        self._dir_mtime_ns = dir_mtime_ns
        self._last_full_scan = now_mono
        self._entries = new_entries


class TelemetryCollector:
    """Coordinates directory indexing, LRU transcript cache, LS snapshot, and revision short-circuit."""

    LOCK_PROBE_TTL = 1.5

    def __init__(
        self,
        refresher: LSBackgroundRefresher | None = None,
        transcript_cache: TranscriptLRUCache | None = None,
        dir_index: BrainDirectoryIndex | None = None,
    ) -> None:
        self.refresher = refresher or LSBackgroundRefresher()
        self.transcript_cache = transcript_cache or TranscriptLRUCache()
        self.dir_index = dir_index or BrainDirectoryIndex()
        self._presence_dir_str: str = ""
        self._presence_mtime_ns: int = -1
        self._lock_cids_cache: set[str] = set()
        self._open_cids_cache: set[str] = set()
        self._open_cids_ts: float = 0.0
        self._last_hb_key: tuple[Any, ...] | None = None
        self._last_full_sec: int = -1
        self._last_revision: str = ""
        self._last_full_result: dict[str, Any] | None = None

    def _get_open_locks(self, presence_dir: Path, force_refresh: bool) -> tuple[set[str], set[str]]:
        pstr = str(presence_dir)
        now_mono = time.monotonic()
        try:
            pmtime = os.stat(pstr).st_mtime_ns
        except OSError:
            self._presence_dir_str = pstr
            self._presence_mtime_ns = -1
            self._lock_cids_cache = set()
            self._open_cids_cache = set()
            return set(), set()

        dir_changed = pstr != self._presence_dir_str or pmtime != self._presence_mtime_ns
        if force_refresh or dir_changed:
            self._lock_cids_cache = scan_presence_locks(presence_dir)
            self._presence_dir_str = pstr
            self._presence_mtime_ns = pmtime

        if force_refresh or dir_changed or (now_mono - self._open_cids_ts) >= self.LOCK_PROBE_TTL:
            open_cids: set[str] = set()
            for lcid in self._lock_cids_cache:
                if is_session_open(presence_dir, lcid):
                    open_cids.add(lcid)
            self._open_cids_cache = open_cids
            self._open_cids_ts = now_mono

        return self._lock_cids_cache, self._open_cids_cache

    def collect_stats(
        self,
        conversation_id: str | None = None,
        chart_range: str = "auto",
        force_refresh: bool = False,
        known_revision: str | None = None,
    ) -> dict[str, Any]:
        ag_dir = get_ag_dir()
        brain_dir = ag_dir / "brain"
        presence_dir = ag_dir / "presence"
        now_wall = time.time()

        snap = self.refresher.get_snapshot(force_refresh=force_refresh)
        labels = snap.labels
        conv_meta = snap.conv_meta
        quotas = snap.quotas

        lock_cids, open_cids = self._get_open_locks(presence_dir, force_refresh=force_refresh)

        candidates = self.dir_index.get_candidates(
            brain_dir=brain_dir,
            conv_meta=conv_meta,
            lock_cids=lock_cids,
            requested_cid=conversation_id,
            force_rescan=force_refresh,
        )

        # Ultra-fast pre-view fingerprint short-circuit (skips 13x build_session_view + quota_matrix on steady-state polls)
        top_sig = tuple((c[0], c[3], c[4].st_mtime_ns, c[4].st_size) for c in candidates[:12])
        req_sig: tuple[int, int] | None = None
        if conversation_id:
            req_entry = self.dir_index._entries.get(conversation_id)
            if req_entry is not None:
                req_sig = (req_entry.mtime_ns, req_entry.size)
        due_flags = tuple(
            (k, bool(0 < (q.get("resetTs") or 0) <= now_wall))
            for k, q in quotas.items()
        ) if quotas else ()
        min_bucket = int(now_wall // 60) if quotas else 0
        hb_key = (
            str(ag_dir),
            conversation_id or "",
            chart_range,
            snap.generation,
            due_flags,
            min_bucket,
            frozenset(open_cids),
            top_sig,
            req_sig,
        )
        if not force_refresh and self._last_hb_key == hb_key and self._last_revision:
            if known_revision and known_revision == self._last_revision:
                return {
                    "revision": self._last_revision,
                    "notModified": True,
                }
            if not known_revision and self._last_full_result is not None and int(now_wall) == self._last_full_sec:
                return self._last_full_result

        conversations: list[dict[str, Any]] = []
        top_level: list[tuple[Path, str, os.stat_result, float, bool, TranscriptState]] = []
        selected: tuple[Path, str, os.stat_result, float, bool, TranscriptState] | None = None
        running_sessions: list[dict[str, Any]] = []

        for idx, (is_running, ts, p, cid, st) in enumerate(candidates):
            # Early exit once we have 12 conversations, selected target, and passed running prefix
            if (
                len(conversations) >= 12
                and (selected is not None or not conversation_id)
                and is_running == 0
            ):
                break
            if idx >= 30 and cid != conversation_id:
                if is_running == 0 and selected is not None:
                    break
                continue

            meta = conv_meta.get(cid)
            state = self.transcript_cache.load(p, st_stat=st, self_cid=cid)
            has_user = bool(state.first_user)
            is_open = cid in open_cids

            if not has_user and meta is None:
                if conversation_id and cid == conversation_id:
                    selected = (p, cid, st, ts, is_open, state)
                continue

            top_level.append((p, cid, st, ts, is_open, state))
            summary = build_session_view(
                state,
                cid,
                labels,
                quotas,
                meta,
                ts,
                is_open,
                include_details=False,
                now_wall=now_wall,
            )

            if len(conversations) < 12:
                conversations.append(
                    {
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
                    }
                )

            if is_running and len(running_sessions) < 3:
                running_sessions.append(
                    {
                        "conversationId": summary["conversationId"],
                        "fallbackId": summary["fallbackId"],
                        "title": summary["title"],
                    }
                )

            if conversation_id and cid == conversation_id:
                selected = (p, cid, st, ts, is_open, state)

        if selected is None and top_level:
            selected = top_level[0]

        # Resolve runningOther properly even when multiple sessions are running concurrently
        selected_cid = selected[1] if selected is not None else ""
        running_other = next(
            (r for r in running_sessions if r["conversationId"] != selected_cid),
            None,
        )

        # Build lightweight active summary FIRST so we can compute revision & short-circuit
        active_light: dict[str, Any] | None = None
        if selected is not None:
            sp, scid, sst, sts, sopen, sstate = selected
            active_light = build_session_view(
                sstate,
                scid,
                labels,
                quotas,
                conv_meta.get(scid),
                sts,
                sopen,
                transcript_path=sp,
                include_details=False,
                now_wall=now_wall,
            )

        quota_matrix = build_quota_matrix(
            snap,
            self.refresher.burn_tracker,
            active_model=active_light["model"] if active_light else "",
            planner_model=active_light["orchestrator"]["plannerModel"] if active_light else "",
            executor_model=active_light["orchestrator"]["executorModel"] if active_light else "",
            now_wall=now_wall,
        )

        # Compute deterministic revision from lightweight scalars
        if active_light and active_light.get("quota"):
            q = active_light["quota"]
            q_win = q.get("window", "")
            q_min = (q.get("remainingSec") or 0) // 60 if q_win == "7d" else 0
            quota_rev = f"{q['remainingPct']}:{q_win}:{q.get('resetTime', '')}:{int(bool(q.get('resetPending')))}:{q_min}"
        else:
            quota_rev = ""

        matrix_rev = ""
        if quota_matrix and quota_matrix.get("pools"):
            matrix_rev = ",".join(
                f"{p['poolId']}:{p['remainingPct']}:{int(p['resetPending'])}:{p['window']}"
                for p in quota_matrix["pools"]
            )

        child_rev = ""
        if selected is not None:
            child_rev = str(len(selected[5].child_refs))

        rev_parts = [
            active_light["conversationId"] if active_light else "",
            str(active_light["stepCount"]) if active_light else "0",
            str(active_light["currentContextTokens"]) if active_light else "0",
            active_light["runState"] if active_light else "",
            active_light["model"] if active_light else "",
            active_light["orchestrator"]["phase"] if active_light else "",
            str(int(active_light.get("compactedPending", False))) if active_light else "0",
            str(active_light.get("outputTokPerSec") or "") if active_light else "",
            quota_rev,
            matrix_rev,
            child_rev,
            chart_range,
        ] + [
            f"{c['conversationId'][:8]}:{c['currentContextTokens']}:{c['runState']}:{int(c['isOpen'])}"
            for c in conversations[:8]
        ]
        revision = hashlib.sha1("|".join(rev_parts).encode("utf-8")).hexdigest()[:12]

        # Ultra-lean notModified short-circuit (~46 bytes structuredContent!)
        if known_revision and not force_refresh and known_revision == revision:
            self._last_hb_key = hb_key
            self._last_revision = revision
            return {
                "revision": revision,
                "notModified": True,
            }

        # Full details build only when revision actually changed
        active: dict[str, Any] | None = None
        if selected is not None:
            sp, scid, sst, sts, sopen, sstate = selected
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
                now_wall=now_wall,
            )
            subagents, sub_rollup = build_subagent_lineage(
                root_cid=scid,
                root_state=sstate,
                brain_dir=brain_dir,
                labels=labels,
                conv_meta=conv_meta,
                open_cids=open_cids,
                load_state_fn=lambda path, cid: self.transcript_cache.load(path, self_cid=cid),
            )
            active["subagents"] = subagents
            active["subagentRollup"] = sub_rollup

        result = {
            "revision": revision,
            "notModified": False,
            "active": active,
            "conversations": conversations,
            "runningOther": running_other,
            "quotaMatrix": quota_matrix,
        }
        self._last_hb_key = hb_key
        self._last_full_sec = int(now_wall)
        self._last_revision = revision
        self._last_full_result = result
        return result

"""Non-blocking Language Server client with Keep-Alive, backoff, and quota burn tracking."""

from __future__ import annotations

import http.client
import json
import os
import threading
import time
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any

from .models import LSSnapshot

_LABELS_TTL = 10.0
_QUOTA_DUE_TTL = 2.0
_CONV_META_TTL = 2.5
_MIN_BACKOFF = 1.0
_MAX_BACKOFF = 30.0


def get_ag_dir() -> Path:
    appdata = os.environ.get("ANTIGRAVITY_APP_DATA_DIR")
    if appdata:
        return Path(appdata)
    return Path.home() / ".gemini" / "antigravity"


def _normalize_addr(addr: str | None) -> str | None:
    if not addr:
        return None
    if addr.startswith("localhost:"):
        return "127.0.0.1:" + addr[len("localhost:") :]
    return addr


def parse_iso_ts(raw: str) -> float:
    if not raw:
        return 0.0
    try:
        return datetime.fromisoformat(raw.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def _split_host_port(addr: str) -> tuple[str, int] | None:
    if ":" not in addr:
        return None
    host, port_s = addr.rsplit(":", 1)
    try:
        return host, int(port_s)
    except ValueError:
        return None


class QuotaBurnTracker:
    """In-memory ring buffer tracking session-level quota burn per pool."""

    def __init__(self, maxlen: int = 360) -> None:
        self._maxlen = maxlen
        self._lock = threading.Lock()
        self._history: dict[str, deque[tuple[float, float, str, float]]] = {}
        self._reset_detected: dict[str, bool] = {}

    def record(self, pool_key: str, now_ts: float, pct: float, reset_time: str, reset_ts: float) -> None:
        with self._lock:
            dq = self._history.get(pool_key)
            if dq is None:
                dq = deque(maxlen=self._maxlen)
                self._history[pool_key] = dq
                dq.append((now_ts, pct, reset_time, reset_ts))
                self._reset_detected[pool_key] = False
                return

            if dq:
                last_ts, last_pct, last_reset_time, last_reset_ts = dq[-1]
                rolled = (
                    last_reset_ts > 0
                    and reset_ts > 0
                    and reset_ts > last_reset_ts + 60.0
                ) or (pct > last_pct + 0.5)
                if rolled:
                    dq.clear()
                    dq.append((now_ts, pct, reset_time, reset_ts))
                    self._reset_detected[pool_key] = True
                    return

                # Throttle writes unless value changed meaningfully or >= 30s elapsed
                if (
                    abs(pct - last_pct) < 0.05
                    and (now_ts - last_ts) < 30.0
                    and reset_time == last_reset_time
                ):
                    return

            dq.append((now_ts, pct, reset_time, reset_ts))

    def get_burn(self, pool_key: str) -> dict[str, Any] | None:
        with self._lock:
            dq = self._history.get(pool_key)
            if not dq or len(dq) < 2:
                return None
            t0, p0, _, _ = dq[0]
            t1, p1, _, _ = dq[-1]
            elapsed_sec = max(0.0, t1 - t0)
            delta_pct = round(p1 - p0, 1)
            reset_det = self._reset_detected.get(pool_key, False)
            if elapsed_sec < 60.0 or delta_pct > -0.1:
                return None
            elapsed_min = max(1, int(round(elapsed_sec / 60.0)))
            rate_per_hour = round(delta_pct / (elapsed_sec / 3600.0), 1)
            est_deplete_min: int | None = None
            if rate_per_hour < -0.1 and p1 > 0:
                est_deplete_min = max(1, int(round((p1 / abs(rate_per_hour)) * 60.0)))
            return {
                "deltaPct": delta_pct,
                "elapsedMin": elapsed_min,
                "ratePerHour": rate_per_hour,
                "estDepleteMin": est_deplete_min,
                "sampleCount": len(dq),
                "resetDetected": reset_det,
            }

    def clear(self) -> None:
        with self._lock:
            self._history.clear()
            self._reset_detected.clear()


class LSClient:
    """Keep-Alive loopback HTTP client for Antigravity Language Server."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cached_ls: tuple[str, str] | None = None
        self._conn: http.client.HTTPConnection | None = None
        self._conn_addr: str = ""

    def reset_connection(self) -> None:
        with self._lock:
            self._close_conn_unlocked()
            self._cached_ls = None

    def _close_conn_unlocked(self) -> None:
        if self._conn is not None:
            try:
                self._conn.close()
            except Exception:
                pass
            self._conn = None
            self._conn_addr = ""

    def discover(self) -> tuple[str | None, str | None]:
        if os.environ.get("ANTIGRAVITY_DISABLE_LS") == "1":
            return None, None
        addr = _normalize_addr(os.environ.get("ANTIGRAVITY_LS_ADDRESS"))
        csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN")
        if addr and csrf:
            return addr, csrf

        with self._lock:
            if self._cached_ls is not None:
                return self._cached_ls

        daemon = get_ag_dir() / "daemon"
        if not daemon.is_dir():
            return None, None

        hubs: list[tuple[float, Path]] = []
        try:
            with os.scandir(daemon) as it:
                for entry in it:
                    if entry.name.startswith("hub_") and entry.name.endswith(".json") and entry.is_file():
                        try:
                            hubs.append((entry.stat().st_mtime, Path(entry.path)))
                        except OSError:
                            continue
        except OSError:
            return None, None

        hubs.sort(key=lambda item: item[0], reverse=True)
        for _, h in hubs[:6]:
            try:
                d = json.loads(h.read_text(encoding="utf-8"))
                port = d.get("httpPort")
                token = d.get("csrfToken")
                if not port or not token:
                    continue
                cand = f"127.0.0.1:{int(port)}"
                conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=0.3)
                try:
                    conn.request("GET", "/healthz")
                    resp = conn.getresponse()
                    resp.read()
                    if resp.status == 200:
                        with self._lock:
                            self._cached_ls = (cand, str(token))
                        return cand, str(token)
                finally:
                    conn.close()
            except Exception:
                continue
        return None, None

    def call(
        self,
        service: str,
        method: str,
        body: dict[str, Any],
        extra_headers: dict[str, str] | None = None,
    ) -> dict[str, Any] | None:
        addr, csrf = self.discover()
        if not addr or not csrf:
            return None
        hp = _split_host_port(addr)
        if hp is None:
            return None
        host, port = hp
        headers = {
            "Content-Type": "application/json",
            "Connection": "keep-alive",
            "x-codeium-csrf-token": csrf,
            "x-antigravity-csrf-token": csrf,
        }
        if extra_headers:
            headers.update(extra_headers)
        payload = json.dumps(body, separators=(",", ":")).encode("utf-8")
        path = f"/{service}/{method}"

        with self._lock:
            for attempt in range(2):
                try:
                    if self._conn is None or self._conn_addr != addr:
                        self._close_conn_unlocked()
                        self._conn = http.client.HTTPConnection(host, port, timeout=1.2)
                        self._conn_addr = addr
                    self._conn.request("POST", path, body=payload, headers=headers)
                    resp = self._conn.getresponse()
                    raw = resp.read()
                    if resp.status != 200:
                        if attempt == 0:
                            self._close_conn_unlocked()
                            continue
                        return None
                    return json.loads(raw)
                except Exception:
                    self._close_conn_unlocked()
                    if attempt == 1:
                        self._cached_ls = None
                        return None
        return None


def _parse_user_status(
    status: dict[str, Any],
) -> tuple[dict[str, str], dict[str, dict[str, Any]], tuple[dict[str, Any], ...], tuple[dict[str, Any], ...], tuple[str, ...]]:
    labels: dict[str, str] = {}
    quotas: dict[str, dict[str, Any]] = {}
    safe_configs: list[dict[str, Any]] = []
    safe_groups: list[dict[str, Any]] = []
    sort_order: list[str] = []

    cascade = status.get("userStatus", {}).get("cascadeModelConfigData", {})
    if not isinstance(cascade, dict):
        return labels, quotas, (), (), ()

    for c in cascade.get("clientModelConfigs") or []:
        if not isinstance(c, dict):
            continue
        mid = c.get("modelId")
        lbl = c.get("label")
        if mid and lbl:
            labels[mid] = lbl
            labels[mid.lower()] = lbl
        q = c.get("quotaInfo")
        q_entry: dict[str, Any] | None = None
        if mid and isinstance(q, dict) and ("remainingFraction" in q or "resetTime" in q):
            try:
                frac = max(0.0, min(1.0, float(q.get("remainingFraction", 0.0))))
                reset_str = str(q.get("resetTime") or "")
                q_entry = {
                    "remainingFraction": frac,
                    "resetTime": reset_str,
                    "resetTs": parse_iso_ts(reset_str),
                }
                quotas[mid] = q_entry
                quotas[mid.lower()] = q_entry
            except (TypeError, ValueError):
                q_entry = None
        if mid:
            safe_configs.append(
                {
                    "modelId": str(mid),
                    "label": str(lbl or ""),
                    "quotaInfo": q_entry,
                    "tagTitle": str(c.get("tagTitle") or ""),
                }
            )

    for g in cascade.get("groupedModels") or []:
        if not isinstance(g, dict):
            continue
        disp = str(g.get("displayName") or "")
        mids: list[str] = []
        for item in g.get("models") or g.get("modelIds") or []:
            if isinstance(item, str):
                mids.append(item)
            elif isinstance(item, dict) and item.get("modelId"):
                mids.append(str(item["modelId"]))
        if disp or mids:
            safe_groups.append({"displayName": disp, "modelIds": tuple(mids)})

    for s in cascade.get("clientModelSorts") or []:
        if not isinstance(s, dict):
            continue
        for grp in s.get("groups") or []:
            if not isinstance(grp, dict):
                continue
            for lbl in grp.get("modelLabels") or []:
                if isinstance(lbl, str) and lbl not in sort_order:
                    sort_order.append(lbl)

    return labels, quotas, tuple(safe_configs), tuple(safe_groups), tuple(sort_order)


def _parse_conversations(convs: dict[str, Any]) -> dict[str, dict[str, Any]]:
    conv_meta: dict[str, dict[str, Any]] = {}
    for c in convs.get("conversations") or []:
        if not isinstance(c, dict):
            continue
        cid = c.get("id")
        if not cid:
            continue
        ann = c.get("annotations") or {}
        st = c.get("state") or {}
        md = c.get("metadata") or {}
        title = (ann.get("title") or st.get("summary") or "").strip()
        run_state = st.get("runState") or "RUN_STATE_IDLE"
        upd_ts = parse_iso_ts(st.get("updateTime") or "")
        create_ts = parse_iso_ts(md.get("createTime") or "")
        root_cid = str(md.get("rootConversationId") or "")
        conv_meta[cid] = {
            "title": title,
            "runState": run_state,
            "updateTs": upd_ts,
            "createTs": create_ts,
            "rootConversationId": root_cid,
        }
    return conv_meta


def has_due_quota_reset(quotas: dict[str, dict[str, Any]], now_wall: float) -> bool:
    for q in quotas.values():
        reset_ts = q.get("resetTs") or 0.0
        if reset_ts > 0 and now_wall >= reset_ts - 2.0:
            return True
    return False


class LSBackgroundRefresher:
    """Async daemon refresher so hot-path collect_stats() never blocks on LS RPC."""

    def __init__(self, client: LSClient | None = None, burn_tracker: QuotaBurnTracker | None = None) -> None:
        self.client = client or LSClient()
        self.burn_tracker = burn_tracker or QuotaBurnTracker()
        self._snapshot = LSSnapshot()
        self._cond = threading.Condition()
        self._thread: threading.Thread | None = None
        self._stop_flag = False
        self._force_flag = False
        self._fail_count = 0
        self._next_retry_mono = 0.0
        self._last_daemon_mtime_ns = 0
        self._last_force_done_seq = 0
        self._force_req_seq = 0
        self._cold_waited = False

    @property
    def snapshot(self) -> LSSnapshot:
        return self._snapshot

    def start(self) -> None:
        with self._cond:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_flag = False
            self._thread = threading.Thread(
                target=self._run_loop,
                name="ag-ls-refresher",
                daemon=True,
            )
            self._thread.start()

    def stop(self) -> None:
        with self._cond:
            self._stop_flag = True
            self._cond.notify_all()
        t = self._thread
        if t is not None and t.is_alive():
            t.join(timeout=0.5)
        self.client.reset_connection()

    def _daemon_dir_mtime_ns(self) -> int:
        try:
            return (get_ag_dir() / "daemon").stat().st_mtime_ns
        except OSError:
            return 0

    def _has_ls_possible(self) -> bool:
        if os.environ.get("ANTIGRAVITY_DISABLE_LS") == "1":
            return False
        if os.environ.get("ANTIGRAVITY_LS_ADDRESS") and os.environ.get("ANTIGRAVITY_CSRF_TOKEN"):
            return True
        return (get_ag_dir() / "daemon").is_dir()

    def get_snapshot(self, force_refresh: bool = False) -> LSSnapshot:
        if not self._has_ls_possible():
            return self._snapshot
        self.start()
        if force_refresh:
            with self._cond:
                self._force_flag = True
                self._fail_count = 0
                self._next_retry_mono = 0.0
                self._force_req_seq += 1
                target_seq = self._force_req_seq
                self._cond.notify_all()
                deadline = time.monotonic() + 0.6
                while self._last_force_done_seq < target_seq and not self._stop_flag:
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        break
                    self._cond.wait(timeout=rem)
            return self._snapshot

        # Cold start brief grace wait ONCE so first frame has titles/quotas if LS responds quickly
        if self._snapshot.generation == 0 and not self._cold_waited:
            with self._cond:
                self._cold_waited = True
                deadline = time.monotonic() + 0.25
                while self._snapshot.generation == 0 and self._fail_count == 0 and not self._stop_flag:
                    rem = deadline - time.monotonic()
                    if rem <= 0:
                        break
                    self._cond.wait(timeout=rem)
        return self._snapshot

    def refresh_once_sync(self, force_refresh: bool = False) -> LSSnapshot:
        """Execute one refresh cycle synchronously (used by background thread & tests)."""
        now_mono = time.monotonic()
        now_wall = time.time()
        snap = self._snapshot

        labels = snap.labels
        quotas = snap.quotas
        model_configs = snap.model_configs
        grouped_models = snap.grouped_models
        model_sort_order = snap.model_sort_order
        labels_ts = snap.labels_ts
        conv_meta = snap.conv_meta
        conv_meta_ts = snap.conv_meta_ts

        quota_ttl = _QUOTA_DUE_TTL if has_due_quota_reset(quotas, now_wall) else _LABELS_TTL
        need_labels = force_refresh or (now_mono - labels_ts > quota_ttl) or not labels
        need_convs = force_refresh or (now_mono - conv_meta_ts > _CONV_META_TTL)

        any_attempt = False
        any_success = False

        if need_labels:
            any_attempt = True
            status = self.client.call("exa.language_server_pb.LanguageServerService", "GetUserStatus", {})
            if status:
                parsed_labels, parsed_quotas, parsed_cfgs, parsed_groups, parsed_sorts = _parse_user_status(status)
                if parsed_labels or parsed_cfgs:
                    labels = parsed_labels
                    quotas = parsed_quotas
                    model_configs = parsed_cfgs
                    grouped_models = parsed_groups
                    model_sort_order = parsed_sorts
                    labels_ts = now_mono
                    any_success = True
                    self._record_pool_burns(parsed_cfgs, now_wall)

        if need_convs:
            any_attempt = True
            convs = self.client.call(
                "product.v1.ConversationService",
                "ListConversations",
                {"pageSize": 30},
                {"Connect-Protocol-Version": "1"},
            )
            if convs is not None:
                conv_meta = _parse_conversations(convs)
                conv_meta_ts = now_mono
                any_success = True

        if any_attempt:
            if any_success:
                self._fail_count = 0
                self._next_retry_mono = 0.0
                self._snapshot = LSSnapshot(
                    labels=labels,
                    conv_meta=conv_meta,
                    quotas=quotas,
                    model_configs=model_configs,
                    grouped_models=grouped_models,
                    model_sort_order=model_sort_order,
                    labels_ts=labels_ts,
                    conv_meta_ts=conv_meta_ts,
                    wall_ts=now_wall,
                    generation=snap.generation + 1,
                    healthy=True,
                )
            else:
                self._fail_count += 1
                backoff = min(_MAX_BACKOFF, _MIN_BACKOFF * (2 ** min(self._fail_count - 1, 5)))
                self._next_retry_mono = now_mono + backoff
                self._last_daemon_mtime_ns = self._daemon_dir_mtime_ns()
                if snap.healthy:
                    self._snapshot = LSSnapshot(
                        labels=snap.labels,
                        conv_meta=snap.conv_meta,
                        quotas=snap.quotas,
                        model_configs=snap.model_configs,
                        grouped_models=snap.grouped_models,
                        model_sort_order=snap.model_sort_order,
                        labels_ts=snap.labels_ts,
                        conv_meta_ts=snap.conv_meta_ts,
                        wall_ts=snap.wall_ts,
                        generation=snap.generation,
                        healthy=False,
                    )
        return self._snapshot

    def _record_pool_burns(self, model_configs: tuple[dict[str, Any], ...], now_wall: float) -> None:
        seen_pools: set[str] = set()
        for cfg in model_configs:
            q = cfg.get("quotaInfo")
            if not q:
                continue
            mid = (cfg.get("modelId") or "").lower()
            if "claude" in mid:
                fam = "claude"
            elif "gemini" in mid or "orchestrator" in mid:
                fam = "gemini"
            elif "gpt" in mid:
                fam = "gpt"
            else:
                fam = "other"
            reset_str = q.get("resetTime") or ""
            frac = float(q.get("remainingFraction", 0.0))
            pool_key = f"{fam}:{reset_str or 'noreset'}"
            if pool_key in seen_pools:
                continue
            seen_pools.add(pool_key)
            self.burn_tracker.record(
                pool_key=fam,
                now_ts=now_wall,
                pct=round(frac * 100.0, 1),
                reset_time=reset_str,
                reset_ts=float(q.get("resetTs") or 0.0),
            )

    def _run_loop(self) -> None:
        while True:
            with self._cond:
                if self._stop_flag:
                    return
                force = self._force_flag
                req_seq = self._force_req_seq
                self._force_flag = False

            now_mono = time.monotonic()
            if not force and self._fail_count > 0 and now_mono < self._next_retry_mono:
                cur_dm = self._daemon_dir_mtime_ns()
                if cur_dm != 0 and cur_dm != self._last_daemon_mtime_ns:
                    self._fail_count = 0
                    self._next_retry_mono = 0.0
                    self._last_daemon_mtime_ns = cur_dm
                else:
                    wait_s = min(1.0, max(0.05, self._next_retry_mono - now_mono))
                    with self._cond:
                        if not self._stop_flag and not self._force_flag:
                            self._cond.wait(timeout=wait_s)
                    continue

            try:
                self.refresh_once_sync(force_refresh=force)
            except Exception:
                self._fail_count += 1
                self._next_retry_mono = time.monotonic() + min(
                    _MAX_BACKOFF, _MIN_BACKOFF * (2 ** min(self._fail_count - 1, 5))
                )

            with self._cond:
                if force:
                    self._last_force_done_seq = max(self._last_force_done_seq, req_seq)
                self._cond.notify_all()
                if self._stop_flag:
                    return
                if self._force_flag:
                    continue
                now_mono = time.monotonic()
                snap = self._snapshot
                quota_ttl = (
                    _QUOTA_DUE_TTL
                    if has_due_quota_reset(snap.quotas, time.time())
                    else _LABELS_TTL
                )
                next_labels = (snap.labels_ts + quota_ttl) - now_mono if snap.labels_ts else 0.0
                next_convs = (snap.conv_meta_ts + _CONV_META_TTL) - now_mono if snap.conv_meta_ts else 0.0
                if self._fail_count > 0:
                    wait_s = min(1.0, max(0.05, self._next_retry_mono - now_mono))
                else:
                    wait_s = max(0.1, min(next_labels, next_convs))
                self._cond.wait(timeout=wait_s)

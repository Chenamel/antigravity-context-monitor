# Changelog

All notable changes to **Antigravity Context Monitor** are documented in this file.

## [3.0.0] - 2026-04-19

### Architecture & Performance
- **Modular Pure-Stdlib Backend (`context_monitor/`)**: Split the monolithic `server.py` into `models.py`, `ls_client.py`, `transcript.py`, `analytics.py`, `collector.py`, and `protocol.py` while keeping `server.py` as a backward-compatible thin entrypoint with zero external Python dependencies.
- **~100× Faster Steady-State Polling (`26.41 ms → 0.25–0.27 ms`)**:
  - Replaced full-directory `glob` scans with an `mtime_ns`-aware `BrainDirectoryIndex` (active/running sessions re-stat on every poll; background sessions throttled to 1.0s TTL).
  - Cached Windows/POSIX presence lock probes (`1.5s` TTL + `presence/` `mtime_ns` invalidation).
  - Moved Language Server discovery and RPC (`GetUserStatus` / `ListConversations`) onto a non-blocking daemon thread (`LSBackgroundRefresher`) with a single cold-start grace wait so LS hangs never stall the hot path.
  - Added pre-view fingerprint short-circuiting and bounded LRU transcript caching (`64` entries) with 512-byte head-fingerprint rewrite detection.
- **424.5× Smaller Steady-State Polling Payload (`19,528 B → 46 B`)**: Added optional `known_revision` parameter to `get_context_stats` returning a 46-byte `{"revision":"...","notModified":true}` heartbeat when unchanged (100% backward-compatible with full calls).
- **13.36× Lower Cold-Start Peak Memory (`19.8 MB → 1.48 MB`)**: Added Tier-1 binary-prefiltered `GENERIC` / `SYSTEM_MESSAGE` / `USER_INPUT` fast paths (skipping `json.loads` on large tool-output lines) and 256 KiB chunked streaming reads (~21.65 ms / ~435 MB/s on a 9.41 MB, 1,000-turn transcript).
- **14.36× Smaller Single-File UI (`715,943 B → 49,847 B` raw; `160,248 B → 16,852 B` gzip-9)**: Replaced the bundled `@modelcontextprotocol/ext-apps` + `zod` runtime (`664.5 KB` minified alone) with a wire-compatible, zero-dependency SEP-1865 `postMessage` client (`ui/src/mcp_client.ts`, `6.2 KB` minified), split and minified CSS (`ui/src/styles.css`), added differential DOM patching, local 1-second quota countdown ticking, and 60fps SVG hover crosshairs.

### New Telemetry & Diagnostics
- **All-Model Quota Matrix**: Displays every model pool returned by `GetUserStatus` with remaining percentage, active window (`5h` / `24h` / `7d`), reset countdown, depleted/pending-reset highlighting, and collapsible narrow-pane summary.
- **Context X-Ray & Compaction ETA**: Estimates remaining turns until auto-compaction from recent cycle growth, surfaces top token-growth turn spikes (`Δtokens`), top context-consuming tools (with truncation weighting), and cache-hit drop alerts (`family_switch` / `model_switch` / `prefix_invalidation`).
- **Subagent Lineage & Rollup**: Parses `invoke_subagent` / `swarm` / `manage_subagents` child conversation references and `ListConversations` ancestry to roll up child context and output tokens (auto-hidden when no subagents exist).
- **Session Quota Burn & Zero-Privacy Markdown Diagnostic Digest**: Tracks in-process quota burn rate in a bounded ring buffer and provides a one-click Copy Diagnostic Summary button stripped of prompts, titles, paths, emails, and full UUIDs.

### Inherited v2.3.1 Quota Reset Fixes
- Preserved `_QUOTA_DUE_TTL = 2.0s` due-quota fast polling, `resetPending` detection when `resetTs <= now`, `force_refresh` cache bypass, `quotaInfo` percentage clamping, and `quota_rev` invalidation.

### Testing, CI & Packaging
- Added 127 automated tests (117 pure-stdlib Python unit/red-team tests + 10 Node.js SEP-1865 wire-equivalence, EN/ZH i18n parity, and privacy-leakage tests).
- Added GitHub Actions CI matrix (Ubuntu + Windows, Python 3.10–3.14, Node 20).
- Added reproducible `scripts/benchmark.py` and end-to-end isolated release verification (`scripts/verify_release_dryrun.py`), plus `-TargetDir` / `ANTIGRAVITY_PLUGIN_DIR` support in `install.ps1` and `install.sh`.

## [2.3.0] - 2026-03-31

- Initial public release with automatic model/compaction ceiling detection, post-compaction reset tracking, Orchestrator dual-model phase detection, 5h/24h/7d quota countdowns, interactive SVG context growth curve, 4-tier responsive layout, and EN/ZH-CN localization.

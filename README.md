<div align="center">

<img src="assets/logo.svg" width="88" height="88" alt="Antigravity Context Monitor Logo" />

# Antigravity Context Monitor

**Real-time context window, All-Model quota matrix, Context X-Ray, subagent lineage, and Orchestrator telemetry for Google Antigravity.**

[English](README.md) | [简体中文](README.zh-CN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![MCP Apps](https://img.shields.io/badge/MCP-Apps%20(SEP--1865)-10B981)](https://github.com/modelcontextprotocol/ext-apps)
[![Zero Dependencies](https://img.shields.io/badge/Runtime%20Deps-Zero-6366F1)](#architecture)
[![UI Bundle](https://img.shields.io/badge/app.html-49.8%20KB-0EA5E9)](#v300-benchmarks)

</div>

---

## Gallery

### Full-Page Dashboard (Light Theme)
![Full-Page Dashboard](assets/screenshots/en-dashboard-light.png)

### Side Pane Modes (Dark Theme + Hover Tooltip & Ultra-Narrow HUD)

| Dark Side Pane & Interactive Hover Tooltip | Ultra-Narrow HUD (`~230px`) |
| :---: | :---: |
| ![Dark Mode & Hover Tooltip](assets/screenshots/en-pane-dark.png) | ![Ultra-Narrow HUD](assets/screenshots/en-pane-narrow.png) |

---

## Why Context Monitor?

Google Antigravity's CLI exposes `/context`, while the desktop app and IDE do not yet show a persistent context telemetry gauge in the UI. **Context Monitor** fills that gap as a zero-dependency **MCP App** plugin that runs attached to Antigravity and renders directly inside the **Auxiliary Side Pane**, **Left Sidebar**, or **Inline Chat**.

### Key Features (v3.0.0)

- **All-Model Quota Matrix & Live Burn Rate** — Displays every model pool returned by `GetUserStatus` (Gemini, Claude, etc.) with remaining percentage, active window (`5h` / `24h` / `7d`), local 1-second reset countdowns, `resetPending` refresh handling, and in-process session quota burn tracking (e.g., `-14% / 28m`). Collapses to a 1-line summary in narrow side panes and expands to a full matrix in wide/full-page views.
- **Context X-Ray & Compaction ETA** — Estimates remaining turns until auto-compaction from recent cycle growth with risk color coding, surfaces the top token-growth turn spikes (`Δtokens`), ranks the heaviest context-consuming tools (weighting truncated outputs), and flags prompt-cache hit-rate drops (`family_switch`, `model_switch`, or `prefix_invalidation`).
- **Subagent Lineage & Rollup** — Parses `invoke_subagent` / `swarm` / `manage_subagents` child conversation references and `ListConversations` ancestry to aggregate child context and output tokens alongside the parent session (hidden automatically when no subagents are present).
- **One-Click Diagnostic Digest (Zero Privacy Leakage)** — Copies a structured Markdown health summary for long-session postmortems with zero prompts, conversation titles, file paths, emails, or full UUIDs.
- **Automatic Model & Compaction Ceiling Detection** — Identifies Gemini 4 / 3.8 (`1M` window, `~500K` auto-compact), Claude 5.5 (`1M / 500K`), legacy Claude (`200K / 160K`), and GPT-OSS (`128K / 100K`), self-calibrating upward if observed tokens exceed static presets.
- **Instant Post-Compaction Reset & Orchestrator Dual-Model Tracking** — Reflects `/compact` `CHECKPOINT` resets immediately, tracks Plan → Execute phase transitions (`Orchestrator · Plan` vs `Orchestrator · Execute`), and marks same-family vs cross-family tokenizer switches on the interactive curve.
- **Interactive Context Growth Chart** — `Auto` / `Cycle` / `50` / `All` turn ranges, 60fps non-occluding hover crosshair and tooltip, one-click `Copy /compact` at `≥ 85%`, trajectory log drawer, and multi-session pin/auto-follow switching.
- **4-Tier Responsive Layout** — Cleanly adapts from an ultra-narrow monitoring HUD (`≤ 245px`) to a wide 2-column full-page dashboard (`≥ 680px`) in both English and Chinese.

---

## v3.0.0 Benchmarks

Measured via `python scripts/benchmark.py` on identical synthetic fixtures (`80` sessions, `20` presence locks, `9.41 MB` / `1,000`-turn transcript, local LS network mocked out):

| Metric | v2.3.0 | v3.0.0 | Improvement |
| --- | ---: | ---: | ---: |
| `app.html` raw size | `715,943 B` | `49,847 B` | **14.36× smaller** |
| `app.html` gzip-9 size | `160,248 B` | `16,852 B` | **9.51× smaller** |
| Steady-state `collect_stats()` (full) | `26.407 ms` | `0.245 ms` | **107.65× faster** |
| Steady-state `collect_stats()` (`notModified` hb) | `26.407 ms` | `0.266 ms` | **99.33× faster** |
| Steady-state poll JSON payload | `19,528 B` | `46 B` | **424.5× smaller** |
| 9.41 MB cold-start peak memory (`tracemalloc`) | `19,837.6 KB` | `1,484.7 KB` | **13.36× lower** |
| 9.41 MB cold-start parse latency | `26.32 ms` | `21.65 ms` | **1.22× faster** (~435 MB/s) |

> **Why cold-start parse floors at ~21.6 ms**: Tier-1 binary prefiltering already skips `json.loads()` on 100% of large `GENERIC` tool-output lines (cutting peak RAM 13.36×). The remaining ~21.6 ms is dominated by C-level file read + `splitlines()` (~7.8 ms) and `json.loads()` on the 1,000 `PLANNER_RESPONSE` lines (~7.3 ms) plus X-Ray/subagent analytics (~6.5 ms) — near the pure-CPython stdlib throughput ceiling.

---

## Quick Install

### Prerequisites

- **Google Antigravity** (Desktop App or IDE)
- **Python 3.10+** (standard library only — **no `pip install` required**; `app.html` is pre-built)

### Option 1: Download Release ZIP (Recommended — No Git required)

1. Download **`antigravity-context-monitor-v3.0.0.zip`** from [**Releases**](https://github.com/Chenamel/antigravity-context-monitor/releases/latest) and extract it.
2. Run the installer for your OS:
   - **Windows (PowerShell)**:
     ```powershell
     cd antigravity-context-monitor-v3.0.0
     .\scripts\install.ps1
     ```
   - **macOS / Linux**:
     ```bash
     cd antigravity-context-monitor-v3.0.0
     chmod +x scripts/install.sh
     ./scripts/install.sh
     ```

### Option 2: Git Clone

```bash
git clone https://github.com/Chenamel/antigravity-context-monitor.git
cd antigravity-context-monitor
```

Then run `.\scripts\install.ps1` (Windows) or `./scripts/install.sh` (macOS/Linux). Both scripts also accept `-TargetDir <path>` (PowerShell), `<path>` (bash), or `ANTIGRAVITY_PLUGIN_DIR` for isolated installs.

> **Note:** By default, the installers copy the plugin to `~/.gemini/config/plugins/context-monitor/` and configure `mcp_config.json` with your detected Python executable (`python` on Windows, `python3` on macOS/Linux). Antigravity discovers new plugins automatically — no restart required.

---

## Usage

1. Open the **Auxiliary Side Pane** (`+` button in the top-right pane) and select **Context Monitor**, or launch it from the **Left Sidebar**.
2. By default, **Auto** mode tracks whichever conversation is currently `RUNNING` or most recently updated.
3. Click the **session title** at the top of the card (or any row in **Recent Sessions**) to pin and inspect a specific conversation; click **Pinned · Resume** to return to auto-tracking.
4. Expand **Quota Matrix**, **Context X-Ray**, or **Subagents** in wide/dashboard views (or click the compact summary bar in narrow side panes), and use **Copy Digest** for a sanitized Markdown telemetry snapshot.

---

## Architecture

```text
Antigravity Host (Aux Pane / Sidebar / Chat)
  │  Zero-Dep SEP-1865 MCP Apps JSON-RPC (postMessage + stdio)
  │  app.html (49.8 KB single file, known_revision -> 46 B notModified heartbeat)
  ▼
server.py -> context_monitor/ (Pure Python 3.10+ stdlib, ~0.25 ms warm)
  ├── protocol.py       ──► stdio JSON-RPC framing & tool/resource handlers
  ├── collector.py      ──► mtime_ns BrainDirectoryIndex, cached lock probes, revision short-circuit
  ├── ls_client.py      ──► Non-blocking daemon LSBackgroundRefresher (127.0.0.1, proxy-bypassed)
  │                         ├── GetUserStatus (60s TTL / 2s due-quota TTL) -> All-Model Quota Matrix
  │                         └── ListConversations (2.5s TTL) -> Titles, RUN_STATE_RUNNING & lineage
  ├── transcript.py     ──► Tier-1 binary-prefiltered incremental JSONL parser + 64-entry LRU + head-fp
  └── analytics.py      ──► Context X-Ray, Compaction ETA, Subagent Rollup, Quota Burn ring buffer
```

- **No external runtime dependencies**: Backend uses Python's standard library only; `app.html` ships pre-built with a zero-dependency SEP-1865 client.
- **Local-only & privacy-safe**: Reads only your local Antigravity brain logs and loopback Language Server endpoints; nothing is sent externally.

---

## Known Platform Boundaries

- **Main Chat Tab Switching**: Antigravity's MCP App sandbox (`openLink` for `http/https`, `toggle-aux-pane` for `file://`) and `ConversationService` do not expose an API to switch the main Antigravity chat window to another conversation. Clicking a session inside Context Monitor switches the telemetry view within the panel itself.
- **Category Breakdown & Tool Attribution**: Antigravity logs exact `input_tokens`, `cache_read_tokens`, and `output_tokens` per turn, while the 4-way category split (`System Prompt`, `Tool Schemas`, `Messages`, `Tool Output`) and per-tool Context X-Ray shares are estimated from Turn-1 baseline and character volume since the latest `CHECKPOINT`.
- **Quota Burn Rate Scope**: Session burn tracking lives in an in-process memory ring buffer for the lifetime of the running `server.py` process (no disk persistence).

---

## Development, Testing & Building

```bash
# Run Python stdlib test suite (117 tests)
python -m unittest discover -s tests -p "test_*.py" -v

# Build app.html & run Node wire-equivalence / i18n / privacy tests (10 tests)
cd ui && npm install && node build.mjs --meta && node --test test/mcp_client.wire.test.mjs

# Run reproducible v2.3.0 vs v3.0.0 benchmark
python scripts/benchmark.py

# Package release ZIP & run isolated end-to-end stdio verification
python scripts/verify_release_dryrun.py
```

Passing `--install` to `node build.mjs` copies `app.html` directly to `~/.gemini/config/plugins/context-monitor/app.html`.

---

## License

[MIT](LICENSE)

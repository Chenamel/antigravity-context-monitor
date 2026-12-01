<div align="center">

<img src="assets/logo.svg" width="88" height="88" alt="Antigravity Context Monitor Logo" />

# Antigravity Context Monitor

**Real-time context window, Orchestrator dual-model phase, and quota telemetry for Google Antigravity.**

[English](README.md) | [简体中文](README.zh-CN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![MCP Apps](https://img.shields.io/badge/MCP-Apps%20(SEP--1865)-10B981)](https://github.com/modelcontextprotocol/ext-apps)
[![Zero Dependencies](https://img.shields.io/badge/Runtime%20Deps-Zero-6366F1)](#architecture)

</div>

---

## Why Context Monitor?

Google Antigravity's CLI exposes `/context`, while the desktop app and IDE do not yet show a persistent context telemetry gauge in the UI. **Context Monitor** fills that gap as a lightweight, zero-dependency **MCP App** plugin that runs attached to Antigravity and renders directly inside the **Auxiliary Side Pane**, **Left Sidebar**, or **Inline Chat**.

### Key Features

- **Automatic Model & Compaction Ceiling Detection** — Automatically identifies Gemini 4 / 3.8 (`1M` window, `~500K` auto-compact threshold), Claude 5.5 (`1M / 500K`), legacy Claude (`200K / 160K`), and GPT-OSS (`128K / 100K`), with real-time self-calibration if observed tokens exceed static bounds.
- **Orchestrator Dual-Model Tracking** — Detects Plan/Execute transitions (`Orchestrator · Plan` vs `Orchestrator · Execute`), displays the planner → executor model pair, and highlights model-switch points on the context chart.
- **Live Quota & Cache Telemetry** — Pulls remaining model quota & reset time from Antigravity's local Language Server, alongside prompt-cache hit rate and compaction checkpoint history.
- **Interactive Context Growth Chart** —
  - **Auto / Manual Turn Ranges**: `Auto` (smartly focuses on the active compaction cycle for 500+ turn sessions), `Cycle`, `50`, and `All`.
  - **Hover Crosshair & Tooltip**: Move across the curve to inspect exact turn number, token count, active model, compaction resets, and model-switch markers.
- **Deep Antigravity Integrations**:
  - **One-Click `/compact`**: Appears automatically when context usage reaches `≥ 85%` (in auto-follow conversation mode).
  - **One-Click Trajectory Log**: Opens the raw `transcript.jsonl` directly in an Antigravity side-pane file tab.
  - **Multi-Session Switcher**: Auto-follows the running or most recently active session, or lets you pin any recent session in one click.
- **Zero-Flicker & Fast** — Incremental `(mtime_ns, size)` byte-offset transcript parsing, local IPv4 RPC caching (`~15 ms` warm), `revision`-gated DOM updates, and automatic pause when hidden.
- **Automatic i18n & Theme Sync** — Follows Antigravity's host locale (`zh-CN` / `en`) and Light/Dark theme variables automatically.

---

## Quick Install

### Prerequisites

- **Google Antigravity** (Desktop App or IDE)
- **Python 3.10+** (standard library only — **no `pip install` required**; `app.html` is pre-built)

### Windows (PowerShell)

```powershell
git clone https://github.com/Chenamel/antigravity-context-monitor.git
cd antigravity-context-monitor
.\scripts\install.ps1
```

### macOS / Linux

```bash
git clone https://github.com/Chenamel/antigravity-context-monitor.git
cd antigravity-context-monitor
chmod +x scripts/install.sh
./scripts/install.sh
```

> **Note:** The installers copy the plugin to `~/.gemini/config/plugins/context-monitor/` and configure `mcp_config.json` with your detected Python executable (`python` on Windows, `python3` on macOS/Linux). Antigravity discovers new plugins automatically — no restart required.

### Manual Install

Copy `plugin.json`, `mcp_config.json`, `server.py`, `app.html`, and `assets/logo.svg` into `~/.gemini/config/plugins/context-monitor/`. If you are on Windows, ensure `mcp_config.json` uses `"command": "python"`.

---

## Usage

1. Open the **Auxiliary Side Pane** (`+` button in the top-right pane) and select **Context Monitor**, or launch it from the **Left Sidebar**.
2. By default, **Auto** mode tracks whichever conversation is currently `RUNNING` or most recently updated.
3. Click the **session title** at the top of the card (or any row in **Recent Sessions**) to pin and inspect a specific conversation; click **Pinned · Resume** to return to auto-tracking.
4. Use the chart range selector (**Auto** / **Cycle** / **50** / **All**) to zoom into the current compaction cycle or view the entire session history.

---

## Architecture

```text
Antigravity Host (Aux Pane / Sidebar / Chat)
  │  MCP Apps JSON-RPC (postMessage + stdio)
  ▼
server.py (Pure Python stdlib, ~15 ms warm)
  ├── Local LS RPC (127.0.0.1, proxy-bypassed)
  │     ├── GetUserStatus (60s TTL) ──► Model labels & quotaInfo
  │     └── ListConversations (2.5s TTL) ──► Titles & RUN_STATE_RUNNING
  └── Incremental Transcript Reader
        ├── ~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl
        └── ~/.gemini/antigravity/presence/*.lock (read-only open status check)
```

- **No external runtime dependencies**: `server.py` uses Python's standard library only.
- **Local-only**: Reads only your local Antigravity brain logs and loopback Language Server endpoints; nothing is sent externally.

---

## Known Platform Boundaries

- **Main Chat Tab Switching**: Antigravity's MCP App sandbox (`openLink` for `http/https`, `toggle-aux-pane` for `file://`) and `ConversationService` do not expose an API to switch the main Antigravity chat window to another conversation. Clicking a session inside Context Monitor switches the telemetry view within the panel itself.
- **Category Breakdown**: Antigravity logs exact `input_tokens`, `cache_read_tokens`, and `output_tokens` per turn, while the 4-way category split (`System Prompt`, `Tool Schemas`, `Messages`, `Tool Output`) is estimated from Turn-1 baseline and character volume since the latest `CHECKPOINT`.

---

## Development & Building the UI

To modify the frontend UI (`ui/src/app.ts` or `ui/src/i18n.ts`), Node.js 18+ is required:

```bash
cd ui
npm install
node build.mjs --install
```

`node build.mjs` bundles `@modelcontextprotocol/ext-apps` and TypeScript into the self-contained `app.html`. Passing `--install` also copies `app.html` directly to `~/.gemini/config/plugins/context-monitor/app.html`.

---

## License

[MIT](LICENSE)

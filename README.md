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

## Gallery

### Full-Page Dashboard (Light Theme)
![Full-Page Dashboard](assets/screenshots/en-dashboard-light.png)

### Side Pane Modes (Dark Theme + Hover Tooltip & Ultra-Narrow HUD)

| Dark Side Pane & Interactive Hover Tooltip | Ultra-Narrow HUD (`~230px`) |
| :---: | :---: |
| ![Dark Mode & Hover Tooltip](assets/screenshots/en-pane-dark.png) | ![Ultra-Narrow HUD](assets/screenshots/en-pane-narrow.png) |

---

## Why Context Monitor?

Google Antigravity's CLI exposes `/context`, while the desktop app and IDE do not yet show a persistent context telemetry gauge in the UI. **Context Monitor** fills that gap as a lightweight, zero-dependency **MCP App** plugin that runs attached to Antigravity and renders directly inside the **Auxiliary Side Pane**, **Left Sidebar**, or **Inline Chat**.

### Key Features

- **Automatic Model & Compaction Ceiling Detection** — Automatically identifies Gemini 4 / 3.8 (`1M` window, `~500K` auto-compact threshold), Claude 5.5 (`1M / 500K`), legacy Claude (`200K / 160K`), and GPT-OSS (`128K / 100K`), with real-time self-calibration if observed tokens exceed static bounds.
- **Instant Post-Compaction Reset** — Immediately reflects `/compact` `CHECKPOINT` resets in both the gauge and growth curve without waiting for the next model turn.
- **Orchestrator Dual-Model Tracking** — Detects Plan/Execute transitions (`Orchestrator · Plan` vs `Orchestrator · Execute`), displays the planner → executor model pair, and highlights model-switch points on the context chart.
- **Live Quota & Throughput Telemetry** — Automatically detects `5h` / `24h` / `7d` quota windows with reset countdowns, rolling median `~tok/s` generation speed, prompt-cache hit rate, and compaction checkpoint history.
- **Interactive Context Growth Chart** —
  - **Auto / Manual Turn Ranges**: `Auto` (smartly focuses on the active compaction cycle for 500+ turn sessions), `Cycle`, `50`, and `All`, with smooth directional slide transitions.
  - **Non-Occluding Hover Crosshair & Tooltip**: Floating tooltip above the curve lets you inspect exact turn number, token count, active model, compaction resets, and cross-family tokenizer switches without covering the line.
- **Deep Antigravity Integrations**:
  - **One-Click `Copy /compact`**: Appears automatically when context usage reaches `≥ 85%`.
  - **Trajectory Log Drawer**: Attempts to open `transcript.jsonl` in an Antigravity side-pane tab and falls back seamlessly to a built-in trajectory table with one-click path copying.
  - **Multi-Session Switcher**: Auto-follows the running or most recently active session, or lets you pin any recent session in one click.
- **4-Tier Responsive Layout** — Adapts cleanly from an ultra-narrow monitoring HUD (`≤ 245px`) to a wide 2-column full-page dashboard (`≥ 680px`), in both English and Chinese.
- **Zero-Flicker & Fast** — Incremental `(mtime_ns, size)` byte-offset transcript parsing, local IPv4 RPC caching (`~15 ms` warm), `revision`-gated DOM updates, and automatic pause when hidden.

---

## Quick Install

### Prerequisites

- **Google Antigravity** (Desktop App or IDE)
- **Python 3.10+** (standard library only — **no `pip install` required**; `app.html` is pre-built)

### Option 1: Download Release ZIP (Recommended — No Git required)

1. Download **`antigravity-context-monitor-v2.3.0.zip`** from [**Releases**](https://github.com/Chenamel/antigravity-context-monitor/releases/latest) and extract it.
2. Run the installer for your OS:
   - **Windows (PowerShell)**:
     ```powershell
     cd antigravity-context-monitor-v2.3.0
     .\scripts\install.ps1
     ```
   - **macOS / Linux**:
     ```bash
     cd antigravity-context-monitor-v2.3.0
     chmod +x scripts/install.sh
     ./scripts/install.sh
     ```

### Option 2: Git Clone

```bash
git clone https://github.com/Chenamel/antigravity-context-monitor.git
cd antigravity-context-monitor
```

Then run `.\scripts\install.ps1` (Windows) or `./scripts/install.sh` (macOS/Linux).

> **Note:** The installers copy the plugin to `~/.gemini/config/plugins/context-monitor/` and configure `mcp_config.json` with your detected Python executable (`python` on Windows, `python3` on macOS/Linux). Antigravity discovers new plugins automatically — no restart required.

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

`node build.mjs` bundles `@modelcontextprotocol/ext-apps`, `zod`, and TypeScript into the self-contained `app.html`. Passing `--install` also copies `app.html` directly to `~/.gemini/config/plugins/context-monitor/app.html`.

---

## License

[MIT](LICENSE)

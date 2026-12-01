<div align="center">

<img src="assets/logo.svg" width="88" height="88" alt="Antigravity Context Monitor Logo" />

# Antigravity Context Monitor

**为 Google Antigravity 打造的轻量级上下文窗口、编排器双模型与额度遥测插件。**

[English](README.md) | [简体中文](README.zh-CN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![MCP Apps](https://img.shields.io/badge/MCP-Apps%20(SEP--1865)-10B981)](https://github.com/modelcontextprotocol/ext-apps)
[![Zero Dependencies](https://img.shields.io/badge/运行时依赖-零外部依赖-6366F1)](#架构原理)

</div>

---

## 为什么做这个插件？

Antigravity CLI 原生提供了 `/context` 命令，但桌面端与 IDE 界面目前没有常驻的上下文占用监控面板。**Context Monitor** 基于 Antigravity 的 **MCP Apps** 规范实现，随反重力本体通过 stdio 无感拉起，可直接常驻在**右侧辅助栏**、**左侧边栏**或**聊天内嵌**中实时查看。

### 核心特性

- **全自动模型规格与压缩阈值识别**：自动识别 Gemini 4 / 3.8（`1M` 窗口 / 约 `500K` 自动压缩）、Claude 5.5（`1M / 500K`）、旧版 Claude（`200K / 160K`）与 GPT-OSS（`128K / 100K`），并在实测 token 超出静态预设时自动向上校准。
- **编排器（Orchestrator）双模型感知**：准确识别规划 / 执行阶段切换（`编排器 · 规划` / `编排器 · 执行`），展示规划模型 → 执行模型流转，并在折线图上标出跨分词器模型切换点。
- **模型额度与缓存遥测**：读取本地语言服务的剩余额度及重置时间，同步展示前缀缓存命中率与历史自动压缩次数。
- **可交互上下文增长曲线**：
  - **轮次范围切换**：支持 **`自动`**（长对话自动聚焦当前压缩周期，避免几百轮挤成一团）、**`本周期`**、**`近50`** 与 **`全部`** 四档视图；
  - **悬停十字准星与悬浮详情**：鼠标划过曲线即可查看对应轮次、token 占用、所属模型，以及压缩重置/模型切换标记，上方配有清晰图例。
- **深度融入 Antigravity 内部能力**：
  - **一键 `/compact`**：当上下文占用 `≥ 85%` 时（自动追踪模式下），警告条内直接提供 **`发送 /compact`** 按钮；
  - **一键打开轨迹日志**：点击顶部 **`轨迹日志 ↗`** 可直接在反重力侧栏打开原始 `transcript.jsonl`；
  - **多会话快速切换**：默认**自动追踪**正在运行或最新活跃的对话，也支持在标题栏或近期会话列表中一键锁定任意历史会话。
- **极致轻量与零闪烁**：纯 Python 标准库后端 + `(mtime_ns, size)` 字节偏移增量解析 + `127.0.0.1` 直连缓存（稳态约 `15 ms`）；前端按 `revision` 指纹跳过无变更重绘，并在面板隐藏时自动暂停轮询。
- **系统语言 i18n 与主题自适应**：自动跟随 Antigravity 宿主语言（`zh-CN` / `en`）与明暗主题。

---

## 快速安装

### 环境要求

- **Google Antigravity**（桌面端或 IDE）
- **Python 3.10+**（仅使用标准库，**无需 `pip install`**；前端 `app.html` 已预打包）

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

> **说明**：安装脚本会将插件文件复制到 `~/.gemini/config/plugins/context-monitor/`，并自动把 `mcp_config.json` 中的 Python 命令配置为当前系统可用命令（Windows 为 `python`，macOS/Linux 为 `python3`）。Antigravity 会自动热发现新插件，无需重启。

### 手动安装

将 `plugin.json`、`mcp_config.json`、`server.py`、`app.html` 和 `assets/logo.svg` 复制到 `~/.gemini/config/plugins/context-monitor/`。Windows 用户请确认 `mcp_config.json` 中的 `"command"` 为 `"python"`。

---

## 使用方法

1. 点击 Antigravity 右上角辅助栏 **`+`** 菜单，选择 **`Context Monitor`**（或从左侧边栏直接打开）。
2. 默认处于 **`自动追踪`** 模式，会自动跟随正在运行或最新活跃的对话。
3. 点击主卡片顶部的**会话标题**或下方**近期会话**中的任意条目，即可锁定查看该会话；点击顶部 **`已锁定 · 恢复自动`** 即可切回自动追踪。
4. 通过图表右上角的 **`自动` / `本周期` / `近50` / `全部`** 按钮，可随时缩放查看当前压缩周期或全量趋势。

---

## 架构原理

```text
Antigravity 宿主 (辅助栏 / 侧边栏 / 聊天内嵌)
  │  MCP Apps JSON-RPC (postMessage + stdio)
  ▼
server.py (纯 Python 标准库，稳态约 15 ms)
  ├── 本地 Language Server RPC (127.0.0.1 直连，绕过代理)
  │     ├── GetUserStatus (60s 缓存) ──► 模型名称与剩余额度
  │     └── ListConversations (2.5s 缓存) ──► 会话标题与运行状态
  └── 增量轨迹日志读取器
        ├── ~/.gemini/antigravity/brain/*/.system_generated/logs/transcript.jsonl
        └── ~/.gemini/antigravity/presence/*.lock (只读检测会话打开状态)
```

- **零外部运行时依赖**：`server.py` 仅依赖 Python 标准库，前端 `app.html` 已打包为单文件。
- **完全本地运行**：仅读取本地日志与回环地址服务，无任何外部网络请求。

---

## 已知平台边界

- **主聊天窗口切换限制**：Antigravity 的 MCP App 沙箱（`openLink` 仅限 `http/https`，`toggle-aux-pane` 仅限 `file://`）及 `ConversationService` 均未提供“将主聊天窗口切换到另一个对话”的接口。因此在面板中点击其他会话仅切换本遥测面板的观测目标。
- **四项分类占比说明**：日志中每轮精确记录了 `input_tokens`、`cache_read_tokens` 和 `output_tokens`；四项构成（系统提示 / 工具定义 / 对话消息 / 工具上下文）基于首轮基线与最新 `CHECKPOINT` 后的字符体量按比例估算。

---

## 二次开发与重新打包

如需修改前端源码（`ui/src/app.ts` 或 `ui/src/i18n.ts`），需安装 Node.js 18+：

```bash
cd ui
npm install
node build.mjs --install
```

`node build.mjs` 会将 `@modelcontextprotocol/ext-apps` 与 TypeScript 代码打包为单文件 `app.html`；加上 `--install` 参数会同时将产物同步到 `~/.gemini/config/plugins/context-monitor/app.html`。

---

## 开源协议

[MIT](LICENSE)

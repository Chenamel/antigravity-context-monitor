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

## 界面预览

### 全局全屏仪表盘（左侧边栏入口）
![全局仪表盘](assets/screenshots/zh-dashboard.png)

### 多宽度自适应侧栏（极窄监控条 / 常规侧栏 / 宽屏双栏）

| 极窄监控条（省空间） | 常规侧栏 | 宽侧栏双列 |
| :---: | :---: | :---: |
| ![极窄监控条](assets/screenshots/zh-pane-narrow.png) | ![常规侧栏](assets/screenshots/zh-pane-standard.png) | ![宽侧栏双列](assets/screenshots/zh-pane-wide.png) |

### 暗色主题与无遮挡悬浮提示
<div align="center">
  <img src="assets/screenshots/en-pane-dark.png" width="355" alt="Dark Mode & Hover Tooltip" />
</div>

---

## 为什么做这个插件？

Antigravity CLI 原生提供了 `/context` 命令，但桌面端与 IDE 界面目前没有常驻的上下文占用监控面板。**Context Monitor** 基于 Antigravity 的 **MCP Apps** 规范实现，随反重力本体通过 stdio 无感拉起，可直接常驻在**右侧辅助栏**、**左侧边栏**或**聊天内嵌**中实时查看。

### 核心特性

- **全自动模型规格与压缩阈值识别**：自动识别 Gemini 4 / 3.8（`1M` 窗口 / 约 `500K` 自动压缩）、Claude 5.5（`1M / 500K`）、旧版 Claude（`200K / 160K`）与 GPT-OSS（`128K / 100K`），并在实测 token 超出静态预设时自动向上校准。
- **压缩后即时回落**：执行 `/compact` 生成 `CHECKPOINT` 后，无需等下一轮模型响应即可立刻看到上下文用量回落及曲线下降点。
- **编排器（Orchestrator）双模型感知**：准确识别规划 / 执行阶段切换（`编排器 · 规划` / `编排器 · 执行`），展示规划模型 → 执行模型流转，并在折线图上区分同族与跨分词器模型切换点。
- **分周期额度与生成速率遥测**：自动识别当前生效的 **`5h` / `24h` / `7d`** 额度周期与重置倒计时（低额度自动变色提醒），并估算最近 5 轮综合吞吐速率（`~tok/s`），同步展示缓存命中率与历史压缩次数。
- **可交互上下文增长曲线**：
  - **轮次范围切换**：支持 **`自动`**（长对话自动聚焦当前压缩周期，避免几百轮挤成一团）、**`本周期`**、**`近50`** 与 **`全部`** 四档视图，带左右滑入过渡动画；
  - **顶部无遮挡悬浮提示**：鼠标划过曲线时在图表上方外侧平滑显示对应轮次、token 占用、所属模型及压缩/切换标记，不遮挡曲线本身。
- **深度融入 Antigravity 内部能力**：
  - **一键 `复制 /compact`**：当上下文占用 `≥ 85%` 时自动出现，点击即可复制指令；
  - **原始轨迹抽屉**：点击顶部 **`轨迹日志 ↗`** 尝试在侧栏打开文件或直接展开内置最近 10 轮精确 token 明细表（支持一键复制本地路径）；
  - **多会话快速切换**：默认**自动追踪**正在运行或最新活跃的对话，也支持在标题栏或近期会话列表中一键锁定任意历史会话。
- **四档自适应排版 & 英文窄栏优化**：覆盖 `≤ 245px` 极窄监控条到 `≥ 680px` 全屏双栏，中英文均不截断错位。
- **极致轻量与零闪烁**：纯 Python 标准库后端 + `(mtime_ns, size)` 字节偏移增量解析 + `127.0.0.1` 直连缓存（稳态约 `15 ms`）；前端按 `revision` 指纹跳过无变更重绘，并在面板隐藏时自动暂停轮询。

---

## 快速安装

### 环境要求

- **Google Antigravity**（桌面端或 IDE）
- **Python 3.10+**（仅使用标准库，**无需 `pip install`**；前端 `app.html` 已预打包）

### 方式一：下载 Release 安装包（推荐，无需 Git）

1. 前往 [**Releases 页面**](https://github.com/Chenamel/antigravity-context-monitor/releases/latest) 下载 **`antigravity-context-monitor-v2.3.0.zip`** 并解压。
2. 运行对应系统的一键安装脚本：
   - **Windows (PowerShell)**：
     ```powershell
     cd antigravity-context-monitor-v2.3.0
     .\scripts\install.ps1
     ```
   - **macOS / Linux**：
     ```bash
     cd antigravity-context-monitor-v2.3.0
     chmod +x scripts/install.sh
     ./scripts/install.sh
     ```

### 方式二：Git Clone

```bash
git clone https://github.com/Chenamel/antigravity-context-monitor.git
cd antigravity-context-monitor
```

然后同样运行 `.\scripts\install.ps1`（Windows）或 `./scripts/install.sh`（macOS / Linux）。

> **说明**：安装脚本会将插件文件复制到 `~/.gemini/config/plugins/context-monitor/`，并自动把 `mcp_config.json` 中的 Python 命令配置为当前系统可用命令（Windows 为 `python`，macOS/Linux 为 `python3`）。Antigravity 会自动热发现新插件，无需重启。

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

`node build.mjs` 会将 `@modelcontextprotocol/ext-apps`、`zod` 与 TypeScript 代码打包为单文件 `app.html`；加上 `--install` 参数会同时将产物同步到 `~/.gemini/config/plugins/context-monitor/app.html`。

执行 `python scripts/package_release.py` 可生成精简的本地安装发布包 `dist/antigravity-context-monitor-v<version>.zip`。

---

## 开源协议

[MIT](LICENSE)

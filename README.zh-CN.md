<div align="center">

<img src="assets/logo.svg" width="88" height="88" alt="Antigravity Context Monitor Logo" />

# Antigravity Context Monitor

**为 Google Antigravity 打造的零依赖上下文窗口、全模型额度矩阵、上下文 X 光机与子代理遥测插件。**

[English](README.md) | [简体中文](README.zh-CN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![MCP Apps](https://img.shields.io/badge/MCP-Apps%20(SEP--1865)-10B981)](https://github.com/modelcontextprotocol/ext-apps)
[![Zero Dependencies](https://img.shields.io/badge/运行时依赖-零外部依赖-6366F1)](#架构原理)
[![UI Bundle](https://img.shields.io/badge/app.html-49.8%20KB-0EA5E9)](#v300-实测基准)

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

Antigravity CLI 原生提供了 `/context` 命令，但桌面端与 IDE 界面目前没有常驻的上下文占用监控面板。**Context Monitor** 基于 Antigravity 的 **MCP Apps (SEP-1865)** 规范实现，随反重力本体通过 stdio 无感拉起，可直接常驻在**右侧辅助栏**、**左侧边栏**或**聊天内嵌**中实时查看。

### 核心特性（v3.0.0）

- **全模型池额度矩阵 & 会话燃尽追踪**：一次性展示 `GetUserStatus` 返回的所有模型族（Gemini / Claude 等）剩余百分比、生效周期（`5h` / `24h` / `7d`）、本地 1 秒平滑重置倒计时、到期刷新状态（`resetPending`）与本进程监测期额度燃尽速率（如 `-14% / 28m`）。窄栏默认折叠为 1 行摘要，宽栏与全屏仪表盘自动展开为完整矩阵。
- **上下文 X 光机 & 压缩倒计时（Compaction ETA）**：基于当前压缩周期的近期增速估算**“距自动压缩还剩约 N 轮”**（带风险色温），列出本周期 token 暴涨 Top 轮次（`Δtokens`）、吃掉最多空间的工具排行（对截断大输出加权），并捕获切模型或前缀失效引起的缓存命中率骤降告警。
- **子代理血缘与合计消耗追踪**：自动解析 `transcript.jsonl` 中的 `invoke_subagent` / `swarm` / `manage_subagents` 子会话引用及 `ListConversations` 父子关系，把派生的子代理树与合计上下文/输出消耗汇总展示（无子代理时自动隐藏）。
- **一键复制零隐私体检摘要**：生成结构化 Markdown 诊断报告，方便复盘长对话膨胀原因，严格剔除提示词、会话标题、文件路径、邮箱与完整 UUID。
- **全自动模型规格与压缩阈值识别**：自动识别 Gemini 4 / 3.8（`1M` 窗口 / 约 `500K` 自动压缩）、Claude 5.5（`1M / 500K`）、旧版 Claude（`200K / 160K`）与 GPT-OSS（`128K / 100K`），实测超出静态预设时自动向上校准。
- **压缩后即时回落 & 编排器双模型感知**：执行 `/compact` 后立刻反映上下文回落；准确识别 `编排器 · 规划` / `编排器 · 执行` 阶段切换，并在折线图上区分同族与跨分词器模型切换点。
- **可交互上下文增长曲线**：支持 `自动` / `本周期` / `近50` / `全部` 四档范围切换、60fps 顶部无遮挡悬浮准星、占用 `≥ 85%` 时自动出现一键 `复制 /compact`、内置轨迹日志抽屉与多会话锁定/自动追踪切换。
- **四档自适应排版 & 中英文双语**：覆盖 `≤ 245px` 极窄监控条到 `≥ 680px` 全屏双栏，暗色/浅色宿主主题无缝融合。

---

## v3.0.0 实测基准

在相同合成夹具（`80` 个会话、`20` 个 `.lock` 文件、`9.41 MB` / `1,000` 轮大日志，禁用外部 LS 网络调用）下通过 `python scripts/benchmark.py` 实测对比：

| 指标 | v2.3.0 | v3.0.0 | 变化 |
| --- | ---: | ---: | ---: |
| `app.html` 原始体积 | `715,943 B` | `49,847 B` | **缩小 14.36×** |
| `app.html` gzip-9 体积 | `160,248 B` | `16,852 B` | **缩小 9.51×** |
| 稳态 `collect_stats()` 全量耗时 | `26.407 ms` | `0.245 ms` | **提速 107.65×** |
| 稳态 `collect_stats()` 增量心跳耗时 | `26.407 ms` | `0.266 ms` | **提速 99.33×** |
| 稳态轮询 JSON 载荷 | `19,528 B` | `46 B` | **缩小 424.5×** |
| 9.41 MB 冷启动峰值内存（`tracemalloc`） | `19,837.6 KB` | `1,484.7 KB` | **降低 13.36×** |
| 9.41 MB 冷启动解析耗时 | `26.32 ms` | `21.65 ms` | **提速 1.22×**（约 435 MB/s） |

> **关于大日志冷启动解析瓶颈**：Tier-1 二进制字节预过滤已经跳过了 100% 大体积 `GENERIC` 工具输出行的 `json.loads()`（将峰值内存压低 13.36×）。剩余约 `21.6 ms` 主要消耗在 C 层文件读取与 `splitlines()`（约 7.8 ms）、1,000 行 `PLANNER_RESPONSE` 的 C 层 `json.loads()`（约 7.3 ms）以及 X 光机/子代理/缓存骤降分析（约 6.5 ms），已接近纯 Python 标准库的吞吐天花板。

---

## 快速安装

### 环境要求

- **Google Antigravity**（桌面端或 IDE）
- **Python 3.10+**（仅使用标准库，**无需 `pip install`**；前端 `app.html` 已预打包）

### 方式一：下载 Release 安装包（推荐，无需 Git）

1. 前往 [**Releases 页面**](https://github.com/Chenamel/antigravity-context-monitor/releases/latest) 下载 **`antigravity-context-monitor-v3.0.0.zip`** 并解压。
2. 运行对应系统的一键安装脚本：
   - **Windows (PowerShell)**：
     ```powershell
     cd antigravity-context-monitor-v3.0.0
     .\scripts\install.ps1
     ```
   - **macOS / Linux**：
     ```bash
     cd antigravity-context-monitor-v3.0.0
     chmod +x scripts/install.sh
     ./scripts/install.sh
     ```

### 方式二：Git Clone

```bash
git clone https://github.com/Chenamel/antigravity-context-monitor.git
cd antigravity-context-monitor
```

然后同样运行 `.\scripts\install.ps1`（Windows）或 `./scripts/install.sh`（macOS / Linux）。两个脚本均支持 `-TargetDir <路径>`（PowerShell）、`<路径>`（bash）或环境变量 `ANTIGRAVITY_PLUGIN_DIR` 进行隔离目录安装。

> **说明**：默认会将插件复制到 `~/.gemini/config/plugins/context-monitor/`，并自动配置当前系统可用的 Python 命令（Windows 为 `python`，macOS/Linux 为 `python3`）。Antigravity 会自动热发现新插件，无需重启。

---

## 使用方法

1. 点击 Antigravity 右上角辅助栏 **`+`** 菜单，选择 **`Context Monitor`**（或从左侧边栏直接打开）。
2. 默认处于 **`自动追踪`** 模式，会自动跟随正在运行或最新活跃的对话。
3. 点击主卡片顶部的**会话标题**或下方**近期会话**中的任意条目，即可锁定查看该会话；点击顶部 **`已锁定 · 恢复自动`** 切回自动追踪。
4. 在宽栏或全屏视图中可直接查看**全模型额度矩阵**、**上下文 X 光机**与**子代理血缘**（窄栏可点击摘要条展开），点击**复制体检摘要**即可复制脱敏 Markdown 诊断报告。

---

## 架构原理

```text
Antigravity 宿主 (辅助栏 / 侧边栏 / 聊天内嵌)
  │  零依赖 SEP-1865 MCP Apps JSON-RPC (postMessage + stdio)
  │  app.html (49.8 KB 单文件，稳态 known_revision -> 46 B notModified 心跳)
  ▼
server.py -> context_monitor/ (纯 Python 3.10+ 标准库，稳态约 0.25 ms)
  ├── protocol.py       ──► stdio JSON-RPC 协议层与工具/资源分发
  ├── collector.py      ──► mtime_ns 目录索引、缓存锁探测与指纹短路
  ├── ls_client.py      ──► 后台非阻塞 LSBackgroundRefresher (127.0.0.1 直连，绕过代理)
  │                         ├── GetUserStatus (60s / 到期 2s TTL) -> 全模型额度矩阵
  │                         └── ListConversations (2.5s TTL) -> 会话标题、运行态与父子关系
  ├── transcript.py     ──► Tier-1 二进制预过滤增量 JSONL 解析 + 64 槽 LRU + 文件头指纹校验
  └── analytics.py      ──► 上下文 X 光机、压缩倒计时、子代理汇总与额度燃尽环形缓冲
```

- **零外部运行时依赖**：后端仅依赖 Python 标准库；前端 `app.html` 移除了重型 SDK 与 `zod`，内建零依赖 SEP-1865 客户端。
- **完全本地运行**：仅读取本地日志与回环地址服务，无任何外部网络请求。

---

## 已知平台边界

- **主聊天窗口切换限制**：Antigravity 的 MCP App 沙箱（`openLink` 仅限 `http/https`，`toggle-aux-pane` 仅限 `file://`）及 `ConversationService` 均未提供“将主聊天窗口切换到另一个对话”的接口。在面板中点击其他会话仅切换本遥测面板的观测目标。
- **分类占比与工具归因估算**：日志中每轮精确记录了 `input_tokens`、`cache_read_tokens` 和 `output_tokens`；四项构成（系统提示 / 工具定义 / 对话消息 / 工具上下文）与 X 光机的单工具占比基于首轮基线与最新 `CHECKPOINT` 后的字符体量按比例估算。
- **额度燃尽追踪范围**：燃尽速率保存在当前运行中的 `server.py` 内存环形缓冲中，不写入磁盘，进程重启后重新累计。

---

## 开发、测试与打包

```bash
# 运行 Python 标准库测试套件（117 项）
python -m unittest discover -s tests -p "test_*.py" -v

# 构建 app.html 并运行 Node 协议等价性 / 双语对齐 / 隐私测试（10 项）
cd ui && npm install && node build.mjs --meta && node --test test/mcp_client.wire.test.mjs

# 运行可复现的 v2.3.0 vs v3.0.0 性能基准
python scripts/benchmark.py

# 打包发布 ZIP 并在隔离临时目录执行全链路 stdio 盲测验货
python scripts/verify_release_dryrun.py
```

在 `ui/` 目录执行 `node build.mjs --install` 可同步将 `app.html` 复制到 `~/.gemini/config/plugins/context-monitor/app.html`。

---

## 开源协议

[MIT](LICENSE)

export type Locale = 'zh-CN' | 'en';

export interface Messages {
  docTitle: string;
  connecting: string;
  noTranscripts: string;
  waitingTurns: string;
  modeAuto: string;
  modeAutoTip: string;
  modePinned: string;
  modePinnedShort: string;
  modePinnedTip: string;
  syncLive: string;
  syncPaused: string;
  syncLiveTip: string;
  syncPausedTip: string;
  lastSyncPrefix: string;
  refreshNowTip: string;
  orchPlan: string;
  orchExec: string;
  orchSingle: string;
  quotaLabel: string;
  quotaReset: string;
  quotaFullTip: string;
  quotaResetSyncWide: string;
  quotaResetSyncNarrow: string;
  quotaResetSyncTip: string;
  compactLimit: string;
  beforeCompact: string;
  beforeCompactShort: string;
  overCompact: string;
  overCompactShort: string;
  windowShare: string;
  windowShareShort: string;
  highUsageTip: string;
  compactBtn: string;
  compactSent: string;
  openLogBtn: string;
  openLogTip: string;
  logDrawerTitle: string;
  copyPathBtn: string;
  copiedPath: string;
  closeBtn: string;
  colTurn: string;
  colInput: string;
  colCache: string;
  colOutput: string;
  colTotal: string;
  catSystem: string;
  catTools: string;
  catMessages: string;
  catToolIo: string;
  metricTurns: string;
  metricTurnsVal: string;
  metricStepsSub: string;
  metricSpeed: string;
  metricSpeedShort: string;
  metricSpeedSub: string;
  metricSpeedTip: string;
  metricSpeedEmptyTip: string;
  metricCache: string;
  metricCacheShort: string;
  metricCacheSub: string;
  metricCompactions: string;
  metricCompactionsShort: string;
  metricCompactionsVal: string;
  metricPeakSub: string;
  rangeAuto: string;
  rangeCycle: string;
  range50: string;
  rangeAll: string;
  legendCompact: string;
  legendSwitch: string;
  legendLimit: string;
  tipTurn: string;
  tipCompactBadge: string;
  tipSwitchBadge: string;
  tipFamilySwitchBadge: string;
  chartT1: string;
  chartPeak: string;
  chartTn: string;
  runningOtherToast: string;
  switchAction: string;
  recentSessions: string;
  sessionFallback: string;
  switchSessionTip: string;
  turnsCountShort: string;
  digestBtn: string;
  digestTip: string;
  digestCopied: string;
  etaTurns: string;
  etaTurnsShort: string;
  etaImminent: string;
  etaImminentShort: string;
  xrayTitle: string;
  xraySummary: string;
  xrayTopTools: string;
  xrayTopSpikes: string;
  xrayCacheDrops: string;
  xrayTruncTag: string;
  xrayMediaTag: string;
  xrayCallsFmt: string;
  xrayNoIssues: string;
  xrayCauseFamily: string;
  xrayCauseModel: string;
  xrayCausePrefix: string;
  quotaMatrixTitle: string;
  quotaMatrixShort: string;
  quotaActiveTag: string;
  quotaExhaustedTag: string;
  quotaBurnFmt: string;
  subagentsTitle: string;
  subagentsRollup: string;
}

export const MESSAGES: Record<Locale, Messages> = {
  'zh-CN': {
    docTitle: '上下文监视器',
    connecting: '正在建立遥测连接…',
    noTranscripts: '暂无对话轨迹记录',
    waitingTurns: '等待首次模型响应…',
    modeAuto: '自动追踪',
    modeAutoTip: '自动跟随当前活跃或最新更新的对话',
    modePinned: '已锁定 · 恢复自动',
    modePinnedShort: '已锁定',
    modePinnedTip: '已固定查看指定对话，点击恢复自动追踪',
    syncLive: '同步中',
    syncPaused: '已暂停',
    syncLiveTip: '每 2 秒自动同步 · 点击暂停',
    syncPausedTip: '自动同步已暂停 · 点击恢复',
    lastSyncPrefix: '上次同步',
    refreshNowTip: '立即刷新',
    orchPlan: '编排器 · 规划',
    orchExec: '编排器 · 执行',
    orchSingle: '编排器',
    quotaLabel: '额度',
    quotaReset: '{time} 重置',
    quotaFullTip: '{win} 周期剩余额度 {pct}% · {reset}',
    quotaResetSyncWide: '额度已重置 · 同步中',
    quotaResetSyncNarrow: '已重置 · 同步中',
    quotaResetSyncTip: '{win} 周期已于 {time} 重置，等待 Antigravity 同步最新额度（上次：{pct}%）',
    compactLimit: '压缩阈值',
    beforeCompact: '压缩前剩余 {n}',
    beforeCompactShort: '余 {n}',
    overCompact: '已超出压缩阈值 +{n}',
    overCompactShort: '超 +{n}',
    windowShare: '窗口 {win} · 占 {pct}%',
    windowShareShort: '{win} ({pct}%)',
    highUsageTip: '接近自动压缩阈值，可复制 /compact 手动整理',
    compactBtn: '复制 /compact',
    compactSent: '已复制',
    openLogBtn: '轨迹日志',
    openLogTip: '在侧栏打开原始轨迹日志',
    logDrawerTitle: '原始轨迹明细',
    copyPathBtn: '复制路径',
    copiedPath: '已复制',
    closeBtn: '收起',
    colTurn: '轮次',
    colInput: '新增',
    colCache: '缓存',
    colOutput: '输出',
    colTotal: '合计',
    catSystem: '系统提示',
    catTools: '工具定义',
    catMessages: '对话消息',
    catToolIo: '工具上下文',
    metricTurns: '对话轮次',
    metricTurnsVal: '{n} 轮',
    metricStepsSub: '{n} 步',
    metricSpeed: '生成速率',
    metricSpeedShort: '速率',
    metricSpeedSub: 'tok/s',
    metricSpeedTip: '近 {n} 轮综合吞吐估算（含思考与首字延迟）',
    metricSpeedEmptyTip: '暂无足够样本用于速率估算',
    metricCache: '缓存命中',
    metricCacheShort: '缓存',
    metricCacheSub: '前缀复用',
    metricCompactions: '上下文压缩',
    metricCompactionsShort: '压缩',
    metricCompactionsVal: '{n} 次',
    metricPeakSub: '峰值 {n}',
    rangeAuto: '自动',
    rangeCycle: '本周期',
    range50: '近50',
    rangeAll: '全部',
    legendCompact: '压缩',
    legendSwitch: '切模型',
    legendLimit: '阈值',
    tipTurn: '第 {t} 轮',
    tipCompactBadge: '上下文压缩重置',
    tipSwitchBadge: '模型切换',
    tipFamilySwitchBadge: '跨模型切换 · 分词器变化',
    chartT1: 'T{t} · {n}',
    chartPeak: '区间峰值 {n}',
    chartTn: 'T{t} · {n}',
    runningOtherToast: '{title} 正在运行',
    switchAction: '切换',
    recentSessions: '近期会话',
    sessionFallback: '会话 {id}',
    switchSessionTip: '点击切换查看其他会话',
    turnsCountShort: '{n} 轮',
    digestBtn: '体检摘要',
    digestTip: '复制零隐私 Markdown 诊断摘要',
    digestCopied: '已复制',
    etaTurns: '距压缩约剩 {n} 轮 (+{delta}/轮)',
    etaTurnsShort: '~{n} 轮压缩',
    etaImminent: '即将触发自动压缩',
    etaImminentShort: '即将压缩',
    xrayTitle: '上下文 X 光机',
    xraySummary: '{tools} 工具 · {spikes} 暴涨 · {drops} 缓存告警',
    xrayTopTools: '本周期 Top 工具体量',
    xrayTopSpikes: '单轮暴涨 Top 元凶',
    xrayCacheDrops: '缓存命中骤降告警',
    xrayTruncTag: '截断',
    xrayMediaTag: '多模态',
    xrayCallsFmt: '{n}次',
    xrayNoIssues: '本周期暂无异常膨胀或缓存骤降',
    xrayCauseFamily: '跨模型族切换',
    xrayCauseModel: '同族切模型',
    xrayCausePrefix: '前缀缓存失效',
    quotaMatrixTitle: '全模型池额度矩阵',
    quotaMatrixShort: '额度矩阵',
    quotaActiveTag: '当前',
    quotaExhaustedTag: '已耗尽',
    quotaBurnFmt: '{delta}% / {min}m',
    subagentsTitle: '子代理血缘与合计消耗',
    subagentsRollup: '{count} 个子代理 · 合计 {turns} 轮 · 输出 {out}',
  },
  en: {
    docTitle: 'Context Telemetry',
    connecting: 'Connecting telemetry…',
    noTranscripts: 'No conversation transcripts found',
    waitingTurns: 'Waiting for first model response…',
    modeAuto: 'Auto',
    modeAutoTip: 'Follows running or latest active session',
    modePinned: 'Pinned · Resume',
    modePinnedShort: 'Pinned',
    modePinnedTip: 'Pinned to session · Click to resume auto',
    syncLive: 'Live',
    syncPaused: 'Paused',
    syncLiveTip: 'Auto-sync every 2s · Click to pause',
    syncPausedTip: 'Auto-sync paused · Click to resume',
    lastSyncPrefix: 'Last sync',
    refreshNowTip: 'Refresh now',
    orchPlan: 'Orchestrator · Plan',
    orchExec: 'Orchestrator · Execute',
    orchSingle: 'Orchestrator',
    quotaLabel: 'Quota',
    quotaReset: 'Resets {time}',
    quotaFullTip: '{win} window quota {pct}% · {reset}',
    quotaResetSyncWide: 'Quota reset · Syncing',
    quotaResetSyncNarrow: 'Reset · Syncing',
    quotaResetSyncTip: '{win} window reset at {time}; awaiting Antigravity sync (last: {pct}%)',
    compactLimit: 'Compact Limit',
    beforeCompact: '{n} before compact',
    beforeCompactShort: '{n} left',
    overCompact: '+{n} over compact limit',
    overCompactShort: '+{n} over',
    windowShare: 'Window {win} · {pct}%',
    windowShareShort: '{win} ({pct}%)',
    highUsageTip: 'Near auto-compact limit — run /compact.',
    compactBtn: 'Copy /compact',
    compactSent: 'Copied',
    openLogBtn: 'Log',
    openLogTip: 'Open raw transcript log',
    logDrawerTitle: 'Recent Trajectory Log',
    copyPathBtn: 'Copy path',
    copiedPath: 'Copied',
    closeBtn: 'Close',
    colTurn: 'Turn',
    colInput: 'In',
    colCache: 'Cache',
    colOutput: 'Out',
    colTotal: 'Total',
    catSystem: 'System Prompt',
    catTools: 'Tool Schemas',
    catMessages: 'Messages',
    catToolIo: 'Tool Output',
    metricTurns: 'Turns',
    metricTurnsVal: '{n}',
    metricStepsSub: '{n} steps',
    metricSpeed: 'Speed',
    metricSpeedShort: 'Speed',
    metricSpeedSub: 'tok/s',
    metricSpeedTip: 'Throughput over last {n} turns (incl. thinking & TTFT)',
    metricSpeedEmptyTip: 'Not enough turns to estimate speed',
    metricCache: 'Cache Hit',
    metricCacheShort: 'Cache',
    metricCacheSub: 'Prefix cache',
    metricCompactions: 'Compactions',
    metricCompactionsShort: 'Compacts',
    metricCompactionsVal: '{n}',
    metricPeakSub: 'Peak {n}',
    rangeAuto: 'Auto',
    rangeCycle: 'Cycle',
    range50: '50',
    rangeAll: 'All',
    legendCompact: 'Compact',
    legendSwitch: 'Switch',
    legendLimit: 'Limit',
    tipTurn: 'Turn {t}',
    tipCompactBadge: 'Compaction reset',
    tipSwitchBadge: 'Model switch',
    tipFamilySwitchBadge: 'Cross-family · Tokenizer change',
    chartT1: 'T{t} · {n}',
    chartPeak: 'Peak {n}',
    chartTn: 'T{t} · {n}',
    runningOtherToast: '{title} is running',
    switchAction: 'Switch',
    recentSessions: 'Recent Sessions',
    sessionFallback: 'Session {id}',
    switchSessionTip: 'Switch inspected session',
    turnsCountShort: '{n}t',
    digestBtn: 'Digest',
    digestTip: 'Copy privacy-safe Markdown diagnostics',
    digestCopied: 'Copied',
    etaTurns: 'Compact in ~{n}t (+{delta}/t)',
    etaTurnsShort: '~{n}t ETA',
    etaImminent: 'Auto-compact imminent',
    etaImminentShort: 'Compact soon',
    xrayTitle: 'Context X-Ray',
    xraySummary: '{tools} tools · {spikes} spikes · {drops} alerts',
    xrayTopTools: 'Cycle Top Tool Volume',
    xrayTopSpikes: 'Top Turn Spikes',
    xrayCacheDrops: 'Cache Drop Alerts',
    xrayTruncTag: 'trunc',
    xrayMediaTag: 'media',
    xrayCallsFmt: '{n}×',
    xrayNoIssues: 'No abnormal spikes or cache drops',
    xrayCauseFamily: 'Cross-family switch',
    xrayCauseModel: 'Model switch',
    xrayCausePrefix: 'Prefix invalidation',
    quotaMatrixTitle: 'All-Model Quota Matrix',
    quotaMatrixShort: 'Quota',
    quotaActiveTag: 'Active',
    quotaExhaustedTag: 'Empty',
    quotaBurnFmt: '{delta}% / {min}m',
    subagentsTitle: 'Subagent Lineage & Rollup',
    subagentsRollup: '{count} subagents · {turns} turns · {out} out',
  },
};

export function resolveLocale(hostLocale?: string): Locale {
  const c =
    hostLocale ||
    (typeof navigator !== 'undefined' ? navigator.languages?.[0] || navigator.language : '') ||
    'en';
  return c.toLowerCase().startsWith('zh') ? 'zh-CN' : 'en';
}

export function fmtMsg(template: string, vars: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ''));
}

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
  planRole: string;
  execRole: string;
  quotaLabel: string;
  quotaReset: string;
  quotaFullTip: string;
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
  metricStepsSubShort: string;
  metricSpeed: string;
  metricSpeedShort: string;
  metricSpeedSub: string;
  metricSpeedTip: string;
  metricSpeedEmptyTip: string;
  metricCache: string;
  metricCacheShort: string;
  metricCacheSub: string;
  metricCacheSubShort: string;
  metricCompactions: string;
  metricCompactionsShort: string;
  metricCompactionsVal: string;
  metricPeakSub: string;
  metricLastSub: string;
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
  chartLimitLine: string;
  chartCompactMark: string;
  chartSwitchMark: string;
  runningOtherToast: string;
  switchAction: string;
  recentSessions: string;
  stateRunning: string;
  stateOpen: string;
  sessionFallback: string;
  switchSessionTip: string;
  turnsCount: string;
  turnsCountShort: string;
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
    planRole: '规划',
    execRole: '执行',
    quotaLabel: '额度',
    quotaReset: '{time} 重置',
    quotaFullTip: '{win} 周期剩余额度 {pct}% · {reset}',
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
    metricStepsSubShort: '{n} 步',
    metricSpeed: '生成速率',
    metricSpeedShort: '速率',
    metricSpeedSub: 'tok/s',
    metricSpeedTip: '近 {n} 轮综合吞吐估算（含思考与首字延迟）',
    metricSpeedEmptyTip: '暂无足够样本用于速率估算',
    metricCache: '缓存命中',
    metricCacheShort: '缓存',
    metricCacheSub: '前缀复用',
    metricCacheSubShort: '命中',
    metricCompactions: '上下文压缩',
    metricCompactionsShort: '压缩',
    metricCompactionsVal: '{n} 次',
    metricPeakSub: '峰值 {n}',
    metricLastSub: '上次 {n}',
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
    chartLimitLine: '压缩线 {n}',
    chartCompactMark: '上下文压缩点',
    chartSwitchMark: '模型切换: {model}',
    runningOtherToast: '{title} 正在运行',
    switchAction: '切换',
    recentSessions: '近期会话',
    stateRunning: '运行中',
    stateOpen: '打开中',
    sessionFallback: '会话 {id}',
    switchSessionTip: '点击切换查看其他会话',
    turnsCount: '{n} 轮',
    turnsCountShort: '{n} 轮',
  },
  en: {
    docTitle: 'Context Telemetry',
    connecting: 'Connecting telemetry…',
    noTranscripts: 'No conversation transcripts found',
    waitingTurns: 'Waiting for first model response…',
    modeAuto: 'Auto',
    modeAutoTip: 'Automatically follows the running or latest active session',
    modePinned: 'Pinned · Resume',
    modePinnedShort: 'Pinned',
    modePinnedTip: 'Pinned to selected session · Click to resume auto-tracking',
    syncLive: 'Live',
    syncPaused: 'Paused',
    syncLiveTip: 'Auto-sync every 2s · Click to pause',
    syncPausedTip: 'Auto-sync paused · Click to resume',
    lastSyncPrefix: 'Last sync',
    refreshNowTip: 'Refresh now',
    orchPlan: 'Orchestrator · Plan',
    orchExec: 'Orchestrator · Execute',
    orchSingle: 'Orchestrator',
    planRole: 'Plan',
    execRole: 'Exec',
    quotaLabel: 'Quota',
    quotaReset: 'Resets {time}',
    quotaFullTip: '{win} window quota {pct}% · {reset}',
    compactLimit: 'Compact Limit',
    beforeCompact: '{n} before compact',
    beforeCompactShort: '{n} left',
    overCompact: '+{n} over compact limit',
    overCompactShort: '+{n} over',
    windowShare: 'Window {win} · {pct}%',
    windowShareShort: '{win} ({pct}%)',
    highUsageTip: 'Near auto-compact limit — run /compact to summarize.',
    compactBtn: 'Copy /compact',
    compactSent: 'Copied',
    openLogBtn: 'Log',
    openLogTip: 'Open raw transcript log in side pane',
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
    metricStepsSubShort: '{n} stp',
    metricSpeed: 'Speed',
    metricSpeedShort: 'Speed',
    metricSpeedSub: 'tok/s',
    metricSpeedTip: 'Estimated throughput over last {n} turns (incl. thinking & TTFT)',
    metricSpeedEmptyTip: 'Not enough recent turns to estimate speed',
    metricCache: 'Cache Hit',
    metricCacheShort: 'Cache',
    metricCacheSub: 'Prefix cache',
    metricCacheSubShort: 'Hit',
    metricCompactions: 'Compactions',
    metricCompactionsShort: 'Compacts',
    metricCompactionsVal: '{n}',
    metricPeakSub: 'Peak {n}',
    metricLastSub: 'Last {n}',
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
    chartLimitLine: 'Limit {n}',
    chartCompactMark: 'Compaction checkpoint',
    chartSwitchMark: 'Model switch: {model}',
    runningOtherToast: '{title} is running',
    switchAction: 'Switch',
    recentSessions: 'Recent Sessions',
    stateRunning: 'Running',
    stateOpen: 'Open',
    sessionFallback: 'Session {id}',
    switchSessionTip: 'Switch inspected session',
    turnsCount: '{n} turns',
    turnsCountShort: '{n}t',
  },
};

export function resolveLocale(hostLocale?: string): Locale {
  const candidate =
    hostLocale ||
    (typeof navigator !== 'undefined'
      ? navigator.languages?.[0] || navigator.language
      : '') ||
    'en';
  return candidate.toLowerCase().startsWith('zh') ? 'zh-CN' : 'en';
}

export function fmtMsg(template: string, vars: Record<string, string | number>): string {
  return template.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ''));
}

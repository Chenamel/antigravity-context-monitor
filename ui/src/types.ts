export type ChartRange = 'auto' | 'cycle' | '50' | 'all';

export interface TurnStat {
  turnIndex: number;
  step: number;
  totalContext: number;
  compacted: number;
  isCompactPoint: boolean;
  modelSwitch: boolean;
  familySwitch: boolean;
  modelLabel: string;
}

export interface ChartWindow {
  mode: string;
  resolved: string;
  startTurn: number;
  endTurn: number;
  totalTurns: number;
}

export interface OrchestratorInfo {
  active: boolean;
  phase: 'single' | 'plan' | 'execute';
  plannerModel: string;
  plannerLabel: string;
  executorModel: string;
  executorLabel: string;
}

export interface RecentTurn {
  turnIndex: number;
  step: number;
  modelLabel: string;
  input: number;
  cache: number;
  output: number;
  totalContext: number;
}

export interface QuotaInfo {
  remainingPct: number;
  resetTime: string;
  window?: '5h' | '24h' | '7d' | '';
  remainingSec?: number;
  resetPending?: boolean;
}

export interface QuotaBurn {
  deltaPct: number;
  elapsedMin: number;
  ratePerHour: number;
  estDepleteMin: number | null;
  sampleCount: number;
  resetDetected: boolean;
}

export interface QuotaPool {
  poolId: string;
  family: string;
  poolLabel: string;
  memberGroups: string[];
  memberCount: number;
  isActive: boolean;
  activeRoles: string[];
  remainingPct: number;
  window: '5h' | '24h' | '7d' | '';
  remainingSec: number;
  resetTime: string;
  resetPending: boolean;
  isExhausted: boolean;
  status: 'reset_pending' | 'exhausted' | 'critical' | 'warn' | 'ok';
  burn: QuotaBurn | null;
}

export interface QuotaMatrix {
  updatedAt: number;
  poolCount: number;
  pools: QuotaPool[];
}

export interface Breakdown {
  systemPrompt: number;
  toolDefs: number;
  messages: number;
  toolIo: number;
}

export interface CompactionEta {
  etaTurns: number | null;
  etaCapped: boolean;
  avgDeltaPerTurn: number;
  medianDeltaPerTurn: number;
  remainingTokens: number;
  riskLevel: 'safe' | 'warn' | 'critical';
  confidence: 'high' | 'medium' | 'insufficient';
  sampleCount: number;
}

export interface XRayTool {
  name: string;
  calls: number;
  estTokens: number;
  sharePct: number;
  truncatedCount: number;
  truncatedSharePct: number;
}

export interface XRaySpike {
  turnIndex: number;
  step: number;
  deltaTokens: number;
  totalContext: number;
  triggerTools: string[];
  hadTruncatedOutput: boolean;
  hasMedia: boolean;
  modelSwitch: boolean;
  familySwitch: boolean;
}

export interface CacheDropAlert {
  turnIndex: number;
  step: number;
  prevHitPct: number;
  curHitPct: number;
  dropPct: number;
  cause: 'family_switch' | 'model_switch' | 'prefix_invalidation';
  fromModelLabel: string;
  toModelLabel: string;
  wastedUncachedTokens: number;
}

export interface ContextXRay {
  cycleTurnCount: number;
  compactionEta: CompactionEta;
  topTools: XRayTool[];
  topSpikes: XRaySpike[];
  cacheDropAlerts: CacheDropAlert[];
  cycleErrorCount?: number;
}

export interface SubagentItem {
  conversationId: string;
  fallbackId: string;
  sourceTool: string;
  typeName: string;
  depth: number;
  runState: string;
  isOpen: boolean;
  model: string;
  modelLabel: string;
  turnCount: number;
  currentContextTokens: number;
  peakContextTokens: number;
  totalOutputTokens: number;
  checkpointCount: number;
}

export interface SubagentRollup {
  subagentCount: number;
  totalDetectedCount: number;
  truncated: boolean;
  runningCount: number;
  subagentTurns: number;
  combinedTurns: number;
  subagentOutputTokens: number;
  combinedOutputTokens: number;
  maxSubagentPeakTokens: number;
  totalSubagentCompactions: number;
  modelsUsed: string[];
}

export interface ActiveStats {
  conversationId: string;
  fallbackId: string;
  title: string;
  isOpen: boolean;
  runState: string;
  model: string;
  modelLabel: string;
  windowTokens: number;
  compactThreshold: number;
  mtime: number;
  stepCount: number;
  turnCount: number;
  checkpointCount: number;
  compactedPending?: boolean;
  lastCompactBefore: number;
  peakContextTokens: number;
  firstTurnTokens: number;
  currentContextTokens: number;
  inputTokens: number;
  cacheReadTokens: number;
  outputTokens: number;
  cacheHitRate: number;
  totalOutputTokens: number;
  orchestrator: OrchestratorInfo;
  breakdown: Breakdown;
  turns: TurnStat[];
  chartWindow?: ChartWindow;
  recentTurns?: RecentTurn[];
  outputTokPerSec?: number | null;
  speedSampleCount?: number;
  quota?: QuotaInfo | null;
  transcriptPath?: string;
  transcriptUri?: string;
  xray?: ContextXRay;
  subagents?: SubagentItem[];
  subagentRollup?: SubagentRollup | null;
}

export interface ConvSummary {
  conversationId: string;
  fallbackId: string;
  title: string;
  isOpen: boolean;
  runState: string;
  model: string;
  modelLabel: string;
  currentContextTokens: number;
  compactThreshold: number;
  turnCount: number;
  mtime: number;
}

export interface RunningNotice {
  conversationId: string;
  fallbackId: string;
  title: string;
}

export interface MonitorPayload {
  revision: string;
  notModified?: boolean;
  active?: ActiveStats | null;
  conversations?: ConvSummary[];
  runningOther?: RunningNotice | null;
  quotaMatrix?: QuotaMatrix | null;
}

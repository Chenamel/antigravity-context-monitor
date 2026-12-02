import {
  App,
  applyDocumentTheme,
  applyHostStyleVariables,
} from '@modelcontextprotocol/ext-apps';
import { z } from 'zod';
import { fmtMsg, MESSAGES, resolveLocale, type Locale, type Messages } from './i18n';

type ChartRange = 'auto' | 'cycle' | '50' | 'all';

interface TurnStat {
  turnIndex: number;
  step: number;
  modelLabel: string;
  totalContext: number;
  compacted?: number;
  isCompactPoint?: boolean;
  modelSwitch?: boolean;
  familySwitch?: boolean;
}

interface ChartWindow {
  mode: string;
  resolved: string;
  startTurn: number;
  endTurn: number;
  totalTurns: number;
}

interface OrchestratorInfo {
  active: boolean;
  phase: 'plan' | 'execute' | 'single';
  plannerModel: string;
  plannerLabel: string;
  executorModel: string;
  executorLabel: string;
}

interface QuotaInfo {
  remainingPct: number;
  resetTime: string;
  window?: '5h' | '24h' | '7d' | '';
  remainingSec?: number;
}

interface Breakdown {
  systemPrompt: number;
  toolDefs: number;
  messages: number;
  toolIo: number;
}

interface ConversationSummary {
  conversationId: string;
  fallbackId: string;
  title: string;
  isOpen?: boolean;
  runState: string;
  model: string;
  modelLabel: string;
  currentContextTokens: number;
  compactThreshold: number;
  turnCount: number;
  mtime: number;
}

interface RecentTurnStat {
  turnIndex: number;
  step: number;
  modelLabel: string;
  input: number;
  cache: number;
  output: number;
  totalContext: number;
}

interface ActiveStats extends ConversationSummary {
  windowTokens: number;
  stepCount: number;
  checkpointCount: number;
  lastCompactBefore: number;
  peakContextTokens: number;
  firstTurnTokens: number;
  inputTokens: number;
  cacheReadTokens: number;
  outputTokens: number;
  cacheHitRate: number;
  totalOutputTokens: number;
  outputTokPerSec?: number | null;
  speedSampleCount?: number;
  orchestrator?: OrchestratorInfo;
  quota?: QuotaInfo | null;
  transcriptPath?: string;
  transcriptUri?: string;
  breakdown: Breakdown;
  turns: TurnStat[];
  recentTurns?: RecentTurnStat[];
  chartWindow?: ChartWindow;
}

interface RunningOther {
  conversationId: string;
  fallbackId: string;
  title: string;
}

interface MonitorPayload {
  revision?: string;
  active: ActiveStats | null;
  conversations: ConversationSummary[];
  runningOther?: RunningOther | null;
}

interface RenderedChartPoint {
  x: number;
  y: number;
  turn: TurnStat;
}

const app = new App({ name: 'Context Telemetry', version: '2.3.0' }, {});

const RANGE_ORDER: ChartRange[] = ['auto', 'cycle', '50', 'all'];

let locale: Locale = resolveLocale();
let latestData: MonitorPayload | null = null;
let pinnedCid: string | null = null;
let chartRange: ChartRange = 'auto';
let chartSlideDir: 'left' | 'right' | '' = '';
let autoRefresh = true;
let switcherOpen = false;
let logDrawerOpen = false;
let pathCopied = false;
let compactSentRecently = false;
let pollTimer: number | null = null;
let inFlight = false;
let lastUpdatedStr = '--:--:--';
let lastRenderedKey = '';
let renderedChartPts: RenderedChartPoint[] = [];

const CHART_W = 340;
const CHART_H = 72;

function t(): Messages {
  return MESSAGES[locale];
}

function syncDocumentLocale(): void {
  document.documentElement.lang = locale;
  document.title = t().docTitle;
}

function fmtK(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(2).replace(/\.?0+$/, '')}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(1).replace(/\.0$/, '')}K`;
  return String(n);
}

function fmtPct(n: number): string {
  if (n > 0 && n < 0.1) return '<0.1%';
  return `${n.toFixed(1)}%`;
}

function fmtTimeNow(): string {
  const d = new Date();
  const pad = (x: number) => String(x).padStart(2, '0');
  return `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
}

function fmtLocalHHMM(iso: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (x: number) => String(x).padStart(2, '0');
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function fmtResetDateTime(iso: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const pad = (x: number) => String(x).padStart(2, '0');
  return `${pad(d.getMonth() + 1)}/${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function fmtCountdown(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  const days = Math.floor(s / 86400);
  const hours = Math.floor((s % 86400) / 3600);
  const mins = Math.floor((s % 3600) / 60);
  if (days > 0) return hours > 0 ? `${days}d ${hours}h` : `${days}d`;
  if (hours > 0) return mins > 0 ? `${hours}h ${mins}m` : `${hours}h`;
  return `${mins}m`;
}

function escapeHtml(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function toneClass(pct: number): string {
  if (pct >= 88) return 'tone-danger';
  if (pct >= 68) return 'tone-warn';
  return 'tone-ok';
}

function shortModel(label: string): string {
  return label
    .replace('Gemini ', 'G')
    .replace('Claude ', 'C.')
    .replace('Hydrogen', 'Hy')
    .replace('Orchestrator', 'Orch');
}

function sessionTitle(item: { title?: string; fallbackId: string }): string {
  return item.title && item.title.trim()
    ? item.title
    : fmtMsg(t().sessionFallback, { id: item.fallbackId });
}

function renderTrendChart(active: ActiveStats, budget: number): string {
  const m = t();
  const turns = active.turns;
  if (!turns.length) {
    renderedChartPts = [];
    return `<div class="empty-chart">${m.waitingTurns}</div>`;
  }

  const padX = 4;
  const padY = 7;
  const slicePeak = Math.max(...turns.map((x) => x.totalContext), 1000);
  const scaleMax = Math.max(slicePeak * 1.14, budget * 0.15, 1000);
  const innerW = CHART_W - padX * 2;
  const innerH = CHART_H - padY * 2;

  const pts: RenderedChartPoint[] = turns.map((turn, i) => {
    const x =
      turns.length === 1
        ? padX + innerW / 2
        : padX + (i / (turns.length - 1)) * innerW;
    const y = padY + innerH - (turn.totalContext / scaleMax) * innerH;
    return { x, y, turn };
  });
  renderedChartPts = pts;

  const linePath = pts
    .map((p, i) => `${i === 0 ? 'M' : 'L'} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`)
    .join(' ');
  const areaPath =
    `${linePath} L ${pts[pts.length - 1].x.toFixed(1)} ${(padY + innerH).toFixed(1)} ` +
    `L ${pts[0].x.toFixed(1)} ${(padY + innerH).toFixed(1)} Z`;

  let limitLineHtml = '';
  if (slicePeak >= budget * 0.65 && budget <= scaleMax) {
    const ly = padY + innerH - (budget / scaleMax) * innerH;
    limitLineHtml = `
      <line x1="${padX}" y1="${ly.toFixed(1)}" x2="${CHART_W - padX}" y2="${ly.toFixed(1)}"
        stroke="#f59e0b" stroke-opacity="0.5" stroke-width="1" stroke-dasharray="3 3" />
    `;
  }

  const switchMarks = pts
    .filter((p) => p.turn.modelSwitch)
    .map(
      (p) => `
        <line x1="${p.x.toFixed(1)}" y1="${padY}" x2="${p.x.toFixed(1)}" y2="${(padY + innerH).toFixed(1)}"
          stroke="#8b5cf6" stroke-opacity="0.45" stroke-width="1" stroke-dasharray="2 2" />
        <circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="2.8" fill="#8b5cf6" stroke="var(--color-background-primary, #fff)" stroke-width="1" />
      `
    )
    .join('');

  const compactMarks = pts
    .filter((p) => p.turn.isCompactPoint)
    .map(
      (p) =>
        `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.1" fill="#f59e0b" stroke="var(--color-background-primary, #fff)" stroke-width="1" />`
    )
    .join('');

  const last = pts[pts.length - 1];
  const firstTurn = turns[0];
  const lastTurn = turns[turns.length - 1];

  const ranges: Array<{ id: ChartRange; label: string }> = [
    { id: 'auto', label: m.rangeAuto },
    { id: 'cycle', label: m.rangeCycle },
    { id: '50', label: m.range50 },
    { id: 'all', label: m.rangeAll },
  ];

  const rangeBtnsHtml = ranges
    .map(
      (r) =>
        `<button class="rng-btn ${chartRange === r.id ? 'active' : ''}" data-range="${r.id}">${escapeHtml(r.label)}</button>`
    )
    .join('');

  const slideCls = chartSlideDir ? ` slide-${chartSlideDir}` : '';
  chartSlideDir = '';

  return `
    <div class="chart-top">
      <div class="chart-legend">
        <span class="leg-item"><span class="leg-dot amber"></span>${escapeHtml(m.legendCompact)}</span>
        <span class="leg-item"><span class="leg-dash violet"></span>${escapeHtml(m.legendSwitch)}</span>
        <span class="leg-item"><span class="leg-dash amber"></span>${escapeHtml(m.legendLimit)}</span>
      </div>
      <div class="range-group">${rangeBtnsHtml}</div>
    </div>
    <div class="chart-stage" id="chartStage">
      <svg viewBox="0 0 ${CHART_W} ${CHART_H}" class="chart-svg${slideCls}" preserveAspectRatio="none">
        <defs>
          <linearGradient id="agyArea" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stop-color="var(--color-ring-primary, #3b82f6)" stop-opacity="0.22" />
            <stop offset="100%" stop-color="var(--color-ring-primary, #3b82f6)" stop-opacity="0.01" />
          </linearGradient>
        </defs>
        ${limitLineHtml}
        <path d="${areaPath}" fill="url(#agyArea)" />
        <path d="${linePath}" fill="none" stroke="var(--color-ring-primary, #3b82f6)" stroke-width="1.75" stroke-linejoin="round" stroke-linecap="round" />
        ${switchMarks}
        ${compactMarks}
        <line id="chartCrosshair" x1="0" y1="${padY}" x2="0" y2="${padY + innerH}"
          stroke="var(--color-text-tertiary, #9ca3af)" stroke-width="1" stroke-dasharray="2 2" visibility="hidden" />
        <circle id="chartHoverDot" cx="0" cy="0" r="3.6" fill="var(--color-ring-primary, #3b82f6)"
          stroke="var(--color-background-primary, #fff)" stroke-width="1.5" visibility="hidden" />
        <circle cx="${last.x.toFixed(1)}" cy="${last.y.toFixed(1)}" r="2.6" fill="var(--color-ring-primary, #3b82f6)" />
      </svg>
      <div class="chart-tip" id="chartTip" hidden></div>
    </div>
    <div class="chart-meta mono">
      <span>${escapeHtml(fmtMsg(m.chartT1, { t: firstTurn.turnIndex, n: fmtK(firstTurn.totalContext) }))}</span>
      <span class="meta-mid">${escapeHtml(fmtMsg(m.chartPeak, { n: fmtK(slicePeak) }))}</span>
      <span>${escapeHtml(fmtMsg(m.chartTn, { t: lastTurn.turnIndex, n: fmtK(lastTurn.totalContext) }))}</span>
    </div>
  `;
}

function bindChartHover(): void {
  const stage = document.getElementById('chartStage');
  const tip = document.getElementById('chartTip');
  const crosshair = document.getElementById('chartCrosshair');
  const hoverDot = document.getElementById('chartHoverDot');
  if (!stage || !tip || !crosshair || !hoverDot || !renderedChartPts.length) return;

  const hide = () => {
    tip.classList.remove('visible');
    crosshair.setAttribute('visibility', 'hidden');
    hoverDot.setAttribute('visibility', 'hidden');
  };

  stage.addEventListener('mouseleave', hide);
  stage.addEventListener('mousemove', (e: MouseEvent) => {
    const rect = stage.getBoundingClientRect();
    if (rect.width <= 0) return;
    const relX = Math.max(0, Math.min(rect.width, e.clientX - rect.left));
    const svgX = (relX / rect.width) * CHART_W;

    let nearest = renderedChartPts[0];
    let bestDist = Math.abs(nearest.x - svgX);
    for (let i = 1; i < renderedChartPts.length; i++) {
      const dist = Math.abs(renderedChartPts[i].x - svgX);
      if (dist < bestDist) {
        bestDist = dist;
        nearest = renderedChartPts[i];
      }
    }

    crosshair.setAttribute('x1', nearest.x.toFixed(1));
    crosshair.setAttribute('x2', nearest.x.toFixed(1));
    crosshair.setAttribute('visibility', 'visible');

    hoverDot.setAttribute('cx', nearest.x.toFixed(1));
    hoverDot.setAttribute('cy', nearest.y.toFixed(1));
    hoverDot.setAttribute('visibility', 'visible');

    const m = t();
    const turn = nearest.turn;
    const badges: string[] = [];
    if (turn.isCompactPoint) {
      badges.push(`<span class="tip-badge amber">${escapeHtml(m.tipCompactBadge)}</span>`);
    }
    if (turn.familySwitch) {
      badges.push(`<span class="tip-badge violet">${escapeHtml(m.tipFamilySwitchBadge)}</span>`);
    } else if (turn.modelSwitch) {
      badges.push(`<span class="tip-badge violet">${escapeHtml(m.tipSwitchBadge)}</span>`);
    }

    tip.innerHTML = `
      <div class="tip-head mono">${escapeHtml(fmtMsg(m.tipTurn, { t: turn.turnIndex }))} · <strong>${fmtK(turn.totalContext)}</strong></div>
      ${turn.modelLabel ? `<div class="tip-model">${escapeHtml(turn.modelLabel)}</div>` : ''}
      ${badges.length ? `<div class="tip-badges">${badges.join('')}</div>` : ''}
    `;
    tip.hidden = false;
    tip.classList.add('visible');

    const px = (nearest.x / CHART_W) * rect.width;
    const tipW = tip.offsetWidth || 130;
    const clampedLeft = Math.max(2, Math.min(rect.width - tipW - 2, px - tipW / 2));
    const caretX = Math.max(8, Math.min(tipW - 8, px - clampedLeft));
    tip.style.left = `${clampedLeft.toFixed(0)}px`;
    tip.style.setProperty('--caret-x', `${caretX.toFixed(0)}px`);
  });
}

function renderModelStrip(active: ActiveStats): string {
  const m = t();
  const orch = active.orchestrator;
  const quotaHtml = active.quota
    ? (() => {
        const q = active.quota;
        const winTag = q.window || '';
        const winPrefix = winTag ? `${winTag} ` : '';
        const pctStr = `${q.remainingPct.toFixed(0)}%`;
        let fullReset = '';
        let shortReset = '';
        if (winTag === '7d') {
          const dt = fmtResetDateTime(q.resetTime);
          fullReset = dt ? fmtMsg(m.quotaReset, { time: dt }) : '';
          shortReset = q.remainingSec ? `↻${fmtCountdown(q.remainingSec)}` : '';
        } else {
          const hhmm = fmtLocalHHMM(q.resetTime);
          fullReset = hhmm ? fmtMsg(m.quotaReset, { time: hhmm }) : '';
          shortReset = hhmm ? `↻${hhmm}` : '';
        }
        const toneCls = q.remainingPct <= 5 ? ' quota-danger' : q.remainingPct <= 20 ? ' quota-warn' : '';
        const tipTxt = fmtMsg(m.quotaFullTip, {
          win: winTag || m.quotaLabel,
          pct: q.remainingPct.toFixed(1),
          reset: fullReset || '-',
        });
        return `<span class="quota-chip mono${toneCls}" title="${escapeHtml(tipTxt)}"><span class="q-wide">${escapeHtml(winPrefix)}${escapeHtml(m.quotaLabel)} ${pctStr}${fullReset ? ` · ${escapeHtml(fullReset)}` : ''}</span><span class="q-narrow">${escapeHtml(winPrefix)}${pctStr}${shortReset ? ` · ${escapeHtml(shortReset)}` : ''}</span><span class="q-mini">${escapeHtml(winPrefix)}${pctStr}</span></span>`;
      })()
    : '';

  if (orch && orch.active && (orch.plannerLabel || orch.executorLabel)) {
    const phaseLabel =
      orch.phase === 'plan'
        ? m.orchPlan
        : orch.phase === 'execute'
          ? m.orchExec
          : m.orchSingle;
    const pLbl = shortModel(orch.plannerLabel || orch.plannerModel || active.modelLabel);
    const eLbl = shortModel(orch.executorLabel || orch.executorModel || active.modelLabel);
    const hasPair = Boolean(orch.plannerLabel && orch.executorLabel && orch.plannerLabel !== orch.executorLabel);

    if (hasPair) {
      return `
        <div class="model-strip">
          <span class="orch-badge">${escapeHtml(phaseLabel)}</span>
          <span class="orch-flow mono">
            <span class="${orch.phase === 'plan' ? 'flow-active' : 'flow-dim'}">${escapeHtml(pLbl)}</span>
            <span class="flow-arrow">→</span>
            <span class="${orch.phase === 'execute' ? 'flow-active' : 'flow-dim'}">${escapeHtml(eLbl)}</span>
          </span>
          ${quotaHtml}
        </div>
      `;
    }
    return `
      <div class="model-strip">
        <span class="orch-badge">${escapeHtml(phaseLabel)}</span>
        <span class="model-chip">${escapeHtml(active.modelLabel || active.model)}</span>
        ${quotaHtml}
      </div>
    `;
  }

  return `
    <div class="model-strip">
      <span class="model-chip">${escapeHtml(active.modelLabel || active.model)}</span>
      <span class="win-tag mono">${fmtK(active.windowTokens)}</span>
      ${quotaHtml}
    </div>
  `;
}

function buildRenderKey(): string {
  const rev = latestData?.revision || 'none';
  return `${rev}|${locale}|${pinnedCid ?? ''}|${chartRange}|${autoRefresh}|${switcherOpen}|${logDrawerOpen}|${pathCopied}|${compactSentRecently}`;
}

function updateSyncTooltipOnly(): void {
  const autoBtn = document.getElementById('autoBtn');
  if (!autoBtn) return;
  const m = t();
  const base = autoRefresh ? m.syncLiveTip : m.syncPausedTip;
  autoBtn.title = `${base} · ${m.lastSyncPrefix} ${lastUpdatedStr}`;
}

function render(force: boolean = false): void {
  const root = document.getElementById('app');
  if (!root) return;
  const m = t();
  syncDocumentLocale();

  const key = buildRenderKey();
  if (!force && key === lastRenderedKey) {
    updateSyncTooltipOnly();
    return;
  }
  lastRenderedKey = key;
  const prevScrollY = window.scrollY;

  if (!latestData) {
    root.innerHTML = `<div class="loading">${m.connecting}</div>`;
    return;
  }

  const { active, conversations, runningOther } = latestData;
  if (!active) {
    root.innerHTML = `<div class="loading">${m.noTranscripts}</div>`;
    return;
  }

  const canSendMessage = Boolean(app.getHostCapabilities()?.message);
  const used = active.currentContextTokens;
  const budget = active.compactThreshold || 500_000;
  const win = active.windowTokens || 1_000_000;
  const denom = Math.max(budget, used, 1);
  const pct = Math.min(100, (used / budget) * 100);
  const winPct = Math.min(100, (used / win) * 100);
  const remain = budget - used;
  const tCls = toneClass(pct);
  const isRunning = active.runState === 'RUN_STATE_RUNNING';

  const bd = active.breakdown || {
    systemPrompt: 0,
    toolDefs: 0,
    messages: used,
    toolIo: 0,
  };

  const segments = [
    { name: m.catSystem, color: '#6366f1', tokens: bd.systemPrompt },
    { name: m.catTools, color: '#10b981', tokens: bd.toolDefs },
    { name: m.catMessages, color: '#3b82f6', tokens: bd.messages },
    { name: m.catToolIo, color: '#f59e0b', tokens: bd.toolIo },
  ];

  const barHtml = segments
    .filter((s) => s.tokens > 0)
    .map((s) => {
      const w = Math.max(0.8, (s.tokens / denom) * 100);
      return `<div class="seg" style="width:${w.toFixed(2)}%;background:${s.color}" title="${escapeHtml(s.name)}: ~${fmtK(s.tokens)}"></div>`;
    })
    .join('');

  const tilesHtml = segments
    .map((s) => {
      const sp = (s.tokens / denom) * 100;
      return `
        <div class="tile" style="--accent:${s.color}">
          <div class="tile-label"><span class="sq"></span><span>${escapeHtml(s.name)}</span></div>
          <div class="tile-val mono"><span>~${fmtK(s.tokens)}</span><span class="tile-pct">${fmtPct(sp)}</span></div>
        </div>
      `;
    })
    .join('');

  const sortedForSwitcher = [...conversations].sort((a, b) => {
    const ar = a.runState === 'RUN_STATE_RUNNING' ? 2 : a.isOpen ? 1 : 0;
    const br = b.runState === 'RUN_STATE_RUNNING' ? 2 : b.isOpen ? 1 : 0;
    if (br !== ar) return br - ar;
    return b.mtime - a.mtime;
  });

  const switcherHtml = switcherOpen
    ? `<div class="switcher-menu">
        ${sortedForSwitcher
          .slice(0, 8)
          .map((c) => {
            const cSel = c.conversationId === active.conversationId;
            const cBudget = c.compactThreshold || 500_000;
            const cPct = Math.min(100, (c.currentContextTokens / cBudget) * 100);
            const cRun = c.runState === 'RUN_STATE_RUNNING';
            const badge = cRun ? m.stateRunning : c.isOpen ? m.stateOpen : '';
            return `
              <button class="sw-item ${cSel ? 'active' : ''}" data-cid="${escapeHtml(c.conversationId)}">
                <span class="conv-state ${cRun ? 'running' : c.isOpen ? 'open' : ''}"></span>
                <span class="sw-title">${escapeHtml(sessionTitle(c))}</span>
                ${badge ? `<span class="sw-tag">${escapeHtml(badge)}</span>` : ''}
                <span class="sw-pct mono ${toneClass(cPct)}">${cPct.toFixed(0)}%</span>
              </button>
            `;
          })
          .join('')}
      </div>`
    : '';

  const runningBannerHtml =
    pinnedCid !== null && runningOther && runningOther.conversationId !== active.conversationId
      ? `<div class="running-toast">
          <span class="conv-state running"></span>
          <span class="toast-text">${escapeHtml(fmtMsg(m.runningOtherToast, { title: sessionTitle(runningOther) }))}</span>
          <button id="switchRunningBtn" class="toast-btn">${escapeHtml(m.switchAction)}</button>
        </div>`
      : '';

  const compactActionHtml = `<button id="compactBtn" class="warn-btn" ${compactSentRecently ? 'disabled' : ''}>${escapeHtml(
    compactSentRecently ? m.compactSent : m.compactBtn
  )}</button>`;

  const highUsageHtml =
    pct >= 85
      ? `<div class="warn-banner">
          <span class="warn-text">${escapeHtml(m.highUsageTip)}</span>
          ${compactActionHtml}
        </div>`
      : '';

  const remainLabelFull =
    remain >= 0
      ? fmtMsg(m.beforeCompact, { n: fmtK(remain) })
      : fmtMsg(m.overCompact, { n: fmtK(Math.abs(remain)) });
  const remainLabelShort =
    remain >= 0
      ? fmtMsg(m.beforeCompactShort, { n: fmtK(remain) })
      : fmtMsg(m.overCompactShort, { n: fmtK(Math.abs(remain)) });

  const compactionsSub =
    active.checkpointCount > 0 && active.lastCompactBefore > 0
      ? fmtMsg(m.metricLastSub, { n: fmtK(active.lastCompactBefore) })
      : fmtMsg(m.metricPeakSub, { n: fmtK(active.peakContextTokens || used) });

  const convListHtml = conversations
    .slice(0, 6)
    .map((c) => {
      const isSelected = c.conversationId === active.conversationId;
      const cBudget = c.compactThreshold || 500_000;
      const cPct = Math.min(100, (c.currentContextTokens / cBudget) * 100);
      const cRunning = c.runState === 'RUN_STATE_RUNNING';
      return `
        <button class="conv-row ${isSelected ? 'selected' : ''}" data-cid="${escapeHtml(c.conversationId)}">
          <div class="conv-row-top">
            <span class="conv-state ${cRunning ? 'running' : c.isOpen ? 'open' : ''}"></span>
            <span class="conv-name">${escapeHtml(sessionTitle(c))}</span>
            <span class="conv-pct mono ${toneClass(cPct)}">${cPct.toFixed(0)}%</span>
          </div>
          <div class="conv-row-sub">
            <span class="sub-left">${escapeHtml(shortModel(c.modelLabel || c.model))} · <span class="lbl-full">${escapeHtml(fmtMsg(m.turnsCount, { n: c.turnCount }))}</span><span class="lbl-short">${escapeHtml(fmtMsg(m.turnsCountShort, { n: c.turnCount }))}</span></span>
            <span class="sub-right mono">${fmtK(c.currentContextTokens)} / ${fmtK(cBudget)}</span>
          </div>
          <div class="mini-track">
            <div class="mini-fill ${toneClass(cPct)}" style="width:${cPct.toFixed(1)}%"></div>
          </div>
        </button>
      `;
    })
    .join('');

  const openLogHtml =
    active.transcriptPath || active.transcriptUri
      ? `<button id="openLogBtn" class="log-btn ${logDrawerOpen ? 'active' : ''}" title="${escapeHtml(m.openLogTip)}"><span class="lbl-full">${escapeHtml(m.openLogBtn)} </span>↗</button>`
      : '';

  const logDrawerHtml = logDrawerOpen
    ? (() => {
        const rows = (active.recentTurns || [])
          .map(
            (rt) => `
              <tr>
                <td class="mono">#${rt.turnIndex}</td>
                <td class="mono">${fmtK(rt.input)}</td>
                <td class="mono">${fmtK(rt.cache)}</td>
                <td class="mono">${fmtK(rt.output)}</td>
                <td class="mono strong">${fmtK(rt.totalContext)}</td>
              </tr>`
          )
          .join('');
        return `
          <section class="panel log-drawer">
            <div class="log-head">
              <span class="log-title">${escapeHtml(m.logDrawerTitle)}</span>
              <div class="log-actions">
                ${
                  active.transcriptPath
                    ? `<button id="copyPathBtn" class="log-mini-btn">${escapeHtml(pathCopied ? m.copiedPath : m.copyPathBtn)}</button>`
                    : ''
                }
                <button id="closeLogBtn" class="log-mini-btn">${escapeHtml(m.closeBtn)}</button>
              </div>
            </div>
            ${
              active.transcriptPath
                ? `<div class="log-path mono" title="${escapeHtml(active.transcriptPath)}">${escapeHtml(active.transcriptPath)}</div>`
                : ''
            }
            <table class="log-tbl">
              <thead>
                <tr>
                  <th>${escapeHtml(m.colTurn)}</th>
                  <th>${escapeHtml(m.colInput)}</th>
                  <th>${escapeHtml(m.colCache)}</th>
                  <th>${escapeHtml(m.colOutput)}</th>
                  <th>${escapeHtml(m.colTotal)}</th>
                </tr>
              </thead>
              <tbody>${rows}</tbody>
            </table>
          </section>
        `;
      })()
    : '';

  const followLabelHtml =
    pinnedCid === null
      ? `<span>${escapeHtml(m.modeAuto)}</span>`
      : `<span class="lbl-full">${escapeHtml(m.modePinned)}</span><span class="lbl-short">${escapeHtml(m.modePinnedShort)}</span>`;

  const syncTitle = `${autoRefresh ? m.syncLiveTip : m.syncPausedTip} · ${m.lastSyncPrefix} ${lastUpdatedStr}`;

  root.innerHTML = `
    <div class="shell">
      <header class="pane-head">
        <button id="followBtn" class="mode-pill ${pinnedCid === null ? 'on' : ''}" title="${escapeHtml(pinnedCid === null ? m.modeAutoTip : m.modePinnedTip)}">
          <span class="pulse-dot ${pinnedCid === null ? 'on' : ''}"></span>
          ${followLabelHtml}
        </button>
        <div class="head-actions">
          ${openLogHtml}
          <button id="autoBtn" class="act-btn ${autoRefresh ? 'on' : ''}" title="${escapeHtml(syncTitle)}">
            <span class="sync-dot ${autoRefresh ? 'on' : ''}"></span>
            <span class="lbl-full">${escapeHtml(autoRefresh ? m.syncLive : m.syncPaused)}</span>
          </button>
          <button id="refreshBtn" class="act-btn" title="${escapeHtml(m.refreshNowTip)}">↻</button>
        </div>
      </header>

      ${runningBannerHtml}
      ${logDrawerHtml}

      <div class="main-grid">
        <section class="panel active-panel">
          <div class="title-block">
            <button id="switcherBtn" class="title-btn" title="${escapeHtml(m.switchSessionTip)}">
              <span class="conv-state ${isRunning ? 'running' : active.isOpen ? 'open' : ''}"></span>
              <span class="conv-title">${escapeHtml(sessionTitle(active))}</span>
              <span class="chev">${switcherOpen ? '▴' : '▾'}</span>
            </button>
            ${switcherHtml}
            ${renderModelStrip(active)}
          </div>

          <div class="gauge-head">
            <div class="gauge-nums">
              <span class="gauge-used mono">${fmtK(used)}</span>
              <span class="gauge-cap mono">/ ${fmtK(budget)}<span class="cap-label"> ${escapeHtml(m.compactLimit)}</span></span>
            </div>
            <span class="gauge-pct mono ${tCls}">${pct.toFixed(1)}%</span>
          </div>

          <div class="track-wrap">
            <div class="telemetry-track">
              ${barHtml}
            </div>
            <div class="scale-ticks mono">
              <span><span class="lbl-full">${escapeHtml(remainLabelFull)}</span><span class="lbl-short">${escapeHtml(remainLabelShort)}</span></span>
              <span><span class="lbl-full">${escapeHtml(fmtMsg(m.windowShare, { win: fmtK(win), pct: winPct.toFixed(1) }))}</span><span class="lbl-short">${escapeHtml(fmtMsg(m.windowShareShort, { win: fmtK(win), pct: winPct.toFixed(1) }))}</span></span>
            </div>
          </div>

          ${highUsageHtml}

          <div class="tiles-grid">
            ${tilesHtml}
          </div>

          <div class="metrics-strip">
            <div class="m-cell">
              <span class="m-k">${escapeHtml(m.metricTurns)}</span>
              <span class="m-v mono">${escapeHtml(fmtMsg(m.metricTurnsVal, { n: active.turnCount }))}</span>
              <span class="m-sub mono"><span class="lbl-full">${escapeHtml(fmtMsg(m.metricStepsSub, { n: active.stepCount }))}</span><span class="lbl-short">${escapeHtml(fmtMsg(m.metricStepsSubShort, { n: active.stepCount }))}</span></span>
            </div>
            <div class="m-cell" title="${escapeHtml(active.outputTokPerSec != null ? fmtMsg(m.metricSpeedTip, { n: active.speedSampleCount || 1 }) : m.metricSpeedEmptyTip)}">
              <span class="m-k"><span class="lbl-full">${escapeHtml(m.metricSpeed)}</span><span class="lbl-short">${escapeHtml(m.metricSpeedShort)}</span></span>
              <span class="m-v mono">${active.outputTokPerSec != null ? `~${Math.round(active.outputTokPerSec)}` : '—'}</span>
              <span class="m-sub mono">${active.outputTokPerSec != null ? escapeHtml(m.metricSpeedSub) : ''}</span>
            </div>
            <div class="m-cell">
              <span class="m-k"><span class="lbl-full">${escapeHtml(m.metricCache)}</span><span class="lbl-short">${escapeHtml(m.metricCacheShort)}</span></span>
              <span class="m-v mono">${active.cacheHitRate}%</span>
              <span class="m-sub"><span class="lbl-full">${escapeHtml(m.metricCacheSub)}</span><span class="lbl-short">${escapeHtml(m.metricCacheSubShort)}</span></span>
            </div>
            <div class="m-cell">
              <span class="m-k"><span class="lbl-full">${escapeHtml(m.metricCompactions)}</span><span class="lbl-short">${escapeHtml(m.metricCompactionsShort)}</span></span>
              <span class="m-v mono">${escapeHtml(fmtMsg(m.metricCompactionsVal, { n: active.checkpointCount }))}</span>
              <span class="m-sub mono">${escapeHtml(compactionsSub)}</span>
            </div>
          </div>

          <div class="chart-box">
            ${renderTrendChart(active, budget)}
          </div>
        </section>

        <section class="panel list-panel">
          <div class="list-head">${escapeHtml(m.recentSessions)}</div>
          <div class="conv-list">
            ${convListHtml}
          </div>
        </section>
      </div>
    </div>
  `;

  document.getElementById('followBtn')?.addEventListener('click', () => {
    pinnedCid = null;
    switcherOpen = false;
    void refreshStats();
  });

  document.getElementById('autoBtn')?.addEventListener('click', () => {
    autoRefresh = !autoRefresh;
    syncPolling();
    render(true);
  });

  document.getElementById('refreshBtn')?.addEventListener('click', () => {
    void refreshStats();
  });

  document.getElementById('switcherBtn')?.addEventListener('click', (e) => {
    e.stopPropagation();
    switcherOpen = !switcherOpen;
    render(true);
  });

  document.getElementById('switchRunningBtn')?.addEventListener('click', () => {
    pinnedCid = null;
    switcherOpen = false;
    void refreshStats();
  });

  document.getElementById('compactBtn')?.addEventListener('click', async () => {
    if (compactSentRecently) return;
    let copied = false;
    try {
      await navigator.clipboard.writeText('/compact');
      copied = true;
    } catch {
      try {
        const ta = document.createElement('textarea');
        ta.value = '/compact';
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        document.body.appendChild(ta);
        ta.select();
        copied = document.execCommand('copy');
        document.body.removeChild(ta);
      } catch {
        copied = false;
      }
    }
    if (copied) {
      compactSentRecently = true;
      render(true);
      window.setTimeout(() => {
        compactSentRecently = false;
        render(true);
      }, 2000);
    }
  });

  document.getElementById('openLogBtn')?.addEventListener('click', async () => {
    if (logDrawerOpen) {
      logDrawerOpen = false;
      render(true);
      return;
    }
    const uri = latestData?.active?.transcriptUri;
    if (canSendMessage && uri) {
      try {
        const res = await app.request(
          {
            method: 'com.google.antigravity/toggle-aux-pane',
            params: { tabType: 'fileView', uri },
          } as never,
          z.looseObject({ isError: z.boolean().optional() }) as never
        );
        if (res && !(res as { isError?: boolean }).isError) {
          return;
        }
      } catch {
        // Fallback to built-in trajectory drawer below
      }
    }
    logDrawerOpen = true;
    render(true);
  });

  document.getElementById('closeLogBtn')?.addEventListener('click', () => {
    logDrawerOpen = false;
    render(true);
  });

  document.getElementById('copyPathBtn')?.addEventListener('click', async () => {
    const p = latestData?.active?.transcriptPath;
    if (!p) return;
    try {
      await navigator.clipboard.writeText(p);
      pathCopied = true;
      render(true);
      window.setTimeout(() => {
        pathCopied = false;
        render(true);
      }, 2000);
    } catch {
      // Clipboard blocked in sandboxed iframe
    }
  });

  document.querySelectorAll<HTMLButtonElement>('.rng-btn[data-range]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const rng = btn.dataset.range as ChartRange | undefined;
      if (rng && rng !== chartRange) {
        const prevIdx = RANGE_ORDER.indexOf(chartRange);
        const nextIdx = RANGE_ORDER.indexOf(rng);
        chartSlideDir = nextIdx > prevIdx ? 'right' : 'left';
        chartRange = rng;
        void refreshStats();
      }
    });
  });

  document.querySelectorAll<HTMLButtonElement>('.sw-item[data-cid], .conv-row[data-cid]').forEach((btn) => {
    btn.addEventListener('click', () => {
      const cid = btn.dataset.cid;
      if (cid) {
        pinnedCid = cid;
        switcherOpen = false;
        void refreshStats();
      }
    });
  });

  bindChartHover();

  if (prevScrollY > 0) {
    window.scrollTo(0, prevScrollY);
  }
}

document.addEventListener('click', (e) => {
  if (!switcherOpen) return;
  const target = e.target as HTMLElement | null;
  if (!target?.closest('.title-block')) {
    switcherOpen = false;
    render(true);
  }
});

async function refreshStats(): Promise<void> {
  if (inFlight) return;
  inFlight = true;
  try {
    const args: Record<string, string> = { chart_range: chartRange };
    if (pinnedCid) args.conversation_id = pinnedCid;
    const res = await app.callServerTool({
      name: 'get_context_stats',
      arguments: args,
    });
    if (res?.structuredContent) {
      latestData = res.structuredContent as unknown as MonitorPayload;
      lastUpdatedStr = fmtTimeNow();
      render(false);
    }
  } catch {
    // Ignore transient errors while frame closes or reloads
  } finally {
    inFlight = false;
  }
}

function syncPolling(): void {
  if (pollTimer !== null) {
    window.clearInterval(pollTimer);
    pollTimer = null;
  }
  if (autoRefresh && !document.hidden) {
    pollTimer = window.setInterval(() => {
      void refreshStats();
    }, 2000);
  }
}

document.addEventListener('visibilitychange', () => {
  if (document.hidden) {
    if (pollTimer !== null) {
      window.clearInterval(pollTimer);
      pollTimer = null;
    }
  } else {
    syncPolling();
    if (autoRefresh) {
      void refreshStats();
    }
  }
});

app.ontoolinput = ({ arguments: args }) => {
  const rec = args as Record<string, unknown> | undefined;
  const cid = rec?.conversation_id;
  if (typeof cid === 'string' && cid) {
    pinnedCid = cid;
  }
  const rng = rec?.chart_range;
  if (rng === 'auto' || rng === 'cycle' || rng === '50' || rng === 'all') {
    chartRange = rng;
  }
};

app.ontoolresult = (result) => {
  if (result?.structuredContent) {
    latestData = result.structuredContent as unknown as MonitorPayload;
    lastUpdatedStr = fmtTimeNow();
    render(false);
  }
};

app.onhostcontextchanged = (ctx) => {
  if (ctx.theme) applyDocumentTheme(ctx.theme);
  if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
  if (ctx.locale) {
    const next = resolveLocale(ctx.locale);
    if (next !== locale) {
      locale = next;
      render(true);
    }
  }
};

async function init(): Promise<void> {
  render(true);
  await app.connect();
  const ctx = app.getHostContext();
  if (ctx?.theme) applyDocumentTheme(ctx.theme);
  if (ctx?.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
  if (ctx?.locale) {
    locale = resolveLocale(ctx.locale);
  }
  syncPolling();
  if (!latestData) {
    void refreshStats();
  } else {
    render(true);
  }
}

void init();

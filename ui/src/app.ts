import {
  buildMarkdownDigest,
  copyTextToClipboard,
  escapeHtml as E,
  fmtCountdownSec,
  fmtK,
  fmtLocalHHMM,
  fmtPct,
  fmtResetDateTime,
  shortModel,
  toneClass,
} from './format';
import { fmtMsg as F, Locale, MESSAGES, resolveLocale } from './i18n';
import {
  applyDocumentTheme,
  applyHostFonts,
  applyHostStyleVariables,
  CallToolResult,
  HostContext,
  McpAppClient,
} from './mcp_client';
import { ActiveStats, ChartRange, MonitorPayload, QuotaMatrix, TurnStat } from './types';

interface Pt {
  x: number;
  y: number;
  turn: TurnStat;
}

const app = new McpAppClient({ name: 'Context Telemetry', version: '3.0.0' }, {});
let data: MonitorPayload | null = null;
let pinnedCid: string | null = null;
let chartRange: ChartRange = 'auto';
let autoSync = true;
let swOpen = false;
let logOpen = false;
let xrayOpen = typeof window !== 'undefined' ? window.innerWidth >= 900 : false;
let qmOpen = typeof window !== 'undefined' ? window.innerWidth >= 680 : false;
let xrUser = false;
let qmUser = false;
let canMsg = false;
let inFlight = false;
let lastSync = '';
let locale: Locale = resolveLocale();
let pts: Pt[] = [];
let hoverIdx: number | null = null;
let mounted = false;
const sigs: Record<string, string> = {};

const T = () => MESSAGES[locale];
const $ = (id: string) => document.getElementById(id);
const L = (a: string, b: string) => `<span class="lf">${E(a)}</span><span class="ls">${E(b)}</span>`;
const dotCls = (run?: string, open?: boolean) => (run === 'RUN_STATE_RUNNING' ? 'running' : open ? 'open' : '');

function nowStr(): string {
  const d = new Date();
  return [d.getHours(), d.getMinutes(), d.getSeconds()].map((n) => String(n).padStart(2, '0')).join(':');
}

function applyCtx(ctx?: HostContext): void {
  if (!ctx) return;
  if (ctx.theme) applyDocumentTheme(ctx.theme);
  if (ctx.styles?.variables) applyHostStyleVariables(ctx.styles.variables);
  if (ctx.styles?.css?.fonts) applyHostFonts(ctx.styles.css.fonts);
  if (ctx.locale) {
    const next = resolveLocale(ctx.locale);
    if (next !== locale) {
      locale = next;
      document.title = T().docTitle;
      for (const k in sigs) delete sigs[k];
      patchAll();
    }
  }
}

function parsePayload(res?: CallToolResult): MonitorPayload | null {
  const sc = res?.structuredContent as unknown as MonitorPayload | undefined;
  return sc && typeof sc === 'object' && 'revision' in sc ? sc : null;
}

function renderModelStrip(a: ActiveStats): string {
  const m = T();
  const o = a.orchestrator;
  const out: string[] = [];

  if (o?.active) {
    const b = o.phase === 'execute' ? m.orchExec : o.phase === 'plan' ? m.orchPlan : m.orchSingle;
    out.push(`<span class="ob">${E(b)}</span>`);
    if (o.plannerLabel && o.executorLabel && o.plannerLabel !== o.executorLabel) {
      out.push(`<span class="of"><span class="${o.phase === 'plan' ? 'fa' : 'fd'}">${E(shortModel(o.plannerLabel))}</span><span class="ar">→</span><span class="${o.phase === 'execute' ? 'fa' : 'fd'}">${E(shortModel(o.executorLabel))}</span></span>`);
    } else if (a.modelLabel) out.push(`<span class="mc">${E(a.modelLabel)}</span>`);
  } else if (a.modelLabel) out.push(`<span class="mc">${E(a.modelLabel)}</span>`);

  const q = a.quota;
  if (q) {
    const w = q.window || '';
    const wp = w ? `${w} ` : '';
    const ep = q.resetTime ? Date.parse(q.resetTime) : 0;
    const ra = w === '7d' ? fmtResetDateTime(q.resetTime) : fmtLocalHHMM(q.resetTime);
    if (q.resetPending) {
      const tip = F(m.quotaResetSyncTip, { win: w || m.quotaLabel, time: ra || '-', pct: q.remainingPct.toFixed(1) });
      out.push(`<span class="qc mo qrs" title="${E(tip)}"><span class="qw">${E(wp + m.quotaResetSyncWide)}</span><span class="qn">${E(wp + m.quotaResetSyncNarrow)}</span><span class="qm">${E(wp)}↻</span></span>`);
    } else {
      const ps = `${q.remainingPct.toFixed(0)}%`;
      const cls = q.remainingPct <= 10 ? 'qd2' : q.remainingPct <= 25 ? 'qw2' : '';
      const rt = q.remainingSec ? fmtCountdownSec(q.remainingSec) : '';
      const tip = F(m.quotaFullTip, { win: w || m.quotaLabel, pct: q.remainingPct.toFixed(1), reset: ra ? F(m.quotaReset, { time: ra }) : '-' });
      const cd = ep > 0 ? ` data-r="${ep}"` : '';
      out.push(`<span class="qc mo ${cls}" title="${E(tip)}"><span class="qw">${E(wp)}${ps}${rt ? ` · <span${cd}>${E(rt)}</span>` : ''}</span><span class="qn">${E(wp)}${ps}${rt ? ` <span${cd}>${E(rt)}</span>` : ''}</span><span class="qm">${E(wp)}${ps}</span></span>`);
    }
  }
  return out.join('');
}

function renderXRay(a: ActiveStats): string {
  const x = a.xray;
  if (!x) return '';
  const m = T();
  const sum = F(m.xraySummary, { tools: x.topTools.length, spikes: x.topSpikes.length, drops: x.cacheDropAlerts.length });
  let body = '';
  if (xrayOpen) {
    const bs: string[] = [];
    if (x.topTools.length) {
      const mx = Math.max(...x.topTools.map((t) => t.estTokens), 1);
      bs.push(`<div><div class="xh">${E(m.xrayTopTools)}</div>${x.topTools.slice(0, 5).map((t) => `<div class="xr"><span class="xn mo" title="${E(t.name)}">${E(t.name)}</span>${t.truncatedCount ? `<span class="mt2">${E(m.xrayTruncTag)}×${t.truncatedCount}</span>` : ''}<span class="xbr"><span class="xbf" style="width:${Math.max(4, Math.round((t.estTokens / mx) * 100))}%"></span></span><span class="xv mo">${fmtK(t.estTokens)} · ${E(F(m.xrayCallsFmt, { n: t.calls }))}</span></div>`).join('')}</div>`);
    }
    if (x.topSpikes.length) {
      bs.push(`<div><div class="xh">${E(m.xrayTopSpikes)}</div>${x.topSpikes.slice(0, 4).map((s) => `<div class="xr"><span class="mo" style="font-weight:600;flex-shrink:0">T${s.turnIndex}</span><span class="xn" title="${E(s.triggerTools.join(', '))}">${E(s.triggerTools.join(', ') || '-')}</span>${s.hadTruncatedOutput ? `<span class="mt2">${E(m.xrayTruncTag)}</span>` : ''}${s.hasMedia ? `<span class="mt2">${E(m.xrayMediaTag)}</span>` : ''}<span class="xv mo tone-warn">+${fmtK(s.deltaTokens)}</span></div>`).join('')}</div>`);
    }
    if (x.cacheDropAlerts.length) {
      const cm = { family_switch: m.xrayCauseFamily, model_switch: m.xrayCauseModel, prefix_invalidation: m.xrayCausePrefix };
      bs.push(`<div><div class="xh">${E(m.xrayCacheDrops)}</div>${x.cacheDropAlerts.slice(0, 3).map((d) => `<div class="xr"><span class="mo" style="font-weight:600;flex-shrink:0">T${d.turnIndex}</span><span class="xn">${E(cm[d.cause])}</span><span class="mt2 dn mo">${d.prevHitPct}%→${d.curHitPct}%</span></div>`).join('')}</div>`);
    }
    body = `<div class="xb">${bs.length ? bs.join('') : `<div class="ms2">${E(m.xrayNoIssues)}</div>`}</div>`;
  }
  return `<div class="xw"><button class="xt" data-a="xr"><span>${E(m.xrayTitle)} ${xrayOpen ? '▾' : '▸'}</span><span class="xs">${E(sum)}</span></button>${body}</div>`;
}

function renderQM(qm?: QuotaMatrix | null): string {
  if (!qm?.pools.length) return '';
  const m = T();
  const sum = qm.pools.slice(0, 3).map((p) => `${p.family.toUpperCase()} ${p.remainingPct.toFixed(0)}%`).join(' · ');
  const list = qmOpen
    ? `<div class="ql">${qm.pools.map((p) => {
        const rc = `qr${p.isActive ? ' ac' : ''}${p.isExhausted ? ' ex' : ''}`;
        const fc = p.status === 'exhausted' || p.status === 'critical' ? 'dn' : p.status === 'warn' ? 'wn' : '';
        const bd = p.isExhausted ? `<span class="mt2 dn">${E(m.quotaExhaustedTag)}</span>` : p.isActive ? `<span class="mt2 ac">${E(m.quotaActiveTag)}</span>` : '';
        const ep = p.resetTime ? Date.parse(p.resetTime) : 0;
        const rh = p.resetPending ? `<span class="qrs">${E(m.quotaResetSyncNarrow)}</span>` : ep > 0 ? `<span class="mo" data-r="${ep}">${E(fmtCountdownSec(p.remainingSec))}</span>` : '<span>-</span>';
        const bh = p.burn ? `<span class="mo">${E(F(m.quotaBurnFmt, { delta: p.burn.deltaPct.toFixed(1), min: p.burn.elapsedMin }))}</span>` : '';
        return `<div class="${rc}" title="${E(p.memberGroups.join(', '))}"><div class="qt"><span class="qlb">${E(p.poolLabel)}</span>${bd}<span class="qp mo">${p.remainingPct.toFixed(0)}%</span></div><div class="qbr"><div class="qf ${fc}" style="width:${Math.max(0, Math.min(100, p.remainingPct))}%"></div></div><div class="qu"><span>${E(p.window || '-')} · ${rh}</span>${bh}</div></div>`;
      }).join('')}</div>`
    : '';
  return `<section class="pn"><button class="xt" data-a="qm"><span>${L(m.quotaMatrixTitle, m.quotaMatrixShort)} ${qmOpen ? '▾' : '▸'}</span><span class="xs mo">${E(sum)}</span></button>${list}</section>`;
}

function renderSubs(a: ActiveStats): string {
  const ss = a.subagents;
  const r = a.subagentRollup;
  if (!ss?.length || !r) return '';
  const m = T();
  const rows = ss.map((s) => `<button class="sr${s.depth >= 2 ? ' d2' : ''}" data-a="sel" data-c="${E(s.conversationId)}"><span class="cs ${dotCls(s.runState, s.isOpen)}"></span><span class="xn">${E(s.typeName ? `${s.typeName} · ${s.fallbackId}` : s.fallbackId)}</span><span class="ms2 mo">${E(shortModel(s.modelLabel || s.model))}</span><span class="xv mo">${fmtK(s.peakContextTokens)}</span></button>`).join('');
  return `<section class="pn"><div class="lh2" style="margin-bottom:2px">${E(m.subagentsTitle)}</div><div class="ms2 mo" style="margin-bottom:4px">${E(F(m.subagentsRollup, { count: r.subagentCount, turns: r.combinedTurns, out: fmtK(r.combinedOutputTokens) }))}</div><div class="sl">${rows}</div></section>`;
}

function updateSvg(a: ActiveStats): void {
  const svg = $('csv') as SVGSVGElement | null;
  const meta = $('cm');
  if (!svg || !meta) return;
  const turns = a.turns || [];
  const m = T();
  if (!turns.length) {
    pts = [];
    svg.innerHTML = '';
    meta.innerHTML = `<span class="emp" style="padding:8px 0;width:100%">${E(m.waitingTurns)}</span>`;
    return;
  }
  const W = 320, H = 76, pL = 4, pR = 4, pT = 8, pB = 6, pw = W - pL - pR, ph = H - pT - pB;
  const maxT = Math.max(...turns.map((t) => t.totalContext), 1);
  const yMax = Math.max(maxT * 1.12, a.compactThreshold * 1.04, 10_000);
  const tx = (i: number) => (turns.length === 1 ? pL + pw / 2 : pL + (i / (turns.length - 1)) * pw);
  const ty = (v: number) => pT + ph - Math.min(1, Math.max(0, v / yMax)) * ph;

  pts = turns.map((turn, i) => ({ x: tx(i), y: ty(turn.totalContext), turn }));
  const ld = pts.map((p, i) => `${i ? 'L' : 'M'}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  const by = (pT + ph).toFixed(1);
  const ad = `${ld} L${pts[pts.length - 1].x.toFixed(1)},${by} L${pts[0].x.toFixed(1)},${by} Z`;
  const ly = ty(a.compactThreshold).toFixed(1);

  const mk = pts.map((p) => (p.turn.isCompactPoint ? `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3" fill="#f59e0b"/>` : p.turn.modelSwitch ? `<line x1="${p.x.toFixed(1)}" y1="${pT}" x2="${p.x.toFixed(1)}" y2="${by}" stroke="#8b5cf6" stroke-width="1" stroke-dasharray="2,2" opacity=".7"/>` : '')).join('');
  const ap = $('cap'), lp = $('clp'), ll = $('cll'), mg = $('cmk');
  if (ap && lp && ll && mg) {
    ap.setAttribute('d', ad);
    lp.setAttribute('d', ld);
    ll.setAttribute('y1', ly);
    ll.setAttribute('y2', ly);
    mg.innerHTML = mk;
  } else {
    svg.innerHTML = `<defs><linearGradient id="cg" x1="0" y1="0" x2="0" y2="1"><stop offset="0%" stop-color="#3b82f6" stop-opacity=".28"/><stop offset="100%" stop-color="#3b82f6" stop-opacity=".02"/></linearGradient></defs><line id="cll" x1="${pL}" y1="${ly}" x2="${W - pR}" y2="${ly}" stroke="#f59e0b" stroke-width="1" stroke-dasharray="3,3" opacity=".75"/><path id="cap" d="${ad}" fill="url(#cg)"/><path id="clp" d="${ld}" fill="none" stroke="#3b82f6" stroke-width="1.8" stroke-linejoin="round"/><g id="cmk">${mk}</g><line id="cch" x1="0" y1="${pT}" x2="0" y2="${by}" stroke="var(--color-border-secondary,#94a3b8)" stroke-width="1" stroke-dasharray="2,2" visibility="hidden"/><circle id="chd" cx="0" cy="0" r="3.5" fill="#3b82f6" stroke="#fff" stroke-width="1.5" visibility="hidden"/>`;
  }
  const f0 = turns[0], f1 = turns[turns.length - 1];
  meta.innerHTML = `<span class="mo">${E(F(m.chartT1, { t: f0.turnIndex, n: fmtK(f0.totalContext) }))}</span><span class="mm mo">${E(F(m.chartPeak, { n: fmtK(maxT) }))}</span><span class="mo">${E(F(m.chartTn, { t: f1.turnIndex, n: fmtK(f1.totalContext) }))}</span>`;
  if (hoverIdx !== null && pts[hoverIdx]) showHover(hoverIdx);
}

function showHover(idx: number): void {
  const pt = pts[idx], st = $('cst'), tip = $('ctp'), ch = $('cch'), hd = $('chd');
  if (!pt || !st || !tip || !ch || !hd) return;
  hoverIdx = idx;
  const xs = pt.x.toFixed(1);
  ch.setAttribute('x1', xs);
  ch.setAttribute('x2', xs);
  ch.setAttribute('visibility', 'visible');
  hd.setAttribute('cx', xs);
  hd.setAttribute('cy', pt.y.toFixed(1));
  hd.setAttribute('visibility', 'visible');
  const m = T(), bs: string[] = [];
  if (pt.turn.isCompactPoint) bs.push(`<span class="tbd am">${E(m.tipCompactBadge)}</span>`);
  if (pt.turn.familySwitch) bs.push(`<span class="tbd vi">${E(m.tipFamilySwitchBadge)}</span>`);
  else if (pt.turn.modelSwitch) bs.push(`<span class="tbd vi">${E(m.tipSwitchBadge)}</span>`);
  tip.innerHTML = `<div class="th mo">${E(F(m.tipTurn, { t: pt.turn.turnIndex }))} · ${fmtK(pt.turn.totalContext)}</div>${pt.turn.modelLabel ? `<div class="tm">${E(pt.turn.modelLabel)}</div>` : ''}${bs.length ? `<div class="tbg">${bs.join('')}</div>` : ''}`;
  tip.classList.add('on');
  const sw = st.clientWidth || 320, px = (pt.x / 320) * sw, tw = tip.offsetWidth || 120;
  const left = Math.max(0, Math.min(sw - tw, px - tw / 2));
  tip.style.left = `${left.toFixed(1)}px`;
  tip.style.setProperty('--cx', `${Math.max(8, Math.min(tw - 8, px - left)).toFixed(1)}px`);
}

function hideHover(): void {
  hoverIdx = null;
  $('cch')?.setAttribute('visibility', 'hidden');
  $('chd')?.setAttribute('visibility', 'hidden');
  $('ctp')?.classList.remove('on');
}

function mountShell(): void {
  const root = $('app');
  if (!root || mounted) return;
  mounted = true;
  root.innerHTML = `<div class="sh"><header class="hd" id="s0"></header><div id="s1"></div><div id="s2"></div><div class="mg"><section class="pn"><div id="s3"></div><div id="s4"></div><div id="s5"></div><div id="s6"></div><div id="s7"></div><div class="cb"><div class="cp" id="s8"></div><div class="cst" id="cst"><div class="ctp" id="ctp"></div><svg class="csv" id="csv" viewBox="0 0 320 76" preserveAspectRatio="none"></svg></div><div class="cm" id="cm"></div></div><div id="s9"></div></section><div class="sc"><div id="s10"></div><div id="s11"></div><section class="pn" id="s12"></section></div></div></div>`;

  root.addEventListener('click', (ev) => {
    const el = (ev.target as HTMLElement | null)?.closest<HTMLElement>('[data-a]');
    if (!el) {
      if (swOpen && !(ev.target as HTMLElement | null)?.closest('.tb')) { swOpen = false; patchTop(); }
      return;
    }
    const a = el.dataset.a;
    if (a === 'pin' && pinnedCid) { pinnedCid = null; void refresh(false); }
    else if (a === 'sync') { autoSync = !autoSync; patchHead(); }
    else if (a === 'ref') void refresh(true);
    else if (a === 'sw') { swOpen = !swOpen; patchTop(); }
    else if (a === 'sel' && el.dataset.c) { pinnedCid = el.dataset.c; swOpen = false; void refresh(false); }
    else if (a === 'rng' && el.dataset.g && el.dataset.g !== chartRange) { chartRange = el.dataset.g as ChartRange; void refresh(false); }
    else if (a === 'xr') { xrUser = true; xrayOpen = !xrayOpen; patchXR(); }
    else if (a === 'qm') { qmUser = true; qmOpen = !qmOpen; patchQM(); }
    else if (a === 'cp') void copyTextToClipboard('/compact').then((ok) => { if (ok) { el.textContent = T().compactSent; setTimeout(() => { el.textContent = T().compactBtn; }, 1800); } });
    else if (a === 'dg' && data) void copyTextToClipboard(buildMarkdownDigest(data, locale)).then((ok) => { if (ok) { const l = el.querySelector('.lf'); if (l) l.textContent = T().digestCopied; setTimeout(() => { if (l) l.textContent = T().digestBtn; }, 1800); } });
    else if (a === 'log') void openLog();
    else if (a === 'pth' && data?.active?.transcriptPath) void copyTextToClipboard(data.active.transcriptPath).then((ok) => { if (ok) { el.textContent = T().copiedPath; setTimeout(() => { el.textContent = T().copyPathBtn; }, 1600); } });
    else if (a === 'clg') { logOpen = false; patchLog(); }
  });

  const st = $('cst');
  if (st) {
    st.addEventListener('pointermove', (ev) => {
      if (!pts.length) return;
      const r = st.getBoundingClientRect();
      if (r.width <= 0) return;
      const rx = ((ev.clientX - r.left) / r.width) * 320;
      let bi = 0, bd = 1e9;
      for (let i = 0; i < pts.length; i++) { const d = Math.abs(pts[i].x - rx); if (d < bd) { bd = d; bi = i; } }
      showHover(bi);
    });
    st.addEventListener('pointerleave', hideHover);
  }
}

async function openLog(): Promise<void> {
  const uri = data?.active?.transcriptUri;
  if (uri && canMsg) {
    try {
      const r = await app.request<{ isError?: boolean }>('com.google.antigravity/toggle-aux-pane', { tabType: 'fileView', uri });
      if (!r?.isError) return;
    } catch { /* fallback */ }
  }
  logOpen = !logOpen;
  patchHead();
  patchLog();
}

function patch(id: string, sig: string, html: string): void {
  if (sigs[id] === sig) return;
  const el = $(id);
  if (!el) return;
  sigs[id] = sig;
  el.innerHTML = html;
}

function patchHead(): void {
  const m = T();
  const sTip = `${autoSync ? m.syncLiveTip : m.syncPausedTip}${lastSync ? ` (${m.lastSyncPrefix} ${lastSync})` : ''}`;
  const sig = `${pinnedCid ? 1 : 0}|${autoSync ? 1 : 0}|${logOpen ? 1 : 0}|${locale}|${lastSync}`;
  patch('s0', sig, `<button class="mp${pinnedCid ? '' : ' on'}" data-a="pin" title="${E(pinnedCid ? m.modePinnedTip : m.modeAutoTip)}"><span class="pd${pinnedCid ? '' : ' on'}"></span>${L(pinnedCid ? m.modePinned : m.modeAuto, pinnedCid ? m.modePinnedShort : m.modeAuto)}</button><div class="ha"><button class="ab" data-a="dg" title="${E(m.digestTip)}">📋<span class="lf">${E(m.digestBtn)}</span></button><button class="lb${logOpen ? ' on' : ''}" data-a="log" title="${E(m.openLogTip)}">≡<span class="lf">${E(m.openLogBtn)}</span></button><button class="ab${autoSync ? ' on' : ''}" data-a="sync" title="${E(sTip)}"><span class="sd${autoSync ? ' on' : ''}"></span><span class="lf">${E(autoSync ? m.syncLive : m.syncPaused)}</span></button><button class="ab" data-a="ref" title="${E(m.refreshNowTip)}">↻</button></div>`);
}

function patchToast(): void {
  const ro = data?.runningOther, m = T();
  patch('s1', ro ? `${ro.conversationId}|${ro.title}|${locale}` : '', ro ? `<div class="rt"><span class="cs running"></span><span class="el">${E(F(m.runningOtherToast, { title: ro.title || ro.fallbackId }))}</span><button class="bt" data-a="sel" data-c="${E(ro.conversationId)}">${E(m.switchAction)}</button></div>` : '');
}

function patchLog(): void {
  const a = data?.active, m = T();
  if (!logOpen || !a) { patch('s2', '', ''); return; }
  const rows = (a.recentTurns || []).map((r) => `<tr><td class="mo">T${r.turnIndex}</td><td class="mo">${fmtK(r.input)}</td><td class="mo">${fmtK(r.cache)}</td><td class="mo">${fmtK(r.output)}</td><td class="mo b">${fmtK(r.totalContext)}</td></tr>`).join('');
  patch('s2', `${a.conversationId}|${a.stepCount}|${locale}`, `<section class="pn ld"><div class="lh"><span class="lt">${E(m.logDrawerTitle)}</span><div class="la">${a.transcriptPath ? `<button class="lmb" data-a="pth">${E(m.copyPathBtn)}</button>` : ''}<button class="lmb" data-a="clg">${E(m.closeBtn)}</button></div></div>${a.transcriptPath ? `<div class="lp mo" title="${E(a.transcriptPath)}">${E(a.transcriptPath)}</div>` : ''}<table class="ltb"><thead><tr><th>${E(m.colTurn)}</th><th>${E(m.colInput)}</th><th>${E(m.colCache)}</th><th>${E(m.colOutput)}</th><th>${E(m.colTotal)}</th></tr></thead><tbody>${rows}</tbody></table></section>`);
}

function patchTop(): void {
  const a = data?.active;
  if (!a) return;
  const m = T(), cs = data?.conversations || [];
  const title = a.title || F(m.sessionFallback, { id: a.fallbackId });
  const qS = a.quota ? `${a.quota.remainingPct}:${a.quota.resetTime}:${a.quota.resetPending ? 1 : 0}` : '';
  const sig = `${a.conversationId}|${title}|${dotCls(a.runState, a.isOpen)}|${a.model}|${a.orchestrator.phase}|${qS}|${swOpen ? 1 : 0}|${cs.length}|${locale}`;
  const menu = swOpen ? `<div class="sm">${cs.map((c) => { const p = c.compactThreshold > 0 ? Math.round((c.currentContextTokens / c.compactThreshold) * 100) : 0; return `<button class="si${c.conversationId === a.conversationId ? ' on' : ''}" data-a="sel" data-c="${E(c.conversationId)}"><span class="cs ${dotCls(c.runState, c.isOpen)}"></span><span class="swt">${E(c.title || F(m.sessionFallback, { id: c.fallbackId }))}</span><span class="swp mo ${toneClass(p)}">${p}%</span></button>`; }).join('')}</div>` : '';
  patch('s3', sig, `<div class="tb"><button class="tbt" data-a="sw" title="${E(m.switchSessionTip)}"><span class="cs ${dotCls(a.runState, a.isOpen)}"></span><span class="ct">${E(title)}</span><span class="chv">${swOpen ? '▴' : '▾'}</span></button>${menu}<div class="ms">${renderModelStrip(a)}</div></div>`);
}

function patchGauge(): void {
  const a = data?.active;
  if (!a) return;
  const m = T();
  const pct = a.compactThreshold > 0 ? (a.currentContextTokens / a.compactThreshold) * 100 : 0;
  const wp = a.windowTokens > 0 ? (a.currentContextTokens / a.windowTokens) * 100 : 0;
  const df = a.compactThreshold - a.currentContextTokens;
  const lw = df >= 0 ? F(m.beforeCompact, { n: fmtK(df) }) : F(m.overCompact, { n: fmtK(-df) });
  const ls = df >= 0 ? F(m.beforeCompactShort, { n: fmtK(df) }) : F(m.overCompactShort, { n: fmtK(-df) });
  const ww = F(m.windowShare, { win: fmtK(a.windowTokens), pct: wp.toFixed(1) });
  const ws = F(m.windowShareShort, { win: fmtK(a.windowTokens), pct: wp.toFixed(0) });
  const b = a.breakdown, base = Math.max(a.compactThreshold, a.currentContextTokens, 1);
  const segs = [[b.systemPrompt, '#6366f1', m.catSystem], [b.toolDefs, '#8b5cf6', m.catTools], [b.messages, '#3b82f6', m.catMessages], [b.toolIo, '#10b981', m.catToolIo]] as const;
  const eta = a.xray?.compactionEta;
  let ec = '';
  if (eta) {
    const rc = `rk-${eta.riskLevel}`;
    if (eta.etaTurns === 0) ec = `<span class="ec ${rc}">${L(m.etaImminent, m.etaImminentShort)}</span>`;
    else if (eta.etaTurns !== null) {
      const ns = eta.etaCapped ? '99+' : String(eta.etaTurns);
      ec = `<span class="ec mo ${rc}">${L(F(m.etaTurns, { n: ns, delta: fmtK(eta.avgDeltaPerTurn) }), F(m.etaTurnsShort, { n: ns }))}</span>`;
    }
  }
  const gs = `${a.currentContextTokens}|${a.compactThreshold}|${a.windowTokens}|${b.systemPrompt}|${b.toolDefs}|${b.messages}|${b.toolIo}|${eta?.etaTurns}|${eta?.riskLevel}|${locale}`;
  patch('s4', gs, `<div class="gh"><div class="gn"><span class="gu mo">${fmtK(a.currentContextTokens)}</span><span class="gc mo">/ ${fmtK(a.compactThreshold)} <span class="cl0">${E(m.compactLimit)}</span></span></div><span class="gp mo ${toneClass(pct)}">${fmtPct(pct)}</span></div><div class="tw"><div class="tk">${segs.map(([v, c]) => `<div class="sg" style="width:${((v / base) * 100).toFixed(2)}%;background:${c}"></div>`).join('')}</div><div class="st"><span class="mo">${L(lw, ls)}</span><span class="mo">${L(ww, ws)}</span></div></div>${ec ? `<div class="er">${ec}</div>` : ''}`);
  patch('s5', pct >= 85 ? `1|${locale}` : '0', pct >= 85 ? `<div class="wb"><span class="wt">${E(m.highUsageTip)}</span><button class="wbt" data-a="cp">${E(m.compactBtn)}</button></div>` : '');
  const tc = Math.max(a.currentContextTokens, 1);
  patch('s6', gs, `<div class="tg">${segs.map(([v, c, lb]) => `<div class="tl" style="--ac:${c}"><div class="tll"><span class="sq"></span>${E(lb)}</div><div class="tv mo"><span>${fmtK(v)}</span><span class="tp">${Math.round((v / tc) * 100)}%</span></div></div>`).join('')}</div>`);
  const spTip = a.outputTokPerSec != null ? F(m.metricSpeedTip, { n: a.speedSampleCount || 0 }) : m.metricSpeedEmptyTip;
  patch('s7', `${a.turnCount}|${a.stepCount}|${a.outputTokPerSec}|${a.cacheHitRate}|${a.checkpointCount}|${a.peakContextTokens}|${locale}`, `<div class="m4"><div class="m1"><span class="mk">${E(m.metricTurns)}</span><span class="mv mo">${E(F(m.metricTurnsVal, { n: a.turnCount }))}</span><span class="ms2 mo">${E(F(m.metricStepsSub, { n: a.stepCount }))}</span></div><div class="m1" title="${E(spTip)}"><span class="mk">${L(m.metricSpeed, m.metricSpeedShort)}</span><span class="mv mo">${a.outputTokPerSec != null ? `~${a.outputTokPerSec}` : '—'}</span><span class="ms2 mo">${E(m.metricSpeedSub)}</span></div><div class="m1"><span class="mk">${L(m.metricCache, m.metricCacheShort)}</span><span class="mv mo">${a.cacheHitRate}%</span><span class="ms2">${E(m.metricCacheSub)}</span></div><div class="m1"><span class="mk">${L(m.metricCompactions, m.metricCompactionsShort)}</span><span class="mv mo">${E(F(m.metricCompactionsVal, { n: a.checkpointCount }))}</span><span class="ms2 mo">${E(F(m.metricPeakSub, { n: fmtK(a.peakContextTokens) }))}</span></div></div>`);
}

function patchChart(): void {
  const a = data?.active;
  if (!a) return;
  const m = T();
  const rgs: Array<[ChartRange, string]> = [['auto', m.rangeAuto], ['cycle', m.rangeCycle], ['50', m.range50], ['all', m.rangeAll]];
  patch('s8', `${chartRange}|${locale}`, `<div class="clg"><span class="lgi"><span class="lgd am"></span>${E(m.legendCompact)}</span><span class="lgi"><span class="lg2 vi"></span>${E(m.legendSwitch)}</span><span class="lgi"><span class="lg2 am"></span>${E(m.legendLimit)}</span></div><div class="rg">${rgs.map(([k, l]) => `<button class="rb${chartRange === k ? ' on' : ''}" data-a="rng" data-g="${k}">${E(l)}</button>`).join('')}</div>`);
  updateSvg(a);
}

const patchXR = () => { const a = data?.active; if (a) patch('s9', `${a.conversationId}|${a.stepCount}|${xrayOpen ? 1 : 0}|${locale}`, renderXRay(a)); };
const patchQM = () => { const q = data?.quotaMatrix; patch('s10', `${q?.pools.map((p) => `${p.poolId}:${p.remainingPct}:${p.resetPending ? 1 : 0}:${p.burn?.deltaPct ?? ''}`).join(',') || ''}|${qmOpen ? 1 : 0}|${locale}`, renderQM(q)); };
const patchSubs = () => { const a = data?.active; patch('s11', `${a?.subagents?.map((s) => `${s.conversationId}:${s.turnCount}:${s.runState}`).join(',') || ''}|${locale}`, a ? renderSubs(a) : ''); };

function patchList(): void {
  const cs = data?.conversations || [], aid = data?.active?.conversationId || '', m = T();
  const sig = `${aid}|${cs.map((c) => `${c.conversationId}:${c.currentContextTokens}:${c.runState}:${c.isOpen ? 1 : 0}`).join(',')}|${locale}`;
  const rows = cs.map((c) => {
    const p = c.compactThreshold > 0 ? Math.round((c.currentContextTokens / c.compactThreshold) * 100) : 0;
    const tn = toneClass(p);
    return `<button class="cr${c.conversationId === aid ? ' on' : ''}" data-a="sel" data-c="${E(c.conversationId)}"><div class="crt"><span class="cs ${dotCls(c.runState, c.isOpen)}"></span><span class="cn">${E(c.title || F(m.sessionFallback, { id: c.fallbackId }))}</span><span class="cp2 mo ${tn}">${p}%</span></div><div class="csb"><span class="sbl">${E(shortModel(c.modelLabel || c.model))}</span><span class="sbr mo">${fmtK(c.currentContextTokens)} · ${E(F(m.turnsCountShort, { n: c.turnCount }))}</span></div><div class="mt"><div class="mf ${tn}" style="width:${Math.min(100, p)}%"></div></div></button>`;
  }).join('');
  patch('s12', sig, `<div class="lh2">${E(m.recentSessions)}</div><div class="cl">${rows}</div>`);
}

function patchAll(): void {
  const root = $('app');
  if (!root) return;
  if (!data) { root.innerHTML = `<div class="emp">${E(T().connecting)}</div>`; mounted = false; return; }
  if (!data.active) { root.innerHTML = `<div class="emp">${E(T().noTranscripts)}</div>`; mounted = false; return; }
  mountShell();
  patchHead();
  patchToast();
  patchLog();
  patchTop();
  patchGauge();
  patchChart();
  patchXR();
  patchQM();
  patchSubs();
  patchList();
}

setInterval(() => {
  if (document.hidden) return;
  const now = Date.now();
  for (const el of document.querySelectorAll<HTMLElement>('[data-r]')) {
    const ep = Number(el.dataset.r);
    if (!Number.isFinite(ep) || ep <= 0) continue;
    const txt = fmtCountdownSec(Math.max(0, Math.floor((ep - now) / 1000)));
    if (el.textContent !== txt) el.textContent = txt;
  }
}, 1000);

async function refresh(force = false): Promise<void> {
  if (inFlight) return;
  inFlight = true;
  try {
    const args: Record<string, string | boolean> = { chart_range: chartRange };
    if (pinnedCid) args.conversation_id = pinnedCid;
    if (force) args.force_refresh = true;
    else if (data?.revision) args.known_revision = data.revision;
    const p = parsePayload(await app.callServerTool({ name: 'get_context_stats', arguments: args }));
    if (p) {
      lastSync = nowStr();
      if (p.notModified) patchHead();
      else { data = p; patchAll(); }
    }
  } catch { /* keep last view */ } finally { inFlight = false; }
}

app.ontoolresult = (r) => { const p = parsePayload(r); if (p && !p.notModified) { data = p; lastSync = nowStr(); patchAll(); } };
app.onhostcontextchanged = applyCtx;
window.addEventListener('resize', () => {
  if (!qmUser) { const q = window.innerWidth >= 680; if (q !== qmOpen) { qmOpen = q; patchQM(); } }
  if (!xrUser) { const x = window.innerWidth >= 900; if (x !== xrayOpen) { xrayOpen = x; patchXR(); } }
});
document.addEventListener('visibilitychange', () => { if (!document.hidden && autoSync) void refresh(false); });
setInterval(() => { if (autoSync && !document.hidden) void refresh(false); }, 2000);

(async () => {
  document.title = T().docTitle;
  patchAll();
  try {
    const init = await app.connect();
    canMsg = Boolean(init?.hostCapabilities?.message || init?.hostCapabilities?.experimental);
    applyCtx(init?.hostContext);
  } catch { /* standalone preview */ }
  void refresh(false);
})();

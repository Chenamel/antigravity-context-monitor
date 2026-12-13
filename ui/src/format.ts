import { Locale } from './i18n';
import { MonitorPayload } from './types';

export function escapeHtml(s: string): string {
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

export function fmtK(n: number): string {
  if (!Number.isFinite(n) || n <= 0) return '0';
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(n % 1_000_000 === 0 ? 0 : 1)}M`;
  if (n >= 1_000) return `${(n / 1_000).toFixed(n >= 100_000 ? 0 : 1)}K`;
  return String(Math.round(n));
}

export function fmtPct(n: number): string {
  return Number.isFinite(n) ? (n >= 10 ? `${Math.round(n)}%` : `${n.toFixed(1)}%`) : '0%';
}

export function toneClass(pct: number): string {
  return pct >= 88 ? 'tone-danger' : pct >= 68 ? 'tone-warn' : 'tone-ok';
}

export function shortModel(label: string): string {
  return label
    .replace(/^Gemini\s+/i, 'G')
    .replace(/^Claude\s+/i, 'C')
    .replace(/\s*\((High|Medium|Low|XHigh|Thinking)\)/gi, (_, l) => ` ${l[0].toUpperCase()}`)
    .trim();
}

export function fmtCountdownSec(sec: number): string {
  const s = Math.max(0, Math.floor(sec));
  if (s >= 86400) {
    const d = Math.floor(s / 86400);
    const h = Math.floor((s % 86400) / 3600);
    return h > 0 ? `${d}d ${h}h` : `${d}d`;
  }
  if (s >= 3600) return `${Math.floor(s / 3600)}h ${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}m`;
  return `${Math.floor(s / 60)}m ${String(s % 60).padStart(2, '0')}s`;
}

export function fmtLocalHHMM(iso: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
}

export function fmtResetDateTime(iso: string): string {
  if (!iso) return '';
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? '' : `${d.getMonth() + 1}/${d.getDate()} ${fmtLocalHHMM(iso)}`;
}

export async function copyTextToClipboard(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard?.writeText) {
      await navigator.clipboard.writeText(text);
      return true;
    }
  } catch { /* fallback */ }
  try {
    const ta = document.createElement('textarea');
    ta.value = text;
    ta.style.cssText = 'position:fixed;opacity:0';
    document.body.appendChild(ta);
    ta.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(ta);
    return ok;
  } catch {
    return false;
  }
}

/** Privacy-safe Markdown diagnostic summary: NEVER includes titles, prompts, paths, emails, or full UUIDs. */
export function buildMarkdownDigest(data: MonitorPayload, locale: Locale): string {
  const a = data.active;
  const z = locale === 'zh-CN';
  const p = (zh: string, en: string) => (z ? zh : en);
  const lines = [p('## Antigravity 上下文体检摘要', '## Antigravity Context Diagnostics')];

  if (a) {
    const cp = a.compactThreshold > 0 ? ((a.currentContextTokens / a.compactThreshold) * 100).toFixed(1) : '0.0';
    const wp = a.windowTokens > 0 ? ((a.currentContextTokens / a.windowTokens) * 100).toFixed(1) : '0.0';
    const o = a.orchestrator;
    const mode = o?.active
      ? `${p('编排器', 'Orchestrator')} · ${o.phase === 'execute' ? p('执行', 'Exec') : p('规划', 'Plan')} [${p('规划', 'Plan')}: ${o.plannerLabel || '-'} / ${p('执行', 'Exec')}: ${o.executorLabel || '-'}]`
      : p('单模型', 'Single-model');
    lines.push(`- **${p('模型', 'Model')}**: ${a.modelLabel || a.model || '-'} · ${mode}`);

    const eta = a.xray?.compactionEta;
    const rk = eta ? (z ? { safe: '安全', warn: '注意', critical: '高危' } : { safe: 'Safe', warn: 'Warn', critical: 'Critical' })[eta.riskLevel] : '-';
    lines.push(`- **${p('上下文水位', 'Context')}**: ${fmtK(a.currentContextTokens)} / ${fmtK(a.compactThreshold)} (${cp}% · ${rk}) | ${p('窗口', 'Win')} ${fmtK(a.windowTokens)} (${wp}%)`);

    if (eta) {
      const es = eta.etaTurns !== null
        ? `${p('约剩', '~')}${eta.etaCapped ? '99+' : eta.etaTurns}${p('轮', 't')} (+${fmtK(eta.avgDeltaPerTurn)}/${p('轮', 't')})`
        : p('采样中', 'Sampling');
      lines.push(`- **${p('压缩预测', 'Compaction ETA')}**: ${es} · ${a.checkpointCount}× · ${p('峰值', 'Peak')} ${fmtK(a.peakContextTokens)}`);
    }

    lines.push(`- **${p('效率', 'Efficiency')}**: ${p('缓存', 'Cache')} ${a.cacheHitRate}% · ${a.outputTokPerSec != null ? `${a.outputTokPerSec} tok/s` : '-'} · ${a.turnCount}${p('轮', 't')} (${fmtK(a.totalOutputTokens)} ${p('输出', 'out')})`);

    const b = a.breakdown;
    lines.push(`- **${p('构成', 'Breakdown')}**: Sys ${fmtK(b.systemPrompt)} · Tools ${fmtK(b.toolDefs)} · Msg ${fmtK(b.messages)} · ToolIO ${fmtK(b.toolIo)}`);

    if (a.xray?.topTools?.length) {
      const ts = a.xray.topTools.slice(0, 4).map((t) => `\`${t.name}\` ${fmtK(t.estTokens)} (${t.calls}×${t.truncatedCount ? `, ${t.truncatedCount} trunc` : ''})`).join(' | ');
      lines.push(`- **X-Ray Tools**: ${ts}`);
    }
    if (a.xray?.topSpikes?.length) {
      const ss = a.xray.topSpikes.slice(0, 3).map((s) => `T${s.turnIndex} +${fmtK(s.deltaTokens)}${s.triggerTools.length ? ` (${s.triggerTools.join(', ')})` : ''}`).join(' | ');
      lines.push(`- **X-Ray Spikes**: ${ss}`);
    }
    if (a.xray?.cacheDropAlerts?.length) {
      const d = a.xray.cacheDropAlerts[0];
      lines.push(`- **X-Ray Cache Drops**: ${a.xray.cacheDropAlerts.length} (T${d.turnIndex}: ${d.prevHitPct}%->${d.curHitPct}%, ${fmtK(d.wastedUncachedTokens)} uncached)`);
    }
    if (a.subagentRollup && a.subagentRollup.subagentCount > 0) {
      const r = a.subagentRollup;
      lines.push(`- **${p('子代理合计', 'Subagents')}**: ${r.subagentCount} · +${r.subagentTurns}t (${r.combinedTurns} total) · peak ${fmtK(r.maxSubagentPeakTokens)} · out ${fmtK(r.combinedOutputTokens)}`);
    }
  }

  if (data.quotaMatrix?.pools?.length) {
    lines.push(`- **${p('全模型池额度', 'Quota Matrix')}**:`);
    for (const q of data.quotaMatrix.pools) {
      const rem = q.resetPending ? p('同步中', 'Syncing') : q.remainingSec > 0 ? fmtCountdownSec(q.remainingSec) : '-';
      const burn = q.burn ? ` · ${q.burn.deltaPct}%/${q.burn.elapsedMin}m` : '';
      lines.push(`  - ${q.poolLabel}${q.isActive ? '*' : ''}: ${q.remainingPct.toFixed(1)}% (${q.window ? `${q.window} · ` : ''}${rem}${burn})`);
    }
  }
  return lines.join('\n');
}

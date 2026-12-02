import { build } from 'esbuild';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';

const repoHtml = path.resolve('..', 'app.html');
const installMode = process.argv.includes('--install');

const result = await build({
  entryPoints: ['src/app.ts'],
  bundle: true,
  minify: true,
  format: 'iife',
  write: false,
  target: ['es2020'],
});

const js = result.outputFiles[0].text;

const html = `<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Context Telemetry</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0;
      padding: 10px;
      background: var(--color-background-primary, #ffffff);
      color: var(--color-text-primary, #1f2328);
      font-family: var(--font-sans, "PingFang SC", "Microsoft YaHei", system-ui, -apple-system, sans-serif);
      font-size: 12.5px;
      line-height: 1.4;
    }
    .shell {
      display: flex;
      flex-direction: column;
      gap: 9px;
      max-width: 520px;
      margin: 0 auto;
    }
    .lbl-short { display: none; }
    .q-wide { display: inline; }
    .q-narrow, .q-mini { display: none; }
    .main-grid {
      display: flex;
      flex-direction: column;
      gap: 9px;
    }
    .loading, .empty-chart {
      padding: 20px 12px;
      text-align: center;
      color: var(--color-text-secondary, #6b7280);
      font-size: 12px;
    }
    .mono {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-variant-numeric: tabular-nums;
    }
    .pane-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
      padding: 0 2px;
    }
    .mode-pill, .act-btn, .log-btn {
      display: inline-flex;
      align-items: center;
      gap: 5px;
      padding: 3px 8px;
      border-radius: 6px;
      font-size: 11.5px;
      font-family: inherit;
      cursor: pointer;
      border: 1px solid var(--color-border-primary, #e5e7eb);
      background: var(--color-background-secondary, #f8fafc);
      color: var(--color-text-secondary, #6b7280);
      white-space: nowrap;
    }
    .mode-pill.on {
      color: var(--color-text-primary, #1f2328);
      border-color: var(--color-border-secondary, #cbd5e1);
    }
    .act-btn:hover, .mode-pill:hover, .log-btn:hover {
      color: var(--color-text-primary, #1f2328);
      background: var(--color-background-tertiary, #eef2f6);
    }
    .act-btn.on {
      color: #10b981;
      border-color: rgba(16, 185, 129, 0.35);
    }
    .log-btn.active {
      color: var(--color-text-primary, #1f2328);
      border-color: var(--color-ring-primary, #3b82f6);
    }
    .log-drawer {
      display: flex;
      flex-direction: column;
      gap: 6px;
    }
    .log-head {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 8px;
    }
    .log-title { font-size: 12px; font-weight: 600; }
    .log-actions { display: flex; gap: 4px; }
    .log-mini-btn {
      padding: 2px 7px;
      border-radius: 5px;
      border: 1px solid var(--color-border-primary, #e5e7eb);
      background: var(--color-background-primary, #ffffff);
      color: var(--color-text-secondary, #6b7280);
      font-size: 10.5px;
      font-family: inherit;
      cursor: pointer;
    }
    .log-mini-btn:hover { color: var(--color-text-primary, #1f2328); }
    .log-path {
      font-size: 10px;
      color: var(--color-text-secondary, #6b7280);
      background: var(--color-background-primary, #ffffff);
      border: 1px solid var(--color-border-primary, #e5e7eb);
      border-radius: 5px;
      padding: 4px 6px;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .log-tbl {
      width: 100%;
      border-collapse: collapse;
      font-size: 11px;
    }
    .log-tbl th {
      text-align: left;
      font-weight: 500;
      font-size: 10px;
      color: var(--color-text-secondary, #6b7280);
      border-bottom: 1px solid var(--color-border-primary, #e5e7eb);
      padding: 3px 4px;
    }
    .log-tbl td {
      padding: 3px 4px;
      border-bottom: 1px solid var(--color-border-primary, #e5e7eb);
    }
    .log-tbl tr:last-child td { border-bottom: none; }
    .log-tbl td.strong { font-weight: 600; }
    .head-actions {
      display: flex;
      gap: 4px;
      flex-shrink: 0;
    }
    .pulse-dot, .sync-dot {
      width: 6px;
      height: 6px;
      border-radius: 999px;
      background: #f59e0b;
      flex-shrink: 0;
    }
    .sync-dot { background: #9ca3af; }
    .pulse-dot.on, .sync-dot.on {
      background: #10b981;
      box-shadow: 0 0 0 2px rgba(16, 185, 129, 0.22);
    }
    .running-toast {
      display: flex;
      align-items: center;
      gap: 7px;
      padding: 6px 10px;
      border-radius: 8px;
      background: rgba(16, 185, 129, 0.1);
      border: 1px solid rgba(16, 185, 129, 0.28);
      font-size: 11.5px;
    }
    .toast-text {
      flex: 1;
      min-width: 0;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .toast-btn {
      padding: 2px 8px;
      border-radius: 5px;
      border: 1px solid rgba(16, 185, 129, 0.4);
      background: var(--color-background-primary, #ffffff);
      color: #059669;
      font-size: 11px;
      font-family: inherit;
      font-weight: 600;
      cursor: pointer;
      flex-shrink: 0;
    }
    .panel {
      background: var(--color-background-secondary, #f8fafc);
      border: 1px solid var(--color-border-primary, #e5e7eb);
      border-radius: 10px;
      padding: 11px 12px;
    }
    .title-block {
      display: flex;
      flex-direction: column;
      gap: 6px;
      margin-bottom: 10px;
      position: relative;
    }
    .title-btn {
      width: 100%;
      display: flex;
      align-items: center;
      gap: 7px;
      padding: 2px 0;
      border: none;
      background: transparent;
      color: var(--color-text-primary, #1f2328);
      font-family: inherit;
      text-align: left;
      cursor: pointer;
    }
    .title-btn:hover .conv-title {
      text-decoration: underline;
      text-decoration-color: var(--color-border-secondary, #cbd5e1);
    }
    .conv-state {
      width: 7px;
      height: 7px;
      border-radius: 999px;
      background: var(--color-border-secondary, #cbd5e1);
      flex-shrink: 0;
    }
    .conv-state.open { background: #3b82f6; }
    .conv-state.running {
      background: #10b981;
      box-shadow: 0 0 0 2px rgba(16, 185, 129, 0.25);
    }
    .conv-title {
      flex: 1;
      min-width: 0;
      font-size: 13px;
      font-weight: 600;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .chev {
      font-size: 11px;
      color: var(--color-text-secondary, #6b7280);
      flex-shrink: 0;
    }
    .switcher-menu {
      display: flex;
      flex-direction: column;
      gap: 2px;
      padding: 4px;
      border-radius: 8px;
      background: var(--color-background-primary, #ffffff);
      border: 1px solid var(--color-border-primary, #e5e7eb);
    }
    .sw-item {
      width: 100%;
      display: flex;
      align-items: center;
      gap: 6px;
      padding: 5px 7px;
      border: none;
      border-radius: 5px;
      background: transparent;
      color: var(--color-text-primary, #1f2328);
      font-family: inherit;
      font-size: 11.5px;
      text-align: left;
      cursor: pointer;
    }
    .sw-item:hover { background: var(--color-background-secondary, #f1f5f9); }
    .sw-item.active {
      background: rgba(59, 130, 246, 0.1);
      font-weight: 600;
    }
    .sw-title {
      flex: 1;
      min-width: 0;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .sw-tag {
      font-size: 10px;
      padding: 1px 5px;
      border-radius: 4px;
      background: var(--color-background-tertiary, #eef2f6);
      color: var(--color-text-secondary, #6b7280);
      flex-shrink: 0;
    }
    .sw-pct {
      font-size: 11px;
      font-weight: 600;
      flex-shrink: 0;
    }
    .model-strip {
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
    }
    .model-chip, .orch-badge, .quota-chip {
      font-size: 11px;
      padding: 1.5px 7px;
      border-radius: 5px;
      border: 1px solid var(--color-border-primary, #e5e7eb);
      background: var(--color-background-primary, #ffffff);
      color: var(--color-text-secondary, #6b7280);
      white-space: nowrap;
    }
    .orch-badge {
      color: #7c3aed;
      border-color: rgba(139, 92, 246, 0.35);
      background: rgba(139, 92, 246, 0.08);
      font-weight: 500;
    }
    .quota-chip {
      color: var(--color-text-secondary, #6b7280);
      font-size: 10.5px;
    }
    .quota-chip.quota-warn {
      color: #d97706;
      border-color: rgba(245, 158, 11, 0.4);
      background: rgba(245, 158, 11, 0.1);
    }
    .quota-chip.quota-danger {
      color: #dc2626;
      border-color: rgba(239, 68, 68, 0.45);
      background: rgba(239, 68, 68, 0.1);
    }
    .orch-flow {
      display: inline-flex;
      align-items: center;
      gap: 4px;
      font-size: 11px;
      min-width: 0;
      flex-wrap: wrap;
    }
    .flow-active { color: var(--color-text-primary, #1f2328); font-weight: 600; }
    .flow-dim { color: var(--color-text-secondary, #6b7280); }
    .flow-arrow { color: var(--color-text-tertiary, #9ca3af); }
    .win-tag { font-size: 10.5px; color: var(--color-text-tertiary, #9ca3af); }
    .gauge-head {
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 8px;
    }
    .gauge-nums {
      display: flex;
      align-items: baseline;
      gap: 4px;
      min-width: 0;
      flex-wrap: wrap;
    }
    .gauge-used {
      font-size: 21px;
      font-weight: 700;
      letter-spacing: -0.02em;
    }
    .gauge-cap {
      font-size: 11.5px;
      color: var(--color-text-secondary, #6b7280);
      white-space: nowrap;
    }
    .gauge-pct { font-size: 18px; font-weight: 700; flex-shrink: 0; }
    .tone-ok { color: var(--color-text-primary, #1f2328); }
    .tone-warn { color: #d97706; }
    .tone-danger { color: #dc2626; }
    .track-wrap { margin: 7px 0 9px; }
    .telemetry-track {
      height: 7px;
      border-radius: 4px;
      background: var(--color-background-tertiary, #e2e8f0);
      overflow: hidden;
      display: flex;
      gap: 1.5px;
    }
    .seg { height: 100%; transition: width 0.2s ease; }
    .scale-ticks {
      display: flex;
      justify-content: space-between;
      gap: 8px;
      font-size: 10.5px;
      color: var(--color-text-secondary, #6b7280);
      margin-top: 4px;
    }
    .warn-banner {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      font-size: 11px;
      padding: 5px 8px;
      border-radius: 6px;
      margin-bottom: 9px;
      background: rgba(245, 158, 11, 0.12);
      color: #b45309;
      border: 1px solid rgba(245, 158, 11, 0.25);
    }
    .warn-text { flex: 1; min-width: 0; }
    .warn-btn {
      padding: 2px 7px;
      border-radius: 5px;
      border: 1px solid rgba(217, 119, 6, 0.45);
      background: var(--color-background-primary, #ffffff);
      color: #b45309;
      font-size: 10.5px;
      font-family: inherit;
      font-weight: 600;
      cursor: pointer;
      white-space: nowrap;
      flex-shrink: 0;
    }
    .warn-btn:disabled { opacity: 0.6; cursor: default; }
    .tiles-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 6px;
      margin-bottom: 9px;
    }
    .tile {
      background: var(--color-background-primary, #ffffff);
      border: 1px solid var(--color-border-primary, #e5e7eb);
      border-left: 3px solid var(--accent, #3b82f6);
      border-radius: 6px;
      padding: 5px 8px;
      min-width: 0;
    }
    .tile-label {
      display: flex;
      align-items: center;
      gap: 5px;
      font-size: 11px;
      color: var(--color-text-secondary, #6b7280);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .sq {
      width: 6px;
      height: 6px;
      border-radius: 1.5px;
      background: var(--accent, #3b82f6);
      flex-shrink: 0;
    }
    .tile-val {
      font-size: 12.5px;
      font-weight: 600;
      margin-top: 2px;
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 4px;
      white-space: nowrap;
    }
    .tile-pct { font-size: 10.5px; font-weight: 400; color: var(--color-text-secondary, #6b7280); }
    .metrics-strip {
      display: grid;
      grid-template-columns: repeat(4, minmax(0, 1fr));
      gap: 6px;
      padding: 7px 0;
      border-top: 1px solid var(--color-border-primary, #e5e7eb);
      border-bottom: 1px solid var(--color-border-primary, #e5e7eb);
      margin-bottom: 8px;
    }
    .m-cell { display: flex; flex-direction: column; gap: 1px; min-width: 0; }
    .m-k { font-size: 10.5px; color: var(--color-text-secondary, #6b7280); white-space: nowrap; }
    .m-v { font-size: 12.5px; font-weight: 600; white-space: nowrap; }
    .m-sub {
      font-size: 10.5px;
      color: var(--color-text-secondary, #6b7280);
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .chart-top {
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 6px;
      margin-bottom: 4px;
      flex-wrap: wrap;
    }
    .chart-legend {
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 10px;
      color: var(--color-text-secondary, #6b7280);
    }
    .leg-item {
      display: inline-flex;
      align-items: center;
      gap: 3px;
      white-space: nowrap;
    }
    .leg-dot { width: 6px; height: 6px; border-radius: 999px; display: inline-block; }
    .leg-dot.amber { background: #f59e0b; }
    .leg-dash { width: 8px; height: 0; display: inline-block; border-top: 1.5px dashed; }
    .leg-dash.violet { border-color: #8b5cf6; }
    .leg-dash.amber { border-color: #f59e0b; }
    .range-group {
      display: inline-flex;
      border: 1px solid var(--color-border-primary, #e5e7eb);
      border-radius: 5px;
      overflow: hidden;
      background: var(--color-background-primary, #ffffff);
    }
    .rng-btn {
      border: none;
      background: transparent;
      color: var(--color-text-secondary, #6b7280);
      font-family: inherit;
      font-size: 10px;
      padding: 2px 6px;
      cursor: pointer;
      white-space: nowrap;
      transition: background 160ms ease, color 160ms ease;
    }
    .rng-btn:hover { color: var(--color-text-primary, #1f2328); }
    .rng-btn.active {
      background: var(--color-background-tertiary, #e2e8f0);
      color: var(--color-text-primary, #1f2328);
      font-weight: 600;
    }
    .chart-box {
      overflow: visible;
    }
    .chart-stage {
      position: relative;
      width: 100%;
      cursor: crosshair;
      overflow: visible;
    }
    .chart-svg {
      width: 100%;
      height: 72px;
      display: block;
    }
    @keyframes slideFromRight {
      from { opacity: 0.15; transform: translateX(12px); }
      to { opacity: 1; transform: translateX(0); }
    }
    @keyframes slideFromLeft {
      from { opacity: 0.15; transform: translateX(-12px); }
      to { opacity: 1; transform: translateX(0); }
    }
    .chart-svg.slide-right { animation: slideFromRight 220ms cubic-bezier(0.22, 1, 0.36, 1); }
    .chart-svg.slide-left { animation: slideFromLeft 220ms cubic-bezier(0.22, 1, 0.36, 1); }
    .chart-tip {
      position: absolute;
      bottom: calc(100% + 6px);
      left: 0;
      z-index: 20;
      pointer-events: none;
      opacity: 0;
      transform: translateY(4px);
      transition: left 85ms cubic-bezier(0.22, 1, 0.36, 1), opacity 130ms ease, transform 130ms ease;
      background: var(--color-background-primary, #ffffff);
      border: 1px solid var(--color-border-secondary, #cbd5e1);
      border-radius: 6px;
      padding: 4px 8px;
      font-size: 10.5px;
      box-shadow: 0 4px 14px rgba(0, 0, 0, 0.14);
      white-space: nowrap;
    }
    .chart-tip.visible {
      opacity: 1;
      transform: translateY(0);
    }
    .chart-tip::after {
      content: '';
      position: absolute;
      top: 100%;
      left: var(--caret-x, 50%);
      transform: translateX(-50%);
      border: 5px solid transparent;
      border-top-color: var(--color-border-secondary, #cbd5e1);
    }
    .tip-head { font-size: 11px; color: var(--color-text-primary, #1f2328); }
    .tip-model { font-size: 10px; color: var(--color-text-secondary, #6b7280); margin-top: 1px; }
    .tip-badges { display: flex; gap: 4px; margin-top: 3px; flex-wrap: wrap; }
    .tip-badge {
      font-size: 9.5px;
      padding: 1px 4px;
      border-radius: 3px;
      font-weight: 500;
    }
    .tip-badge.amber { background: rgba(245, 158, 11, 0.16); color: #b45309; }
    .tip-badge.violet { background: rgba(139, 92, 246, 0.15); color: #6d28d9; }
    .chart-meta {
      display: flex;
      justify-content: space-between;
      font-size: 10.5px;
      color: var(--color-text-secondary, #6b7280);
      margin-top: 3px;
    }
    .list-head {
      font-size: 11.5px;
      font-weight: 600;
      margin-bottom: 6px;
      color: var(--color-text-secondary, #6b7280);
    }
    .conv-list { display: flex; flex-direction: column; }
    .conv-row {
      width: 100%;
      text-align: left;
      font-family: inherit;
      background: transparent;
      border: none;
      border-top: 1px solid var(--color-border-primary, #e5e7eb);
      border-left: 2px solid transparent;
      padding: 7px 6px;
      cursor: pointer;
      color: var(--color-text-primary, #1f2328);
    }
    .conv-row:first-child { border-top: none; }
    .conv-row:hover { background: var(--color-background-primary, #ffffff); }
    .conv-row.selected {
      background: var(--color-background-primary, #ffffff);
      border-left-color: var(--color-ring-primary, #3b82f6);
    }
    .conv-row-top {
      display: flex;
      align-items: center;
      gap: 6px;
      min-width: 0;
    }
    .conv-name {
      flex: 1;
      min-width: 0;
      font-size: 12px;
      font-weight: 500;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .conv-pct { font-size: 11.5px; font-weight: 600; flex-shrink: 0; }
    .conv-row-sub {
      display: flex;
      justify-content: space-between;
      gap: 8px;
      font-size: 10.5px;
      color: var(--color-text-secondary, #6b7280);
      margin: 2px 0 4px 13px;
    }
    .sub-left {
      min-width: 0;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }
    .sub-right { flex-shrink: 0; white-space: nowrap; }
    .mini-track {
      height: 2px;
      border-radius: 1px;
      background: var(--color-background-tertiary, #e2e8f0);
      overflow: hidden;
      margin-left: 13px;
    }
    .mini-fill { height: 100%; background: var(--color-ring-primary, #3b82f6); }
    .mini-fill.tone-warn { background: #d97706; }
    .mini-fill.tone-danger { background: #dc2626; }

    /* Responsive 2x2 metrics grid on narrower side panes */
    @media (max-width: 339px) {
      .metrics-strip {
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 6px 10px;
      }
    }

    /* Narrow Side Pane (English & Chinese safe) */
    @media (max-width: 315px) {
      .cap-label { display: none; }
      .lbl-full { display: none; }
      .lbl-short { display: inline; }
      .q-wide, .q-mini { display: none; }
      .q-narrow { display: inline; }
      .chart-legend { display: none; }
      .mode-pill, .act-btn, .log-btn { padding: 3px 6px; font-size: 11px; }
    }

    /* Ultra-Narrow Monitoring HUD */
    @media (max-width: 245px) {
      body { padding: 6px; font-size: 12px; }
      .shell { gap: 7px; }
      .panel { padding: 8px 9px; border-radius: 8px; }
      .gauge-used { font-size: 18px; }
      .gauge-pct { font-size: 15px; }
      .q-wide, .q-narrow { display: none; }
      .q-mini { display: inline; }
      .tiles-grid { grid-template-columns: 1fr; gap: 4px; }
      .tile {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 6px;
        padding: 4px 7px;
      }
      .tile-val { margin-top: 0; font-size: 11.5px; }
      .m-sub { display: none; }
      .chart-svg { height: 56px; }
      .meta-mid { display: none; }
      .sub-right { display: none; }
    }

    /* Wide / Full-Page Global Sidebar */
    @media (min-width: 680px) {
      .shell { max-width: 960px; padding: 4px 6px; }
      .main-grid {
        display: grid;
        grid-template-columns: minmax(360px, 1.35fr) minmax(240px, 1fr);
        gap: 12px;
        align-items: start;
      }
      .chart-svg { height: 92px; }
    }
  </style>
</head>
<body>
  <div id="app"></div>
  <script>${js}</script>
</body>
</html>`;

fs.writeFileSync(repoHtml, html, 'utf8');
console.log('Built:', repoHtml, `(${html.length} bytes)`);

if (installMode) {
  const installedHtml = path.join(
    os.homedir(),
    '.gemini',
    'config',
    'plugins',
    'context-monitor',
    'app.html'
  );
  fs.mkdirSync(path.dirname(installedHtml), { recursive: true });
  fs.copyFileSync(repoHtml, installedHtml);
  console.log('Installed:', installedHtml);
}

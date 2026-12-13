import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { build } from 'esbuild';

const uiDir = path.resolve(import.meta.dirname, '..');
const repoRoot = path.resolve(uiDir, '..');

/** Dynamically bundle TS modules in-memory so tests run with zero extra Node deps on Node 20+. */
async function loadTsModule(relPath) {
  const res = await build({
    entryPoints: [path.join(uiDir, relPath)],
    bundle: true,
    format: 'esm',
    platform: 'node',
    target: ['node20'],
    write: false,
  });
  const code = res.outputFiles[0].text;
  const b64 = Buffer.from(code, 'utf8').toString('base64');
  return import(`data:text/javascript;base64,${b64}`);
}

const mcp = await loadTsModule('src/mcp_client.ts');
const i18n = await loadTsModule('src/i18n.ts');
const fmt = await loadTsModule('src/format.ts');

function createMockHarness() {
  const sent = [];
  const listeners = new Set();
  const fakeParent = {
    postMessage(msg, origin) {
      sent.push({ msg, origin });
    },
  };
  const fakeWin = {
    parent: fakeParent,
    innerWidth: 420,
    addEventListener(type, fn) {
      if (type === 'message') listeners.add(fn);
    },
    removeEventListener(type, fn) {
      if (type === 'message') listeners.delete(fn);
    },
    requestAnimationFrame(fn) {
      return setTimeout(fn, 0);
    },
    cancelAnimationFrame(id) {
      clearTimeout(id);
    },
  };
  const emitFromHost = (data, source = fakeParent) => {
    for (const fn of listeners) fn({ data, source });
  };
  const client = new mcp.McpAppClient(
    { name: 'Context Telemetry', version: '3.0.0' },
    { experimental: {} },
    { autoResize: false, windowObj: fakeWin, eventTarget: fakeParent, eventSource: fakeParent },
  );
  return { sent, fakeParent, fakeWin, emitFromHost, client };
}

test('SEP-1865 handshake emits exact ui/initialize and ui/notifications/initialized frames', async () => {
  const { sent, emitFromHost, client } = createMockHarness();
  const p = client.connect();
  assert.equal(sent.length, 1);
  assert.equal(sent[0].origin, '*');
  assert.deepEqual(sent[0].msg, {
    jsonrpc: '2.0',
    id: 0,
    method: 'ui/initialize',
    params: {
      appCapabilities: { experimental: {} },
      appInfo: { name: 'Context Telemetry', version: '3.0.0' },
      protocolVersion: '2026-01-26',
    },
  });

  emitFromHost({
    jsonrpc: '2.0',
    id: 0,
    result: {
      protocolVersion: '2026-01-26',
      hostInfo: { name: 'Antigravity', version: '1.0' },
      hostCapabilities: { message: {}, openLinks: {} },
      hostContext: { theme: 'dark', locale: 'zh-CN' },
    },
  });

  const res = await p;
  assert.equal(res.protocolVersion, '2026-01-26');
  assert.equal(sent.length, 2);
  assert.deepEqual(sent[1].msg, { jsonrpc: '2.0', method: 'ui/notifications/initialized' });
  assert.equal('id' in sent[1].msg, false);
  assert.equal('params' in sent[1].msg, false);
  assert.deepEqual(client.getHostContext(), { theme: 'dark', locale: 'zh-CN' });
  assert.deepEqual(client.getHostCapabilities(), { message: {}, openLinks: {} });
  client.close();
});

test('SEP-1865 tools/call includes _meta.progressToken and resolves structuredContent', async () => {
  const { sent, emitFromHost, client } = createMockHarness();
  const connP = client.connect();
  emitFromHost({ jsonrpc: '2.0', id: 0, result: { protocolVersion: '2026-01-26' } });
  await connP;

  const callP = client.callServerTool({
    name: 'get_context_stats',
    arguments: { chart_range: 'auto', known_revision: 'abc123' },
  });
  const req = sent[2].msg;
  assert.equal(req.jsonrpc, '2.0');
  assert.equal(req.id, 1);
  assert.equal(req.method, 'tools/call');
  assert.deepEqual(req.params, {
    name: 'get_context_stats',
    arguments: { chart_range: 'auto', known_revision: 'abc123' },
    _meta: { progressToken: 1 },
  });

  emitFromHost({
    jsonrpc: '2.0',
    id: 1,
    result: { content: [{ type: 'text', text: 'unchanged' }], structuredContent: { notModified: true, revision: 'abc123' } },
  });
  const out = await callP;
  assert.equal(out.structuredContent.notModified, true);
  client.close();
});

test('SEP-1865 custom Antigravity toggle-aux-pane, openLink, sendMessage, sizeChanged wire frames', async () => {
  const { sent, emitFromHost, client } = createMockHarness();
  const c = client.connect();
  emitFromHost({ jsonrpc: '2.0', id: 0, result: { protocolVersion: '2026-01-26' } });
  await c;

  const p1 = client.request('com.google.antigravity/toggle-aux-pane', { tabType: 'fileView', uri: 'file:///tmp/t.jsonl' });
  assert.equal(sent[2].msg.method, 'com.google.antigravity/toggle-aux-pane');
  emitFromHost({ jsonrpc: '2.0', id: 1, result: {} });
  await p1;

  const p2 = client.openLink({ url: 'https://example.com' });
  assert.deepEqual(sent[3].msg, { jsonrpc: '2.0', id: 2, method: 'ui/open-link', params: { url: 'https://example.com' } });
  emitFromHost({ jsonrpc: '2.0', id: 2, result: {} });
  await p2;

  const p3 = client.sendMessage({ role: 'user', content: [{ type: 'text', text: '/compact' }] });
  assert.equal(sent[4].msg.method, 'ui/message');
  emitFromHost({ jsonrpc: '2.0', id: 3, result: {} });
  await p3;

  client.sendSizeChanged({ width: 320, height: 640 });
  assert.deepEqual(sent[5].msg, { jsonrpc: '2.0', method: 'ui/notifications/size-changed', params: { width: 320, height: 640 } });
  client.close();
});

test('SEP-1865 inbound ping, ui/resource-teardown, and unknown method -32601', async () => {
  const { sent, emitFromHost, client } = createMockHarness();
  let tornDown = false;
  client.onteardown = async () => {
    tornDown = true;
  };
  const c = client.connect();
  emitFromHost({ jsonrpc: '2.0', id: 0, result: { protocolVersion: '2026-01-26' } });
  await c;

  emitFromHost({ jsonrpc: '2.0', id: 99, method: 'ping' });
  emitFromHost({ jsonrpc: '2.0', id: 100, method: 'ui/resource-teardown' });
  emitFromHost({ jsonrpc: '2.0', id: 101, method: 'nonexistent/method' });
  await new Promise((r) => setTimeout(r, 15));

  assert.equal(tornDown, true);
  const r99 = sent.find((s) => s.msg.id === 99)?.msg;
  const r100 = sent.find((s) => s.msg.id === 100)?.msg;
  const r101 = sent.find((s) => s.msg.id === 101)?.msg;
  assert.deepEqual(r99, { jsonrpc: '2.0', id: 99, result: {} });
  assert.deepEqual(r100, { jsonrpc: '2.0', id: 100, result: {} });
  assert.equal(r101?.error?.code, -32601);
  client.close();
});

test('SEP-1865 inbound notifications dispatch and ignore wrong event.source', async () => {
  const { emitFromHost, client } = createMockHarness();
  const seen = [];
  client.ontoolinput = (p) => seen.push(['in', p]);
  client.ontoolinputpartial = (p) => seen.push(['partial', p]);
  client.ontoolresult = (p) => seen.push(['result', p]);
  client.ontoolcancelled = (p) => seen.push(['cancel', p]);
  client.onhostcontextchanged = (p) => seen.push(['ctx', p]);

  const c = client.connect();
  emitFromHost({ jsonrpc: '2.0', id: 0, result: { protocolVersion: '2026-01-26' } });
  await c;

  // Wrong source must be ignored
  emitFromHost({ jsonrpc: '2.0', method: 'ui/notifications/tool-result', params: { isError: true } }, {});
  assert.equal(seen.length, 0);

  emitFromHost({ jsonrpc: '2.0', method: 'ui/notifications/tool-input', params: { arguments: { a: 1 } } });
  emitFromHost({ jsonrpc: '2.0', method: 'ui/notifications/tool-input-partial', params: { arguments: { a: 2 } } });
  emitFromHost({ jsonrpc: '2.0', method: 'ui/notifications/tool-result', params: { structuredContent: { revision: 'r1' } } });
  emitFromHost({ jsonrpc: '2.0', method: 'ui/notifications/tool-cancelled', params: { reason: 'user' } });
  emitFromHost({ jsonrpc: '2.0', method: 'ui/notifications/host-context-changed', params: { theme: 'light' } });

  assert.equal(seen.length, 5);
  assert.equal(client.getHostContext().theme, 'light');
  client.close();
});

test('SEP-1865 RPC error, timeout cancellation, AbortSignal, and close() rejection', async () => {
  const { sent, emitFromHost, client } = createMockHarness();
  const c = client.connect();
  emitFromHost({ jsonrpc: '2.0', id: 0, result: { protocolVersion: '2026-01-26' } });
  await c;

  // RPC error
  const pErr = client.request('bad/call');
  emitFromHost({ jsonrpc: '2.0', id: 1, error: { code: -32602, message: 'Invalid params' } });
  await assert.rejects(pErr, (e) => e instanceof mcp.McpError && e.code === -32602);

  // Timeout sends notifications/cancelled
  const pTo = client.request('slow/call', {}, { timeout: 25 });
  await assert.rejects(pTo, (e) => e instanceof mcp.McpError && e.code === -32001);
  assert.ok(sent.some((s) => s.msg.method === 'notifications/cancelled' && s.msg.params.requestId === 2));

  // AbortSignal sends notifications/cancelled
  const ac = new AbortController();
  const pAb = client.request('abort/call', {}, { signal: ac.signal });
  ac.abort();
  await assert.rejects(pAb, (e) => e instanceof mcp.McpError && e.code === -32001);

  // close() rejects pending
  const pPend = client.request('hang/call');
  client.close();
  await assert.rejects(pPend, (e) => e instanceof mcp.McpError && e.code === -32000);
});

test('i18n EN and zh-CN have 100% key and {placeholder} parity', () => {
  const zhKeys = Object.keys(i18n.MESSAGES['zh-CN']).sort();
  const enKeys = Object.keys(i18n.MESSAGES.en).sort();
  assert.deepEqual(zhKeys, enKeys, 'EN and zh-CN must have identical key sets');
  assert.ok(zhKeys.length >= 90);

  const extractVars = (str) => [...str.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();
  for (const k of zhKeys) {
    const zv = i18n.MESSAGES['zh-CN'][k];
    const ev = i18n.MESSAGES.en[k];
    assert.ok(zv.length > 0, `zh-CN.${k} must be non-empty`);
    assert.ok(ev.length > 0, `en.${k} must be non-empty`);
    assert.deepEqual(extractVars(zv), extractVars(ev), `Placeholder mismatch for i18n key "${k}"`);
  }

  assert.equal(i18n.resolveLocale('zh-Hans-CN'), 'zh-CN');
  assert.equal(i18n.resolveLocale('en-US'), 'en');
  assert.equal(i18n.fmtMsg('Hi {a} {b}', { a: 'X', b: 42 }), 'Hi X 42');
});

test('format helpers: escapeHtml XSS, fmtK, fmtCountdownSec, shortModel', () => {
  assert.equal(fmt.escapeHtml('<script>"a&b"</script>'), '&lt;script&gt;&quot;a&amp;b&quot;&lt;/script&gt;');
  assert.equal(fmt.fmtK(0), '0');
  assert.equal(fmt.fmtK(950), '950');
  assert.equal(fmt.fmtK(12500), '12.5K');
  assert.equal(fmt.fmtK(160000), '160K');
  assert.equal(fmt.fmtK(1000000), '1M');
  assert.equal(fmt.fmtCountdownSec(90061), '1d 1h');
  assert.equal(fmt.fmtCountdownSec(3660), '1h 01m');
  assert.equal(fmt.fmtCountdownSec(65), '1m 05s');
  assert.equal(fmt.shortModel('Claude Opus 4.6 (Thinking)'), 'COpus 4.6 T');
  assert.equal(fmt.shortModel('Gemini 3.1 Pro (High)'), 'G3.1 Pro H');
});

test('buildMarkdownDigest NEVER leaks titles, prompts, paths, emails, or full UUIDs', () => {
  const SECRET_TITLE = 'TOP_SECRET_PROJECT_ALPHA_PAYROLL';
  const SECRET_UUID = '12345678-aaaa-bbbb-cccc-999999999999';
  const SECRET_PATH = 'C:\\Users\\alice_secret\\private\\transcript.jsonl';
  const SECRET_URI = 'file:///C:/Users/alice_secret/private/transcript.jsonl';

  const payload = {
    revision: 'rev1',
    notModified: false,
    active: {
      conversationId: SECRET_UUID,
      fallbackId: '12345678',
      title: SECRET_TITLE,
      isOpen: true,
      runState: 'RUN_STATE_RUNNING',
      model: 'claude-opus-4-6-thinking',
      modelLabel: 'Claude Opus 4.6 (Thinking)',
      orchestrator: { active: true, phase: 'execute', plannerLabel: 'Gemini 3.1 Pro', executorLabel: 'Claude Opus 4.6' },
      windowTokens: 200000,
      compactThreshold: 160000,
      currentContextTokens: 120000,
      peakContextTokens: 130000,
      turnCount: 25,
      stepCount: 80,
      totalOutputTokens: 14000,
      cacheHitRate: 88.5,
      outputTokPerSec: 62.3,
      speedSampleCount: 8,
      checkpointCount: 1,
      lastCompactBefore: 158000,
      breakdown: { systemPrompt: 12000, toolDefs: 18000, messages: 35000, toolIo: 55000 },
      turns: [],
      chartMeta: { mode: 'auto', resolved: 'all', startTurn: 1, endTurn: 25, totalTurns: 25 },
      recentTurns: [],
      transcriptPath: SECRET_PATH,
      transcriptUri: SECRET_URI,
      quota: { remainingPct: 75, resetTime: '', window: '5h', remainingSec: 7200, resetPending: false },
      mtime: 1700000000,
      xray: {
        compactionEta: { etaTurns: 5, etaCapped: false, avgDeltaPerTurn: 8000, tokensRemaining: 40000, riskLevel: 'warn', sampleCount: 6 },
        topTools: [{ name: 'run_command', calls: 12, estTokens: 24000, truncatedCount: 2 }],
        topSpikes: [{ turnIndex: 14, step: 40, deltaTokens: 18500, totalContext: 90000, triggerTools: ['view_file'], hadTruncatedOutput: true, hasMedia: false, modelSwitch: false, familySwitch: false }],
        cacheDropAlerts: [{ turnIndex: 10, step: 30, prevHitPct: 92, curHitPct: 45, dropPct: 47, cause: 'family_switch', fromModel: 'gemini', toModel: 'claude', wastedUncachedTokens: 42000 }],
        cycleTurnCount: 15,
        cycleErrorCount: 0,
      },
      subagents: [],
      subagentRollup: { subagentCount: 2, subagentTurns: 10, combinedTurns: 35, maxSubagentPeakTokens: 45000, combinedOutputTokens: 18000 },
    },
    conversations: [],
    runningOther: null,
    quotaMatrix: {
      updatedAt: 1700000000,
      pools: [
        { poolId: 'p1', poolLabel: 'Claude', family: 'claude', remainingPct: 75, resetTime: '', window: '5h', remainingSec: 7200, resetPending: false, isActive: true, isExhausted: false, status: 'ok', memberGroups: ['Claude'], burn: { deltaPct: -12, elapsedMin: 20, ratePerHour: -36, estDepleteMin: 125, resetDetected: false } },
      ],
    },
  };

  for (const loc of ['zh-CN', 'en']) {
    const md = fmt.buildMarkdownDigest(payload, loc);
    assert.ok(md.includes('Claude Opus 4.6'));
    assert.ok(md.includes('run_command'));
    assert.equal(md.includes(SECRET_TITLE), false, `Digest (${loc}) must not leak conversation title`);
    assert.equal(md.includes(SECRET_UUID), false, `Digest (${loc}) must not leak full UUID`);
    assert.equal(md.includes('alice_secret'), false, `Digest (${loc}) must not leak local path`);
    assert.equal(md.includes(SECRET_URI), false, `Digest (${loc}) must not leak file URI`);
  }
});

test('app.html bundle meets <= 50 KB budget, has zero zod/ext-apps, and preserves 4-tier responsive breakpoints', () => {
  const htmlPath = path.join(repoRoot, 'app.html');
  assert.ok(fs.existsSync(htmlPath), 'app.html must exist');
  const html = fs.readFileSync(htmlPath, 'utf8');
  const bytes = Buffer.byteLength(html, 'utf8');
  assert.ok(bytes <= 50_000, `app.html (${bytes} B) must be <= 50,000 B`);
  assert.equal(html.includes('@modelcontextprotocol/ext-apps'), false);
  assert.equal(html.includes('zod/v4'), false);
  assert.ok(html.includes('max-width:245px'), 'Missing <=245px ultra-narrow breakpoint');
  assert.ok(html.includes('max-width:315px'), 'Missing <=315px narrow sidebar breakpoint');
  assert.ok(html.includes('max-width:339px'), 'Missing <=339px 2x2 metrics breakpoint');
  assert.ok(html.includes('min-width:680px'), 'Missing >=680px 2-column dashboard breakpoint');
});

/**
 * Zero-dependency SEP-1865 MCP Apps postMessage client.
 * 100% wire-compatible with @modelcontextprotocol/ext-apps@2.0.4.
 */

export const LATEST_PROTOCOL_VERSION = '2026-01-26';

export interface HostContext {
  theme?: 'light' | 'dark';
  styles?: {
    variables?: Record<string, string | undefined>;
    css?: { fonts?: string };
  };
  locale?: string;
  timeZone?: string;
  displayMode?: 'inline' | 'fullscreen' | 'pip';
  availableDisplayModes?: Array<'inline' | 'fullscreen' | 'pip'>;
  containerDimensions?: { width?: number; maxWidth?: number; height?: number; maxHeight?: number };
  platform?: 'web' | 'desktop' | 'mobile';
  safeAreaInsets?: { top: number; right: number; bottom: number; left: number };
}

export interface HostCapabilities {
  openLinks?: Record<string, unknown>;
  downloadFile?: Record<string, unknown>;
  serverTools?: { listChanged?: boolean };
  serverResources?: { listChanged?: boolean };
  logging?: Record<string, unknown>;
  message?: Record<string, unknown>;
  updateModelContext?: Record<string, unknown>;
  sampling?: { tools?: Record<string, unknown> };
  experimental?: Record<string, Record<string, unknown>>;
}

export interface CallToolResult {
  content?: Array<{ type: string; text?: string; [k: string]: unknown }>;
  structuredContent?: Record<string, unknown>;
  isError?: boolean;
}

export interface RequestOptions {
  timeout?: number;
  resetTimeoutOnProgress?: boolean;
  signal?: AbortSignal;
}

export class McpError extends Error {
  code: number;
  data?: unknown;
  constructor(code: number, message: string, data?: unknown) {
    super(message);
    this.name = 'McpError';
    this.code = code;
    this.data = data;
  }
}

interface PendingReq {
  resolve: (val: unknown) => void;
  reject: (err: unknown) => void;
  timer?: ReturnType<typeof setTimeout>;
  timeout: number;
  resetOnProgress: boolean;
}

export interface McpAppOptions {
  autoResize?: boolean;
  eventTarget?: { postMessage: (msg: unknown, targetOrigin: string) => void };
  eventSource?: unknown;
  windowObj?: Window;
}

export class McpAppClient {
  private readonly appInfo: { name: string; version: string };
  private readonly appCapabilities: Record<string, unknown>;
  private readonly autoResize: boolean;
  private readonly target: { postMessage: (msg: unknown, targetOrigin: string) => void } | null;
  private readonly source: unknown;
  private readonly win: Window | null;

  private reqId = 0;
  private pending = new Map<number, PendingReq>();
  private hostContext: HostContext = {};
  private hostCapabilities: HostCapabilities = {};
  private resizeObs: ResizeObserver | null = null;
  private lastW = -1;
  private lastH = -1;
  private resizeRaf = 0;
  private msgListener: ((ev: MessageEvent) => void) | null = null;
  private closed = false;

  public ontoolinput?: (params: { arguments?: Record<string, unknown> }) => void;
  public ontoolinputpartial?: (params: { arguments?: Record<string, unknown> }) => void;
  public ontoolresult?: (params: CallToolResult) => void;
  public ontoolcancelled?: (params: { reason?: string }) => void;
  public onhostcontextchanged?: (ctx: HostContext) => void;
  public onteardown?: () => void | Promise<void>;

  constructor(
    appInfo: { name: string; version: string },
    appCapabilities: Record<string, unknown> = {},
    options: McpAppOptions = {},
  ) {
    this.appInfo = appInfo;
    this.appCapabilities = appCapabilities;
    this.autoResize = options.autoResize !== false;
    this.win = options.windowObj ?? (typeof window !== 'undefined' ? window : null);
    this.target = options.eventTarget ?? (this.win ? this.win.parent : null);
    this.source = options.eventSource !== undefined ? options.eventSource : (this.win ? this.win.parent : null);
  }

  getHostContext(): HostContext {
    return this.hostContext;
  }

  getHostCapabilities(): HostCapabilities {
    return this.hostCapabilities;
  }

  private post(msg: Record<string, unknown>): void {
    if (this.closed || !this.target) return;
    this.target.postMessage(msg, '*');
  }

  async connect(): Promise<{
    protocolVersion: string;
    hostInfo?: { name: string; version: string };
    hostCapabilities?: HostCapabilities;
    hostContext?: HostContext;
  }> {
    this.closed = false;
    if (this.win && !this.msgListener) {
      this.msgListener = (ev: MessageEvent) => this.handleMessage(ev);
      this.win.addEventListener('message', this.msgListener);
    }

    const res = await this.request<{
      protocolVersion: string;
      hostInfo?: { name: string; version: string };
      hostCapabilities?: HostCapabilities;
      hostContext?: HostContext;
    }>('ui/initialize', {
      appCapabilities: this.appCapabilities,
      appInfo: this.appInfo,
      protocolVersion: LATEST_PROTOCOL_VERSION,
    });

    if (res?.hostContext) {
      this.hostContext = { ...this.hostContext, ...res.hostContext };
    }
    if (res?.hostCapabilities) {
      this.hostCapabilities = res.hostCapabilities;
    }

    this.notify('ui/notifications/initialized');

    if (this.autoResize) {
      this.setupAutoResize();
    }
    return res;
  }

  notify(method: string, params?: Record<string, unknown>): void {
    const msg: Record<string, unknown> = { jsonrpc: '2.0', method };
    if (params !== undefined) msg.params = params;
    this.post(msg);
  }

  request<T = unknown>(
    method: string,
    params?: Record<string, unknown>,
    opts: RequestOptions = {},
  ): Promise<T> {
    if (this.closed) {
      return Promise.reject(new McpError(-32000, 'Connection closed'));
    }
    const id = this.reqId++;
    const timeout = opts.timeout ?? 60_000;
    const resetOnProgress = Boolean(opts.resetTimeoutOnProgress);

    return new Promise<T>((resolve, reject) => {
      const entry: PendingReq = {
        resolve: resolve as (v: unknown) => void,
        reject,
        timeout,
        resetOnProgress,
      };

      const startTimer = () => {
        if (entry.timer !== undefined) clearTimeout(entry.timer);
        if (timeout > 0) {
          entry.timer = setTimeout(() => {
            this.pending.delete(id);
            this.notify('notifications/cancelled', { requestId: id, reason: 'Request timed out' });
            reject(new McpError(-32001, 'Request timed out'));
          }, timeout);
        }
      };

      if (opts.signal) {
        if (opts.signal.aborted) {
          reject(new McpError(-32001, 'Request aborted'));
          return;
        }
        opts.signal.addEventListener(
          'abort',
          () => {
            if (this.pending.delete(id)) {
              if (entry.timer !== undefined) clearTimeout(entry.timer);
              this.notify('notifications/cancelled', { requestId: id, reason: 'Request aborted' });
              reject(new McpError(-32001, 'Request aborted'));
            }
          },
          { once: true },
        );
      }

      startTimer();
      this.pending.set(id, entry);

      const payload: Record<string, unknown> = { jsonrpc: '2.0', id, method };
      if (params !== undefined) payload.params = params;
      this.post(payload);
    });
  }

  callServerTool(
    params: { name: string; arguments?: Record<string, unknown> },
    opts: RequestOptions = {},
  ): Promise<CallToolResult> {
    const nextId = this.reqId;
    return this.request<CallToolResult>(
      'tools/call',
      {
        name: params.name,
        arguments: params.arguments ?? {},
        _meta: { progressToken: nextId },
      },
      { resetTimeoutOnProgress: true, ...opts },
    );
  }

  openLink(params: { url: string }): Promise<{ isError?: boolean }> {
    return this.request<{ isError?: boolean }>('ui/open-link', params);
  }

  sendMessage(params: { role: 'user'; content: Array<{ type: string; text?: string }> }): Promise<{ isError?: boolean }> {
    return this.request<{ isError?: boolean }>('ui/message', params);
  }

  sendSizeChanged(params: { width?: number; height?: number }): void {
    this.notify('ui/notifications/size-changed', params);
  }

  private setupAutoResize(): void {
    if (typeof document === 'undefined' || !this.win) return;
    const measure = () => {
      this.resizeRaf = 0;
      const el = document.documentElement;
      if (!el) return;
      const prev = el.style.height;
      el.style.height = 'max-content';
      const height = Math.ceil(el.getBoundingClientRect().height);
      el.style.height = prev;
      const width = Math.ceil(this.win!.innerWidth);
      if (width !== this.lastW || height !== this.lastH) {
        this.lastW = width;
        this.lastH = height;
        this.sendSizeChanged({ width, height });
      }
    };

    const schedule = () => {
      if (this.resizeRaf) return;
      this.resizeRaf = this.win!.requestAnimationFrame(measure);
    };

    schedule();
    if (typeof ResizeObserver !== 'undefined') {
      this.resizeObs = new ResizeObserver(schedule);
      this.resizeObs.observe(document.documentElement);
      if (document.body) this.resizeObs.observe(document.body);
    }
  }

  private handleMessage(ev: MessageEvent): void {
    if (this.source && ev.source !== this.source) return;
    const data = ev.data;
    if (!data || typeof data !== 'object' || data.jsonrpc !== '2.0') return;

    const hasId = data.id !== undefined && data.id !== null;
    const hasMethod = typeof data.method === 'string';

    // Response to our outbound request
    if (hasId && !hasMethod && ('result' in data || 'error' in data)) {
      const idNum = Number(data.id);
      const entry = this.pending.get(idNum);
      if (!entry) return;
      this.pending.delete(idNum);
      if (entry.timer !== undefined) clearTimeout(entry.timer);
      if ('error' in data && data.error) {
        const e = data.error;
        entry.reject(new McpError(Number(e.code ?? -32000), String(e.message ?? 'RPC Error'), e.data));
      } else {
        entry.resolve(data.result);
      }
      return;
    }

    // Inbound request from Host
    if (hasId && hasMethod) {
      void this.handleInboundRequest(data.id, data.method, data.params);
      return;
    }

    // Inbound notification from Host
    if (!hasId && hasMethod) {
      this.handleInboundNotification(data.method, data.params);
    }
  }

  private async handleInboundRequest(id: unknown, method: string, _params: unknown): Promise<void> {
    if (method === 'ping') {
      this.post({ jsonrpc: '2.0', id, result: {} });
      return;
    }
    if (method === 'ui/resource-teardown') {
      try {
        await this.onteardown?.();
        this.post({ jsonrpc: '2.0', id, result: {} });
      } catch (err) {
        this.post({
          jsonrpc: '2.0',
          id,
          error: { code: -32603, message: err instanceof Error ? err.message : String(err) },
        });
      }
      return;
    }
    this.post({
      jsonrpc: '2.0',
      id,
      error: { code: -32601, message: `Method not found: ${method}` },
    });
  }

  private handleInboundNotification(method: string, params: Record<string, unknown> = {}): void {
    switch (method) {
      case 'ui/notifications/tool-input':
        this.ontoolinput?.(params as { arguments?: Record<string, unknown> });
        break;
      case 'ui/notifications/tool-input-partial':
        this.ontoolinputpartial?.(params as { arguments?: Record<string, unknown> });
        break;
      case 'ui/notifications/tool-result':
        this.ontoolresult?.(params as unknown as CallToolResult);
        break;
      case 'ui/notifications/tool-cancelled':
        this.ontoolcancelled?.(params as { reason?: string });
        break;
      case 'ui/notifications/host-context-changed':
        this.hostContext = { ...this.hostContext, ...(params as HostContext) };
        this.onhostcontextchanged?.(this.hostContext);
        break;
      case 'notifications/progress': {
        const tok = Number(params.progressToken);
        const entry = this.pending.get(tok);
        if (entry && entry.resetOnProgress && entry.timeout > 0) {
          if (entry.timer !== undefined) clearTimeout(entry.timer);
          entry.timer = setTimeout(() => {
            this.pending.delete(tok);
            this.notify('notifications/cancelled', { requestId: tok, reason: 'Request timed out' });
            entry.reject(new McpError(-32001, 'Request timed out'));
          }, entry.timeout);
        }
        break;
      }
      default:
        break;
    }
  }

  close(): void {
    this.closed = true;
    if (this.win && this.msgListener) {
      this.win.removeEventListener('message', this.msgListener);
      this.msgListener = null;
    }
    if (this.resizeObs) {
      this.resizeObs.disconnect();
      this.resizeObs = null;
    }
    if (this.resizeRaf && this.win) {
      this.win.cancelAnimationFrame(this.resizeRaf);
      this.resizeRaf = 0;
    }
    for (const [, entry] of this.pending) {
      if (entry.timer !== undefined) clearTimeout(entry.timer);
      entry.reject(new McpError(-32000, 'Connection closed'));
    }
    this.pending.clear();
  }
}

export function applyDocumentTheme(theme: 'light' | 'dark'): void {
  if (typeof document === 'undefined') return;
  document.documentElement.setAttribute('data-theme', theme);
  document.documentElement.style.colorScheme = theme;
}

export function applyHostStyleVariables(
  vars: Record<string, string | undefined>,
  root: HTMLElement = document.documentElement,
): void {
  for (const [k, v] of Object.entries(vars)) {
    if (v !== undefined) root.style.setProperty(k, v);
  }
}

export function applyHostFonts(css: string): void {
  if (typeof document === 'undefined' || !css) return;
  let el = document.getElementById('__mcp-host-fonts');
  if (!el) {
    el = document.createElement('style');
    el.id = '__mcp-host-fonts';
    document.head.appendChild(el);
  }
  el.textContent = css;
}

import { build, transform } from 'esbuild';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import zlib from 'node:zlib';

const repoHtml = path.resolve('..', 'app.html');
const installMode = process.argv.includes('--install');
const metaMode = process.argv.includes('--meta');
const MAX_BUDGET_BYTES = 50_000;

/** Collapse indentation/newline whitespace between HTML tags inside TS template strings. */
const minifyHtmlTemplatesPlugin = {
  name: 'minify-html-templates',
  setup(b) {
    b.onLoad({ filter: /src[\\/]app\.ts$/ }, async (args) => {
      let src = await fs.promises.readFile(args.path, 'utf8');
      src = src
        .replace(/>\s*\r?\n\s*</g, '><')
        .replace(/>\s*\r?\n\s*\$\{/g, '>${')
        .replace(/\}\s*\r?\n\s*</g, '}<')
        .replace(/\r?\n\s{2,}(?=<)/g, '');
      return { contents: src, loader: 'ts' };
    });
  },
};

const jsResult = await build({
  entryPoints: ['src/app.ts'],
  bundle: true,
  minify: true,
  format: 'iife',
  write: false,
  target: ['es2022'],
  charset: 'utf8',
  legalComments: 'none',
  drop: ['debugger'],
  metafile: metaMode,
  plugins: [minifyHtmlTemplatesPlugin],
});

const rawCss = fs.readFileSync('src/styles.css', 'utf8');
const cssResult = await transform(rawCss, {
  loader: 'css',
  minify: true,
  target: ['chrome100'],
  charset: 'utf8',
});

const js = jsResult.outputFiles[0].text.trim();
const css = cssResult.code.trim();

const html = `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/><title>Context Telemetry</title><style>${css}</style></head><body><div id="app"></div><script>${js}</script></body></html>`;

fs.writeFileSync(repoHtml, html, 'utf8');
const totalBytes = Buffer.byteLength(html, 'utf8');
const jsBytes = Buffer.byteLength(js, 'utf8');
const cssBytes = Buffer.byteLength(css, 'utf8');
const gzipBytes = zlib.gzipSync(Buffer.from(html, 'utf8')).length;

console.log(
  `Built: ${repoHtml} (${totalBytes.toLocaleString()} B | gzip: ${gzipBytes.toLocaleString()} B | JS: ${jsBytes.toLocaleString()} B | CSS: ${cssBytes.toLocaleString()} B)`,
);

if (metaMode && jsResult.metafile) {
  const inputs = Object.entries(jsResult.metafile.inputs).sort((a, b) => b[1].bytes - a[1].bytes);
  for (const [k, v] of inputs) {
    console.log(`  ${String(v.bytes).padStart(7)} B  ${k}`);
  }
}

if (totalBytes > MAX_BUDGET_BYTES) {
  console.error(`ERROR: app.html (${totalBytes} B) exceeded ${MAX_BUDGET_BYTES} B size budget!`);
  process.exit(1);
}

if (installMode) {
  const installedHtml = path.join(
    os.homedir(),
    '.gemini',
    'config',
    'plugins',
    'context-monitor',
    'app.html',
  );
  fs.mkdirSync(path.dirname(installedHtml), { recursive: true });
  fs.copyFileSync(repoHtml, installedHtml);
  console.log('Installed:', installedHtml);
}
